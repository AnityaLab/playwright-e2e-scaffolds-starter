"""
verify_env.py — Playwright 合规自动化脚手架包环境一键自检脚本
运行方式：python verify_env.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


def main() -> int:
    print("=" * 60)
    print("  Python + Playwright 合规自动化 12 套脚手架 · 环境自检")
    print("=" * 60)

    py = sys.version_info
    print(f"[1/5] Python 版本: {py.major}.{py.minor}.{py.micro}", end="")
    if (py.major, py.minor) < (3, 9):
        print("  [FAIL] 请升级至 Python 3.9+")
        return 1
    print("  [OK]")

    print("[2/5] 核心依赖检查:")
    deps = [
        ("playwright", True),
        ("PIL", True),
        ("numpy", True),
        ("pytest", True),
        ("openpyxl", False),
    ]
    missing_req = []
    for mod_name, required in deps:
        try:
            mod = __import__(mod_name)
            ver = getattr(mod, "__version__", "installed")
            tag = "[OK]"
            print(f"      - {mod_name:<12s}: {ver:<12s} {tag}")
        except ImportError:
            tag = "[FAIL]" if required else "[OPTIONAL]"
            print(f"      - {mod_name:<12s}: 未安装        {tag}")
            if required:
                missing_req.append(mod_name)

    if missing_req:
        print("\n请先安装缺失依赖：pip install -r requirements.txt")
        return 1

    from local_demo_site import run_local_demo_server
    from pw_helpers import launch_chromium_sync
    from playwright.sync_api import sync_playwright

    print("[3/5] 启动本地离线演示站点自测:")
    t0 = time.perf_counter()
    with run_local_demo_server() as base_url:
        print(f"      - 离线服务地址: {base_url}  [OK]")

        print("[4/5] 启动 Headless Chromium 并访问离线页面:")
        with sync_playwright() as p:
            browser, mode = launch_chromium_sync(p, headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 720})
            resp = page.goto(f"{base_url}/", wait_until="networkidle")
            status = resp.status if resp else 0
            title = page.title()
            browser.close()
        elapsed = time.perf_counter() - t0
        if status != 200:
            print(f"      - 访问失败: HTTP {status}  [FAIL]")
            return 1
        print(f"      - 浏览器启动模式: {mode}")
        print(f"      - 页面响应: HTTP {status} | 标题: {title} ({elapsed:.2f}s)  [OK]")

    scaffolds_dir = ROOT_DIR / "scaffolds"
    scaffold_files = sorted(scaffolds_dir.glob("[0-1][0-9]_*.py")) if scaffolds_dir.exists() else []
    print(f"[5/5] 脚手架目录检查: 发现 {len(scaffold_files)} 套脚手架脚本  [OK]")

    print("=" * 60)
    print("  自检全部通过！运行 `python scaffolds/01_health_smoke_check.py --out teaser_outputs` 即可开始离线体验。")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
