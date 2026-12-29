"""
02_paginated_table_to_csv_excel.py — 多页 HTML 表格自动翻页、去重与 CSV/JSON/Excel 导出脚手架

适用场景：
  - 企业内部管理后台、报表系统或授权系统的多页数据表格归档
  - 自动沿「下一页」按钮翻页提取，按唯一主键去重（解决游标分页跨页重复行问题）
  - 一键同时输出 UTF-8-SIG CSV（Excel 双击不乱码）、结构化 JSON 与原生 XLSX 工作簿

运行示例：
  python scaffolds/02_paginated_table_to_csv_excel.py
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from playwright.sync_api import sync_playwright
from pw_helpers import ensure_dir, launch_chromium_sync, resolve_base_url, write_json

# === 1. 可替换配置区 ===
START_PATH = "/table?page=1"
TABLE_SELECTOR = "#records-table"
NEXT_BUTTON_SELECTOR = "a.next-page"
DEDUP_KEY = "record_id"
MAX_PAGES = 20


def _export_excel(path: Path, rows: List[Dict[str, Any]], headers: List[str]) -> bool:
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
    except ImportError:
        return False

    wb = Workbook()
    ws = wb.active
    ws.title = "ExtractedRecords"
    ws.append(headers)
    header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font

    for row in rows:
        ws.append([row.get(h, "") for h in headers])

    for col in ws.columns:
        max_len = max(len(str(c.value or "")) for c in col)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 4, 36)

    wb.save(path)
    return True


def run(base_url: str, out_dir: Path) -> Dict[str, Any]:
    save_dir = ensure_dir(out_dir / "02_paginated_table_to_csv_excel")
    raw_rows: List[Dict[str, Any]] = []
    pages_visited = 0

    with sync_playwright() as p:
        browser, mode = launch_chromium_sync(p, headless=True)
        page = browser.new_page()
        page.goto(f"{base_url}{START_PATH}", wait_until="networkidle")

        for _ in range(MAX_PAGES):
            pages_visited += 1
            page.wait_for_selector(f"{TABLE_SELECTOR} tbody tr")
            extracted = page.evaluate(
                """(selector) => {
                    const trs = Array.from(document.querySelectorAll(selector + ' tbody tr'));
                    return trs.map(tr => {
                        const tds = Array.from(tr.querySelectorAll('td')).map(td => td.innerText.trim());
                        return {
                            record_id: tds[0] || '',
                            service_name: tds[1] || '',
                            region: tds[2] || '',
                            status: tds[3] || '',
                            latency_ms: Number(tds[4] || 0),
                            updated_at: tds[5] || ''
                        };
                    });
                }""",
                TABLE_SELECTOR,
            )
            raw_rows.extend(extracted)

            next_btn = page.locator(NEXT_BUTTON_SELECTOR)
            if next_btn.count() == 0:
                break
            with page.expect_navigation(wait_until="networkidle"):
                next_btn.first.click()

        browser.close()

    # 按主键稳定去重，保留首次出现顺序
    seen = set()
    dedup_rows: List[Dict[str, Any]] = []
    duplicate_ids: List[str] = []
    for row in raw_rows:
        key = row[DEDUP_KEY]
        if key in seen:
            duplicate_ids.append(key)
            continue
        seen.add(key)
        dedup_rows.append(row)

    headers = ["record_id", "service_name", "region", "status", "latency_ms", "updated_at"]
    csv_path = save_dir / "extracted_records.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        writer.writerows(dedup_rows)

    json_path = write_json(
        save_dir / "extracted_records.json",
        {
            "pages_visited": pages_visited,
            "raw_count": len(raw_rows),
            "unique_count": len(dedup_rows),
            "duplicates_removed": duplicate_ids,
            "records": dedup_rows,
        },
    )

    xlsx_path = save_dir / "extracted_records.xlsx"
    xlsx_ok = _export_excel(xlsx_path, dedup_rows, headers)

    if len(dedup_rows) != 34 or len(duplicate_ids) != 2:
        raise AssertionError(
            f"去重结果不符预期: raw={len(raw_rows)}, unique={len(dedup_rows)}, dups={len(duplicate_ids)}"
        )

    print(
        f"[02 PASS] 翻页 {pages_visited} 页 | 原始 {len(raw_rows)} 行 -> 去重 {len(dedup_rows)} 行 "
        f"| CSV/JSON{'/XLSX' if xlsx_ok else ''} 已导出至 {save_dir.name}"
    )
    return {
        "browser_mode": mode,
        "pages_visited": pages_visited,
        "raw_count": len(raw_rows),
        "unique_count": len(dedup_rows),
        "csv": csv_path.name,
        "json": json_path.name,
        "xlsx": xlsx_path.name if xlsx_ok else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Scaffold 02: Paginated table extraction with dedup")
    parser.add_argument("--base-url", default="", help="Target base URL")
    parser.add_argument("--out", default="outputs", help="Output directory")
    args = parser.parse_args()

    with resolve_base_url(args.base_url) as base_url:
        run(base_url, Path(args.out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
