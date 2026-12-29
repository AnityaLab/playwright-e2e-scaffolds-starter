"""
01_health_smoke_check.py — 站点可用性 + 控制台报错 + 裂图检测门禁脚手架

适用场景：
  - 上线前/发布后对关键页面执行自动化健康冒烟门禁
  - 捕获 HTTP 非 2xx/3xx 响应、JS console.error、未捕获 pageerror、裂图（naturalWidth == 0）
  - 同时附带反向探针校验，确认检测门禁本身能准确揪出坏图与控制台异常

运行示例：
  python scaffolds/01_health_smoke_check.py
  python scaffolds/01_health_smoke_check.py --base-url http://127.0.0.1:8765 --out outputs
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from playwright.sync_api import sync_playwright
from pw_helpers import ensure_dir, launch_chromium_sync, resolve_base_url, write_json

# === 1. 可替换配置区（上线巡检时替换为自己的业务路径） ===
TARGET_PATHS = ["/", "/table?page=1", "/ajax-list", "/report-evidence", "/responsive-demo"]
MAX_LOAD_MS = 5000


def audit_single_page(page: Any, url: str) -> Dict[str, Any]:
    console_errors: List[str] = []
    page_errors: List[str] = []
    failed_requests: List[Dict[str, Any]] = []

    def on_console(msg: Any) -> None:
        if msg.type == "error":
            console_errors.append(msg.text)

    def on_pageerror(err: Any) -> None:
        page_errors.append(str(err))

    def on_response(resp: Any) -> None:
        if resp.status >= 400:
            failed_requests.append({"url": resp.url, "status": resp.status})

    page.on("console", on_console)
    page.on("pageerror", on_pageerror)
    page.on("response", on_response)

    try:
        resp = page.goto(url, wait_until="networkidle", timeout=MAX_LOAD_MS)
        status = resp.status if resp else 0

        # 检查页面内所有 <img> 是否成功解码且宽高有效
        broken_images = page.evaluate(
            """() => {
                return Array.from(document.querySelectorAll('img')).filter(
                    img => !img.complete || img.naturalWidth === 0
                ).map(img => ({ src: img.getAttribute('src'), alt: img.alt || '' }));
            }"""
        )
        total_images = page.locator("img").count()
        passed = (
            200 <= status < 400
            and len(console_errors) == 0
            and len(page_errors) == 0
            and len(failed_requests) == 0
            and len(broken_images) == 0
        )
        return {
            "url": url,
            "http_status": status,
            "total_images": total_images,
            "broken_images": broken_images,
            "console_errors": console_errors,
            "page_errors": page_errors,
            "failed_requests": failed_requests,
            "passed": passed,
        }
    finally:
        page.remove_listener("console", on_console)
        page.remove_listener("pageerror", on_pageerror)
        page.remove_listener("response", on_response)


def run(base_url: str, out_dir: Path) -> Dict[str, Any]:
    save_dir = ensure_dir(out_dir / "01_health_smoke_check")
    results: List[Dict[str, Any]] = []

    with sync_playwright() as p:
        browser, mode = launch_chromium_sync(p, headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()

        for path in TARGET_PATHS:
            results.append(audit_single_page(page, f"{base_url}{path}"))

        # 反向探针自验：访问模拟坏图+控制台异常参数，验证门禁能可靠拦截
        negative_probe = audit_single_page(page, f"{base_url}/?broken_img=1&console_err=1")
        browser.close()

    all_healthy_passed = all(r["passed"] for r in results)
    negative_caught = (
        not negative_probe["passed"]
        and len(negative_probe["broken_images"]) >= 1
        and len(negative_probe["console_errors"]) >= 1
    )

    report = {
        "scaffold": "01_health_smoke_check",
        "browser_mode": mode,
        "pages_checked": len(results),
        "all_healthy_passed": all_healthy_passed,
        "negative_gate_verified": negative_caught,
        "results": results,
        "negative_probe": negative_probe,
    }
    write_json(save_dir / "health_smoke_report.json", report)

    if not all_healthy_passed:
        raise AssertionError("存在健康巡检未通过的页面，请查看 health_smoke_report.json")
    if not negative_caught:
        raise AssertionError("反向探针未按预期捕获坏图或控制台报错")

    print(
        f"[01 PASS] {len(results)}/{len(results)} 页零报错/零裂图 | 反向门禁探针已验证 | 报告: {save_dir.name}/health_smoke_report.json"
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Scaffold 01: Health smoke check & broken image gate")
    parser.add_argument("--base-url", default="", help="Target base URL (empty = start offline demo server)")
    parser.add_argument("--out", default="outputs", help="Output directory")
    args = parser.parse_args()

    with resolve_base_url(args.base_url) as base_url:
        run(base_url, Path(args.out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
