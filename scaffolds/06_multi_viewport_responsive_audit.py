"""
06_multi_viewport_responsive_audit.py — 多终端视口响应式布局与横向溢出巡检脚手架

适用场景：
  - 前端改版或发版前，一键在 Desktop / Tablet / Mobile 三种标准视口下自动巡检
  - 检测是否存在横向滚动条溢出（scrollWidth > clientWidth）、元素越界裁切并留存分端截图

运行示例：
  python scaffolds/06_multi_viewport_responsive_audit.py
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

# === 1. 可替换配置区 ===
AUDIT_PATH = "/responsive-demo"
VIEWPORTS = [
    {"name": "desktop_1440x900", "width": 1440, "height": 900},
    {"name": "tablet_768x1024", "width": 768, "height": 1024},
    {"name": "mobile_390x844", "width": 390, "height": 844},
]


def run(base_url: str, out_dir: Path) -> Dict[str, Any]:
    save_dir = ensure_dir(out_dir / "06_multi_viewport_responsive_audit")
    target_url = f"{base_url}{AUDIT_PATH}"
    audit_results: List[Dict[str, Any]] = []

    with sync_playwright() as p:
        browser, mode = launch_chromium_sync(p, headless=True)

        for vp in VIEWPORTS:
            context = browser.new_context(viewport={"width": vp["width"], "height": vp["height"]})
            page = context.new_page()
            resp = page.goto(target_url, wait_until="networkidle")
            assert resp is not None and resp.status == 200

            metrics = page.evaluate(
                """() => {
                    const doc = document.documentElement;
                    const cards = Array.from(document.querySelectorAll('.resp-card'));
                    const clipped = cards.filter(el => el.getBoundingClientRect().right > window.innerWidth + 1).length;
                    const firstRowY = cards.length ? Math.round(cards[0].getBoundingClientRect().top) : 0;
                    const colsInFirstRow = cards.filter(el => Math.abs(el.getBoundingClientRect().top - firstRowY) < 5).length;
                    return {
                        innerWidth: window.innerWidth,
                        clientWidth: doc.clientWidth,
                        scrollWidth: doc.scrollWidth,
                        overflowPx: Math.max(0, doc.scrollWidth - doc.clientWidth),
                        cardCount: cards.length,
                        colsInFirstRow: colsInFirstRow,
                        clippedCards: clipped
                    };
                }"""
            )
            shot_path = save_dir / f"{vp['name']}.png"
            page.screenshot(path=str(shot_path), full_page=True)
            context.close()

            passed = metrics["overflowPx"] == 0 and metrics["clippedCards"] == 0
            audit_results.append(
                {
                    "viewport": vp["name"],
                    "size": f"{vp['width']}x{vp['height']}",
                    "metrics": metrics,
                    "screenshot": shot_path.name,
                    "passed": passed,
                }
            )

        browser.close()

    all_passed = all(r["passed"] for r in audit_results)
    report = {
        "scaffold": "06_multi_viewport_responsive_audit",
        "browser_mode": mode,
        "target_url": target_url,
        "all_passed": all_passed,
        "viewports": audit_results,
    }
    write_json(save_dir / "responsive_audit_report.json", report)

    if not all_passed:
        raise AssertionError("存在视口横向溢出或元素裁切，请查看 responsive_audit_report.json")

    cols_summary = ", ".join(f"{r['viewport'].split('_')[0]}={r['metrics']['colsInFirstRow']}列" for r in audit_results)
    print(f"[06 PASS] 3 端视口零横向溢出 ({cols_summary}) | 截图已保存至 {save_dir.name}")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Scaffold 06: Multi-viewport responsive layout audit")
    parser.add_argument("--base-url", default="", help="Target base URL")
    parser.add_argument("--out", default="outputs", help="Output directory")
    args = parser.parse_args()

    with resolve_base_url(args.base_url) as base_url:
        run(base_url, Path(args.out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
