"""
local_demo_site.py — 100% 离线本地演示 Web 服务（仅使用 Python 标准库）

提供真实前端交互页面与本地 API，确保全部 12 套 Playwright 脚手架完全离线运行、
不访问任何外部网站、不依赖任何第三方 Web 框架：
  - /                 : 响应式首页与监控概览（支持 ?broken_img=1 / ?console_err=1 模拟异常）
  - /login, /dashboard, /logout, /api/me : Cookie 会话登录与鉴权页面
  - /table?page=1..4  : 多页 HTML 数据表格（含跨页重复记录，用于验证去重提取）
  - /ajax-list, /api/items : 动态 AJAX 异步列表（用于 page.route 接口 Mock 与断言）
  - /report-evidence  : 适合 A4 打印与全页截图取证的业务报告页
  - /responsive-demo  : 多端响应式布局检测页（Desktop / Tablet / Mobile）
  - /files, /upload, /download/<id> : 文件上传与下载（含服务端 SHA-256 校验）
  - /wizard           : 多步骤表单向导（用于 pytest E2E 回归测试）
  - /flaky, /slow, /error500 : 慢响应、瞬时 503 与 500 故障模拟接口
  - /visual-page?variant=baseline|changed : 确定性视觉回归对比页
  - /health           : JSON 健康检查接口

独立运行示例：
  python local_demo_site.py --port 8765
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import secrets
import threading
import time
import urllib.parse
from contextlib import contextmanager
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, Iterator, List, Optional, Tuple


DEMO_USER = "demo_qa"
DEMO_PASS = "Playwright2026!"

# 34 条唯一记录 + 2 条跨页边界重复记录（共 36 行，分 4 页，每页 9 行），用于验证去重逻辑
def _build_table_rows() -> List[Dict[str, Any]]:
    services = [
        "order-gateway",
        "billing-ledger",
        "inventory-sync",
        "report-exporter",
        "notify-dispatcher",
        "search-indexer",
    ]
    regions = ["cn-east-1", "cn-north-2", "cn-south-1", "ap-sg-1"]
    statuses = ["healthy", "healthy", "healthy", "degraded", "healthy"]
    base_rows: List[Dict[str, Any]] = []
    for idx in range(1, 35):
        base_rows.append(
            {
                "record_id": f"REC-{idx:04d}",
                "service_name": services[(idx - 1) % len(services)],
                "region": regions[(idx - 1) % len(regions)],
                "status": statuses[(idx - 1) % len(statuses)],
                "latency_ms": 38 + (idx * 17) % 180,
                "updated_at": f"2026-06-{(idx % 28) + 1:02d} 09:{(idx * 3) % 60:02d}:00",
            }
        )
    # 在第 2 页和第 3 页开头插入 2 条与前页末尾相同的重复记录，模拟分页游标漂移
    rows_with_dups = (
        base_rows[:9]
        + [base_rows[8]]
        + base_rows[9:17]
        + [base_rows[16]]
        + base_rows[17:]
    )
    return rows_with_dups


TABLE_ROWS = _build_table_rows()

AJAX_ITEMS = [
    {"id": "TASK-101", "title": "每日构建冒烟回归", "owner": "QA-Core", "status": "passed", "duration_s": 14.2},
    {"id": "TASK-102", "title": "结算对账单 PDF 导出校验", "owner": "FinOps", "status": "passed", "duration_s": 8.6},
    {"id": "TASK-103", "title": "移动端商品详情响应式巡检", "owner": "Web-FE", "status": "passed", "duration_s": 11.4},
    {"id": "TASK-104", "title": "报表上传与哈希一致性验证", "owner": "DataOps", "status": "passed", "duration_s": 6.9},
]


class DemoServerState:
    """Thread-safe in-memory state for sessions, uploaded files, and flaky counters."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.sessions: Dict[str, str] = {}
        self.files: Dict[str, Dict[str, Any]] = {}
        self.flaky_hits: Dict[str, int] = {}

    def create_session(self, username: str) -> str:
        token = secrets.token_hex(16)
        with self._lock:
            self.sessions[token] = username
        return token

    def get_user(self, token: Optional[str]) -> Optional[str]:
        if not token:
            return None
        with self._lock:
            return self.sessions.get(token)

    def delete_session(self, token: Optional[str]) -> None:
        if not token:
            return
        with self._lock:
            self.sessions.pop(token, None)

    def save_file(self, filename: str, content: bytes) -> Dict[str, Any]:
        digest = hashlib.sha256(content).hexdigest()
        file_id = digest[:12]
        meta = {
            "file_id": file_id,
            "filename": filename or "upload.bin",
            "size": len(content),
            "sha256": digest,
            "content": content,
        }
        with self._lock:
            self.files[file_id] = meta
        return meta

    def get_file(self, file_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            return self.files.get(file_id)

    def next_flaky_attempt(self, key: str) -> int:
        with self._lock:
            count = self.flaky_hits.get(key, 0) + 1
            self.flaky_hits[key] = count
            return count


def _parse_multipart_file(content_type: str, body: bytes) -> Tuple[str, bytes]:
    """Minimal stdlib-only multipart/form-data file parser (Python 3.9 - 3.15 safe)."""
    boundary = None
    for part in content_type.split(";"):
        part = part.strip()
        if part.lower().startswith("boundary="):
            boundary = part.split("=", 1)[1].strip().strip('"')
            break
    if not boundary:
        return "raw_upload.bin", body

    delim = ("--" + boundary).encode("utf-8")
    sections = body.split(delim)
    for sec in sections[1:]:
        if sec.startswith(b"--"):
            break
        if sec.startswith(b"\r\n"):
            sec = sec[2:]
        sep_idx = sec.find(b"\r\n\r\n")
        if sep_idx == -1:
            continue
        raw_headers = sec[:sep_idx].decode("utf-8", errors="replace")
        payload = sec[sep_idx + 4 :]
        if payload.endswith(b"\r\n"):
            payload = payload[:-2]
        if "filename=" in raw_headers:
            filename = "uploaded.bin"
            for line in raw_headers.splitlines():
                if "filename=" in line:
                    after = line.split("filename=", 1)[1].strip()
                    filename = after.split(";", 1)[0].strip().strip('"')
                    break
            return filename, payload
    return "uploaded.bin", body


BASE_CSS = """
:root {
  --bg: #f6f8fb;
  --card: #ffffff;
  --ink: #0f172a;
  --muted: #475569;
  --brand: #1d4ed8;
  --brand-soft: #dbeafe;
  --ok: #047857;
  --warn: #b45309;
  --border: #e2e8f0;
}
* { box-sizing: border-box; }
html, body {
  margin: 0; padding: 0;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
  background: var(--bg); color: var(--ink);
  line-height: 1.55;
  overflow-x: hidden;
}
header {
  background: #0f172a; color: #f8fafc; padding: 14px 24px;
  display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px;
}
header .brand { display: flex; align-items: center; gap: 10px; font-weight: 700; font-size: 16px; }
header nav { display: flex; flex-wrap: wrap; gap: 12px; }
header nav a { color: #cbd5e1; text-decoration: none; font-size: 14px; }
header nav a:hover { color: #ffffff; }
main { max-width: 1120px; margin: 24px auto; padding: 0 18px 40px; }
.grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px; }
.card {
  background: var(--card); border: 1px solid var(--border);
  border-radius: 10px; padding: 18px;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
}
.kpi { font-size: 28px; font-weight: 700; color: var(--brand); margin: 6px 0; }
.muted { color: var(--muted); font-size: 13px; }
.badge {
  display: inline-block; padding: 2px 10px; border-radius: 999px;
  font-size: 12px; font-weight: 600; background: var(--brand-soft); color: var(--brand);
}
.badge.ok { background: #d1fae5; color: var(--ok); }
.badge.warn { background: #fef3c7; color: var(--warn); }
.table-wrap { width: 100%; overflow-x: auto; }
table { width: 100%; border-collapse: collapse; background: #fff; font-size: 14px; }
th, td { padding: 10px 12px; border-bottom: 1px solid var(--border); text-align: left; }
th { background: #f1f5f9; font-weight: 600; }
button, .btn {
  display: inline-block; padding: 9px 16px; border-radius: 8px; border: none;
  background: var(--brand); color: #fff; font-size: 14px; font-weight: 600;
  cursor: pointer; text-decoration: none;
}
button.secondary, .btn.secondary { background: #e2e8f0; color: #0f172a; }
input[type="text"], input[type="password"], input[type="number"], select {
  width: 100%; padding: 9px 12px; border: 1px solid #cbd5e1; border-radius: 8px; font-size: 14px;
}
label { display: block; font-size: 13px; font-weight: 600; margin-bottom: 6px; }
.form-row { margin-bottom: 14px; }
@media (max-width: 900px) {
  .grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 600px) {
  .grid { grid-template-columns: 1fr; }
  header { padding: 12px 14px; }
  main { padding: 0 12px 28px; }
}
@media print {
  header, .no-print { display: none !important; }
  body { background: #ffffff; }
  .card { box-shadow: none; break-inside: avoid; }
}
"""


def _render_layout(title: str, body_html: str, extra_head: str = "") -> bytes:
    page = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{html.escape(title)} - Local QA Sandbox</title>
  <link rel="icon" href="/assets/logo.svg" type="image/svg+xml" />
  <style>{BASE_CSS}</style>
  {extra_head}
</head>
<body>
  <header>
    <div class="brand">
      <img src="/assets/logo.svg" alt="Local QA Sandbox Logo" width="28" height="28" />
      <span>Playwright 合规自动化离线演练站</span>
    </div>
    <nav>
      <a href="/">首页</a>
      <a href="/table?page=1">分页数据</a>
      <a href="/ajax-list">动态列表</a>
      <a href="/login">会话登录</a>
      <a href="/files">文件校验</a>
      <a href="/wizard">多步向导</a>
      <a href="/report-evidence">取证报告</a>
      <a href="/responsive-demo">响应式页</a>
    </nav>
  </header>
  <main>
    {body_html}
  </main>
</body>
</html>"""
    return page.encode("utf-8")


LOGO_SVG = b"""<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">
  <rect width="64" height="64" rx="14" fill="#2563eb"/>
  <path d="M18 33 L28 43 L47 22" fill="none" stroke="#ffffff" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/>
</svg>"""

BANNER_SVG = b"""<svg xmlns="http://www.w3.org/2000/svg" width="640" height="140" viewBox="0 0 640 140">
  <defs>
    <linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#1e3a8a"/>
      <stop offset="100%" stop-color="#0284c7"/>
    </linearGradient>
  </defs>
  <rect width="640" height="140" rx="12" fill="url(#g)"/>
  <text x="28" y="62" fill="#ffffff" font-family="sans-serif" font-size="24" font-weight="700">Local Offline E2E &amp; QA Sandbox</text>
  <text x="28" y="96" fill="#dbeafe" font-family="sans-serif" font-size="14">Deterministic localhost server for 12 compliant Playwright scaffolds</text>
</svg>"""


def _make_handler(state: DemoServerState):
    class DemoHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            # Silence noisy per-request stderr logs during automated tests
            pass

        def _send_bytes(
            self,
            payload: bytes,
            status: int = HTTPStatus.OK,
            content_type: str = "text/html; charset=utf-8",
            extra_headers: Optional[Dict[str, str]] = None,
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(payload)

        def _send_json(self, obj: Any, status: int = HTTPStatus.OK) -> None:
            payload = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self._send_bytes(payload, status=status, content_type="application/json; charset=utf-8")

        def _get_session_token(self) -> Optional[str]:
            raw = self.headers.get("Cookie", "")
            if not raw:
                return None
            cookie = SimpleCookie()
            cookie.load(raw)
            morsel = cookie.get("demo_session")
            return morsel.value if morsel else None

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            qs = urllib.parse.parse_qs(parsed.query)

            if path == "/health":
                self._send_json({"status": "ok", "service": "local-demo-site", "version": "1.0.0"})
                return

            if path in ("/assets/logo.svg", "/favicon.ico"):
                self._send_bytes(LOGO_SVG, content_type="image/svg+xml")
                return

            if path == "/assets/banner.svg":
                self._send_bytes(BANNER_SVG, content_type="image/svg+xml")
                return

            if path == "/":
                broken_tag = (
                    '<img src="/assets/does-not-exist.png" alt="Broken Demo Asset" />'
                    if qs.get("broken_img", ["0"])[0] == "1"
                    else ""
                )
                err_script = (
                    '<script>console.error("Simulated console error for negative gate test");</script>'
                    if qs.get("console_err", ["0"])[0] == "1"
                    else ""
                )
                body = f"""
                <div class="card" style="margin-bottom:18px;">
                  <img src="/assets/banner.svg" alt="Sandbox Banner" style="width:100%;max-width:640px;height:auto;border-radius:8px;display:block;margin-bottom:14px;" />
                  <h1 style="margin:0 0 8px;">离线端到端测试与合规自动化演示站</h1>
                  <p class="muted" style="margin:0;">全部 12 套 Playwright 脚手架均可在无外网环境下直接连接本服务运行与验收。</p>
                  {broken_tag}
                </div>
                <div class="grid">
                  <div class="card"><span class="badge ok">健康在线</span><div class="kpi">12 套</div><div class="muted">模块化合规 Playwright 脚手架</div></div>
                  <div class="card"><span class="badge">零外部依赖</span><div class="kpi">100%</div><div class="muted">离线可复现本地演示服务</div></div>
                  <div class="card"><span class="badge">CI 就绪</span><div class="kpi">JUnit + HTML</div><div class="muted">标准测试报告与截图取证</div></div>
                </div>
                {err_script}
                """
                self._send_bytes(_render_layout("首页", body))
                return

            if path == "/login":
                err_msg = qs.get("error", [""])[0]
                err_box = (
                    f'<div id="login-error" style="color:#b91c1c;margin-bottom:12px;font-weight:600;">{html.escape(err_msg)}</div>'
                    if err_msg
                    else ""
                )
                body = f"""
                <div class="card" style="max-width:440px;margin:24px auto;">
                  <h2 style="margin-top:0;">测试环境会话登录</h2>
                  <p class="muted">演示账号：<code>{DEMO_USER}</code> / <code>{DEMO_PASS}</code></p>
                  {err_box}
                  <form method="POST" action="/login" id="login-form">
                    <div class="form-row">
                      <label for="username">用户名</label>
                      <input type="text" id="username" name="username" required />
                    </div>
                    <div class="form-row">
                      <label for="password">密码</label>
                      <input type="password" id="password" name="password" required />
                    </div>
                    <button type="submit" id="login-submit">登录并进入控制台</button>
                  </form>
                </div>
                """
                self._send_bytes(_render_layout("登录", body))
                return

            if path == "/logout":
                token = self._get_session_token()
                state.delete_session(token)
                self._send_bytes(
                    b"",
                    status=HTTPStatus.FOUND,
                    extra_headers={
                        "Location": "/login",
                        "Set-Cookie": "demo_session=; Path=/; Max-Age=0; HttpOnly",
                    },
                )
                return

            if path == "/dashboard":
                token = self._get_session_token()
                user = state.get_user(token)
                if not user:
                    self._send_bytes(b"", status=HTTPStatus.FOUND, extra_headers={"Location": "/login"})
                    return
                body = f"""
                <div class="card">
                  <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;">
                    <div>
                      <h2 style="margin:0 0 6px;">受保护控制台</h2>
                      <p class="muted" style="margin:0;">当前登录用户：<strong id="user-badge">{html.escape(user)}</strong></p>
                    </div>
                    <a class="btn secondary" href="/logout" id="logout-btn">退出登录</a>
                  </div>
                  <hr style="border:none;border-top:1px solid var(--border);margin:16px 0;" />
                  <div id="auth-status" class="badge ok">SESSION_AUTHENTICATED</div>
                  <p style="margin-top:12px;">该页面仅在携带有效会话 Cookie 时可访问，用于验证 <code>storage_state.json</code> 复用能力。</p>
                </div>
                """
                self._send_bytes(_render_layout("控制台", body))
                return

            if path == "/api/me":
                token = self._get_session_token()
                user = state.get_user(token)
                if not user:
                    self._send_json({"authenticated": False, "error": "unauthorized"}, status=HTTPStatus.UNAUTHORIZED)
                    return
                self._send_json({"authenticated": True, "user": user, "role": "qa_engineer"})
                return

            if path == "/table":
                page_size = 9
                total_pages = (len(TABLE_ROWS) + page_size - 1) // page_size
                try:
                    page_num = int(qs.get("page", ["1"])[0])
                except ValueError:
                    page_num = 1
                page_num = max(1, min(total_pages, page_num))
                start = (page_num - 1) * page_size
                chunk = TABLE_ROWS[start : start + page_size]

                tr_html = "\n".join(
                    f"""<tr data-record-id="{r['record_id']}">
                      <td>{r['record_id']}</td>
                      <td>{r['service_name']}</td>
                      <td>{r['region']}</td>
                      <td><span class="badge {'ok' if r['status']=='healthy' else 'warn'}">{r['status']}</span></td>
                      <td>{r['latency_ms']}</td>
                      <td>{r['updated_at']}</td>
                    </tr>"""
                    for r in chunk
                )
                prev_link = (
                    f'<a class="btn secondary prev-page" href="/table?page={page_num - 1}">上一页</a>'
                    if page_num > 1
                    else '<span class="muted">已是首页</span>'
                )
                next_link = (
                    f'<a class="btn next-page" href="/table?page={page_num + 1}">下一页</a>'
                    if page_num < total_pages
                    else '<span class="muted" id="last-page-marker">已是末页</span>'
                )
                body = f"""
                <div class="card">
                  <h2 style="margin-top:0;">服务巡检分页数据表</h2>
                  <p class="muted" id="page-info">第 {page_num} / {total_pages} 页（每页 {page_size} 条，含跨页游标重复行以测试去重）</p>
                  <div class="table-wrap">
                    <table id="records-table">
                      <thead>
                        <tr><th>记录编号</th><th>服务名称</th><th>区域</th><th>状态</th><th>延迟(ms)</th><th>更新时间</th></tr>
                      </thead>
                      <tbody>{tr_html}</tbody>
                    </table>
                  </div>
                  <div style="display:flex;justify-content:space-between;align-items:center;margin-top:16px;">
                    {prev_link}
                    {next_link}
                  </div>
                </div>
                """
                self._send_bytes(_render_layout(f"分页数据 第{page_num}页", body))
                return

            if path == "/api/items":
                category = qs.get("category", ["all"])[0]
                self._send_json(
                    {
                        "source": "live-local-server",
                        "category": category,
                        "count": len(AJAX_ITEMS),
                        "items": AJAX_ITEMS,
                    }
                )
                return

            if path == "/ajax-list":
                body = """
                <div class="card">
                  <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;">
                    <div>
                      <h2 style="margin:0 0 6px;">动态 AJAX 任务列表</h2>
                      <p class="muted" id="summary-banner">正在加载数据...</p>
                    </div>
                    <button type="button" id="refresh-btn">重新拉取接口</button>
                  </div>
                  <ul id="items-list" style="list-style:none;padding:0;margin:16px 0 0;"></ul>
                </div>
                <script>
                  async function loadItems() {
                    const banner = document.getElementById('summary-banner');
                    const list = document.getElementById('items-list');
                    banner.textContent = '加载中...';
                    try {
                      const resp = await fetch('/api/items?category=qa');
                      const data = await resp.json();
                      banner.textContent = `数据源: ${data.source} | 条目数: ${data.count} | HTTP: ${resp.status}`;
                      list.innerHTML = '';
                      for (const item of (data.items || [])) {
                        const li = document.createElement('li');
                        li.className = 'ajax-item';
                        li.dataset.itemId = item.id;
                        li.style.cssText = 'padding:12px;border:1px solid #e2e8f0;border-radius:8px;margin-bottom:8px;display:flex;justify-content:space-between;align-items:center;';
                        li.innerHTML = `<span><strong>${item.id}</strong> — ${item.title} (${item.owner})</span><span class="badge ok">${item.status} · ${item.duration_s}s</span>`;
                        list.appendChild(li);
                      }
                    } catch (err) {
                      banner.textContent = '加载失败: ' + err.message;
                    }
                  }
                  document.getElementById('refresh-btn').addEventListener('click', loadItems);
                  loadItems();
                </script>
                """
                self._send_bytes(_render_layout("动态 AJAX 列表", body))
                return

            if path == "/report-evidence":
                rows_html = "\n".join(
                    f"<tr><td>{r['record_id']}</td><td>{r['service_name']}</td><td>{r['region']}</td><td>{r['status']}</td><td>{r['latency_ms']} ms</td></tr>"
                    for r in TABLE_ROWS[:12]
                )
                body = f"""
                <div class="card" id="evidence-report">
                  <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap;">
                    <div>
                      <span class="badge ok">COMPLIANCE VERIFIED</span>
                      <h1 style="margin:8px 0 4px;">系统上线前自动化巡检取证单</h1>
                      <p class="muted" style="margin:0;">编号：EVID-2026-Q2-001 ｜ 环境：Local Staging ｜ 适用标准：内部变更审计留痕</p>
                    </div>
                  </div>
                  <div class="grid" style="margin:18px 0;">
                    <div class="card"><div class="muted">核心接口可用率</div><div class="kpi">99.98%</div></div>
                    <div class="card"><div class="muted">P95 响应耗时</div><div class="kpi">142 ms</div></div>
                    <div class="card"><div class="muted">阻断级缺陷数</div><div class="kpi">0</div></div>
                  </div>
                  <h3>核心服务抽检明细</h3>
                  <div class="table-wrap">
                    <table>
                      <thead><tr><th>记录号</th><th>服务名</th><th>区域</th><th>状态</th><th>延迟</th></tr></thead>
                      <tbody>{rows_html}</tbody>
                    </table>
                  </div>
                  <p class="muted" style="margin-top:18px;">说明：本页已针对 A4 打印与全页截图取证优化样式，可直接由 Playwright 导出 PDF 与 PNG 归档。</p>
                </div>
                """
                self._send_bytes(_render_layout("上线取证报告", body))
                return

            if path == "/responsive-demo":
                cards = "\n".join(
                    f"""<div class="card resp-card">
                      <span class="badge">模块 {i:02d}</span>
                      <h3 style="margin:8px 0 6px;">响应式布局检测卡片 #{i}</h3>
                      <p class="muted" style="margin:0;">用于校验 Desktop(1440px)、Tablet(768px) 与 Mobile(390px) 三端断点下是否出现横向滚动条溢出或元素裁切。</p>
                    </div>"""
                    for i in range(1, 7)
                )
                body = f"""
                <div class="card" style="margin-bottom:16px;">
                  <h2 style="margin:0 0 6px;">多视口响应式布局审查页</h2>
                  <p class="muted" style="margin:0;">自动适配桌面端三栏、平板端两栏与移动端单栏，确保零横向溢出。</p>
                </div>
                <div class="grid">{cards}</div>
                """
                self._send_bytes(_render_layout("响应式检测页", body))
                return

            if path == "/files":
                body = """
                <div class="card" style="max-width:620px;margin:16px auto;">
                  <h2 style="margin-top:0;">确定性文件上传与下载校验中心</h2>
                  <p class="muted">上传任意本地测试文件后，服务端会计算 SHA-256 摘要并生成可回溯下载链接，用于验证上传-下载链路完整性。</p>
                  <form method="POST" action="/upload" enctype="multipart/form-data" id="upload-form">
                    <div class="form-row">
                      <label for="file-input">选择要上传的文件</label>
                      <input type="file" id="file-input" name="file" required />
                    </div>
                    <button type="submit" id="upload-btn">上传并计算 SHA-256</button>
                  </form>
                </div>
                """
                self._send_bytes(_render_layout("文件上传校验", body))
                return

            if path.startswith("/download/"):
                file_id = path.split("/download/", 1)[1].strip("/")
                meta = state.get_file(file_id)
                if not meta:
                    self._send_bytes(b"File not found", status=HTTPStatus.NOT_FOUND, content_type="text/plain; charset=utf-8")
                    return
                safe_name = meta["filename"].replace('"', "")
                self._send_bytes(
                    meta["content"],
                    status=HTTPStatus.OK,
                    content_type="application/octet-stream",
                    extra_headers={
                        "Content-Disposition": f'attachment; filename="{safe_name}"',
                        "X-Content-SHA256": meta["sha256"],
                    },
                )
                return

            if path == "/wizard":
                body = """
                <div class="card" style="max-width:580px;margin:16px auto;">
                  <h2 style="margin-top:0;">多步骤工单提交流程向导</h2>
                  <div id="step-indicator" class="badge" style="margin-bottom:14px;">步骤 1 / 3：选择规格</div>

                  <div id="step-1">
                    <div class="form-row">
                      <label for="plan-select">测试环境规格</label>
                      <select id="plan-select">
                        <option value="standard">Standard (4C / 8G)</option>
                        <option value="pro">Pro (8C / 16G)</option>
                      </select>
                    </div>
                    <div class="form-row">
                      <label for="qty-input">并发节点数</label>
                      <input type="number" id="qty-input" value="2" min="1" max="10" />
                    </div>
                    <button type="button" id="next-to-2">下一步</button>
                  </div>

                  <div id="step-2" style="display:none;">
                    <div class="form-row">
                      <label for="owner-input">负责人姓名</label>
                      <input type="text" id="owner-input" placeholder="例如：QA-Engineer" />
                    </div>
                    <div class="form-row">
                      <label for="email-input">通知邮箱</label>
                      <input type="text" id="email-input" placeholder="qa@example.local" />
                    </div>
                    <div style="display:flex;gap:10px;">
                      <button type="button" class="secondary" id="back-to-1">上一步</button>
                      <button type="button" id="next-to-3">下一步</button>
                    </div>
                  </div>

                  <div id="step-3" style="display:none;">
                    <div id="review-summary" class="card" style="background:#f8fafc;margin-bottom:14px;"></div>
                    <div style="display:flex;gap:10px;">
                      <button type="button" class="secondary" id="back-to-2">上一步</button>
                      <button type="button" id="confirm-submit">确认提交工单</button>
                    </div>
                  </div>

                  <div id="step-done" style="display:none;">
                    <span class="badge ok">SUBMITTED</span>
                    <h3 style="margin:10px 0 6px;">工单提交成功</h3>
                    <p>回执编号：<strong id="order-id"></strong></p>
                  </div>
                </div>
                <script>
                  const s1 = document.getElementById('step-1');
                  const s2 = document.getElementById('step-2');
                  const s3 = document.getElementById('step-3');
                  const sd = document.getElementById('step-done');
                  const ind = document.getElementById('step-indicator');

                  document.getElementById('next-to-2').onclick = () => {
                    s1.style.display = 'none'; s2.style.display = 'block';
                    ind.textContent = '步骤 2 / 3：填写联系人';
                  };
                  document.getElementById('back-to-1').onclick = () => {
                    s2.style.display = 'none'; s1.style.display = 'block';
                    ind.textContent = '步骤 1 / 3：选择规格';
                  };
                  document.getElementById('next-to-3').onclick = () => {
                    const plan = document.getElementById('plan-select').value;
                    const qty = document.getElementById('qty-input').value;
                    const owner = document.getElementById('owner-input').value || '未填写';
                    const email = document.getElementById('email-input').value || '未填写';
                    document.getElementById('review-summary').innerHTML =
                      `<div><strong>规格：</strong>${plan} × ${qty}</div><div><strong>负责人：</strong>${owner} (${email})</div>`;
                    s2.style.display = 'none'; s3.style.display = 'block';
                    ind.textContent = '步骤 3 / 3：确认并提交';
                  };
                  document.getElementById('back-to-2').onclick = () => {
                    s3.style.display = 'none'; s2.style.display = 'block';
                    ind.textContent = '步骤 2 / 3：填写联系人';
                  };
                  document.getElementById('confirm-submit').onclick = () => {
                    const plan = document.getElementById('plan-select').value.toUpperCase();
                    const qty = document.getElementById('qty-input').value;
                    document.getElementById('order-id').textContent = `WO-${plan}-${qty}-2026`;
                    s3.style.display = 'none'; sd.style.display = 'block';
                    ind.textContent = '流程已完成';
                  };
                </script>
                """
                self._send_bytes(_render_layout("多步骤向导", body))
                return

            if path == "/flaky":
                key = qs.get("key", ["default"])[0]
                fail_times = int(qs.get("fail_times", ["2"])[0])
                delay_ms = int(qs.get("delay_ms", ["80"])[0])
                if delay_ms > 0:
                    time.sleep(min(delay_ms, 5000) / 1000.0)
                attempt = state.next_flaky_attempt(key)
                if attempt <= fail_times:
                    body = f"""
                    <div class="card">
                      <h2>503 Service Temporarily Unavailable</h2>
                      <p id="flaky-status">Transient failure attempt {attempt} of {fail_times} for key={html.escape(key)}</p>
                    </div>
                    """
                    self._send_bytes(_render_layout("503 临时不可用", body), status=HTTPStatus.SERVICE_UNAVAILABLE)
                    return
                body = f"""
                <div class="card">
                  <span class="badge ok">RECOVERED</span>
                  <h2 style="margin:8px 0;">服务已恢复正常</h2>
                  <p id="flaky-status">Success on attempt {attempt} for key={html.escape(key)}</p>
                </div>
                """
                self._send_bytes(_render_layout("恢复成功", body), status=HTTPStatus.OK)
                return

            if path == "/slow":
                delay_ms = int(qs.get("delay_ms", ["1500"])[0])
                time.sleep(min(delay_ms, 10000) / 1000.0)
                body = f"""
                <div class="card">
                  <h2>慢响应页面加载完成</h2>
                  <p id="slow-info">Server slept {delay_ms} ms before responding.</p>
                </div>
                """
                self._send_bytes(_render_layout("慢响应页", body))
                return

            if path == "/error500":
                body = """
                <div class="card">
                  <span class="badge warn">HTTP 500</span>
                  <h2 style="margin:8px 0;">模拟服务端内部异常</h2>
                  <p id="err500-detail">Simulated internal server error for graceful failure artifact testing.</p>
                </div>
                """
                self._send_bytes(_render_layout("500 服务端错误", body), status=HTTPStatus.INTERNAL_SERVER_ERROR)
                return

            if path == "/visual-page":
                variant = qs.get("variant", ["baseline"])[0]
                is_changed = variant == "changed"
                hero_bg = "#b91c1c" if is_changed else "#1d4ed8"
                badge_text = "REGRESSION DETECTED" if is_changed else "BASELINE v1.0"
                kpi_val = "84.2%" if is_changed else "99.9%"
                extra_box = (
                    '<div style="margin-top:14px;padding:12px;background:#fef2f2;border:2px solid #dc2626;border-radius:8px;color:#991b1b;font-weight:700;">[Visual Change Marker] 模拟按钮错位与告警横幅出现</div>'
                    if is_changed
                    else ""
                )
                body = f"""
                <div style="background:{hero_bg};color:#ffffff;padding:24px;border-radius:12px;margin-bottom:18px;">
                  <div style="font-size:12px;letter-spacing:1px;opacity:0.9;">{badge_text}</div>
                  <h1 style="margin:6px 0 4px;">视觉像素回归测试基准页</h1>
                  <p style="margin:0;opacity:0.9;">固定排版、确定性内容，用于基线图与当前图逐像素 Diff 对比。</p>
                </div>
                <div class="grid">
                  <div class="card"><div class="muted">核心转化率</div><div class="kpi">{kpi_val}</div></div>
                  <div class="card"><div class="muted">渲染稳定性</div><div class="kpi">60 FPS</div></div>
                  <div class="card"><div class="muted">页面元素数</div><div class="kpi">42</div></div>
                </div>
                {extra_box}
                """
                self._send_bytes(_render_layout("视觉回归基准页", body))
                return

            self._send_bytes(b"Not Found", status=HTTPStatus.NOT_FOUND, content_type="text/plain; charset=utf-8")

        def do_POST(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            length = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(length) if length > 0 else b""

            if path == "/login":
                fields = urllib.parse.parse_qs(raw_body.decode("utf-8", errors="replace"))
                username = fields.get("username", [""])[0]
                password = fields.get("password", [""])[0]
                if username == DEMO_USER and password == DEMO_PASS:
                    token = state.create_session(username)
                    self._send_bytes(
                        b"",
                        status=HTTPStatus.FOUND,
                        extra_headers={
                            "Location": "/dashboard",
                            "Set-Cookie": f"demo_session={token}; Path=/; HttpOnly; SameSite=Lax",
                        },
                    )
                else:
                    msg = urllib.parse.quote("用户名或密码错误")
                    self._send_bytes(
                        b"",
                        status=HTTPStatus.FOUND,
                        extra_headers={"Location": f"/login?error={msg}"},
                    )
                return

            if path == "/upload":
                ctype = self.headers.get("Content-Type", "")
                filename, content = _parse_multipart_file(ctype, raw_body)
                meta = state.save_file(filename, content)
                body = f"""
                <div class="card" style="max-width:620px;margin:16px auto;">
                  <span class="badge ok">UPLOAD_OK</span>
                  <h2 style="margin:8px 0;">文件上传成功</h2>
                  <p>文件名：<strong id="uploaded-name">{html.escape(meta['filename'])}</strong></p>
                  <p>字节数：<strong id="uploaded-size">{meta['size']}</strong></p>
                  <p>服务端 SHA-256：<code id="uploaded-sha256">{meta['sha256']}</code></p>
                  <p style="margin-top:16px;">
                    <a class="btn" id="download-link" href="/download/{meta['file_id']}">下载文件进行完整性比对</a>
                  </p>
                </div>
                """
                self._send_bytes(_render_layout("上传结果", body))
                return

            self._send_bytes(b"Method or route not found", status=HTTPStatus.NOT_FOUND, content_type="text/plain; charset=utf-8")

    return DemoHandler


class LocalDemoServer:
    """In-process threaded HTTP server bound strictly to 127.0.0.1."""

    def __init__(self, host: str = "127.0.0.1", port: int = 0) -> None:
        self.state = DemoServerState()
        self._httpd = ThreadingHTTPServer((host, port), _make_handler(self.state))
        self.host, self.port = self._httpd.server_address[:2]
        self._thread: Optional[threading.Thread] = None

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def start(self) -> "LocalDemoServer":
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()
        if self._thread is not None:
            self._thread.join(timeout=3.0)


@contextmanager
def run_local_demo_server(host: str = "127.0.0.1", port: int = 0) -> Iterator[str]:
    """Context manager yielding the localhost base URL for offline scaffold runs."""
    srv = LocalDemoServer(host=host, port=port).start()
    try:
        yield srv.base_url
    finally:
        srv.stop()


def main() -> int:
    parser = argparse.ArgumentParser(description="Start the offline local demo web server for Playwright scaffolds.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")
    args = parser.parse_args()

    srv = LocalDemoServer(host=args.host, port=args.port)
    print(f"[local_demo_site] Serving offline QA sandbox at {srv.base_url}")
    print("[local_demo_site] Press Ctrl+C to stop.")
    try:
        srv._httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[local_demo_site] Stopped cleanly.")
    finally:
        srv._httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
