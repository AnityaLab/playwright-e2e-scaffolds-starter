# Playwright E2E & QA Automation Scaffolds Starter (Python)

**Python + Playwright 合规自动化与端到端测试 · 3 套离线免费体验脚手架**

[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Playwright](https://img.shields.io/badge/Playwright-Headless%20Chromium-2EAD33)](https://playwright.dev/python/)
[![100% Offline Demo](https://img.shields.io/badge/Demo%20Site-100%25%20Offline%20Localhost-blue)](#quick-start--2-步离线运行)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Full 12-Scaffold Pack](https://img.shields.io/badge/%E5%AE%8C%E6%95%B4%E7%89%88%2012%20%E5%A5%97%E8%84%9A%E6%89%8B%E6%9E%B6-%C2%A559%20mbd.pub-orange)](https://mbd.pub/o/bread/YZaZm51tZg==)

> **100% 本地离线可跑，零外网依赖 | 100% Offline Local Verification, Zero External Dependencies**
>
> - **中文**：本仓库提供《**Python + Playwright 合规自动化与端到端测试 12 套开箱脚手架包**》中的 **3 套核心脚手架 + 100% 离线本地演示站（`local_demo_site.py`）+ 环境自检脚本（`verify_env.py`）**，拉下来即可在本地真实 Headless Chromium 中完整跑通。
>   👉 **获取完整版 12 套生产级脚手架 + GitHub Actions CI + 批跑器 + FAQ 排错指南（¥59）**：[**点击前往面包多 (mbd.pub) 获取完整版 →**](https://mbd.pub/o/bread/YZaZm51tZg==)
> - **English**: This starter repository includes **3 production-structured Python + Playwright E2E/QA scaffolds**, a self-contained **100% offline localhost demo server (`local_demo_site.py`)**, and an environment health-check script (`verify_env.py`) so you can validate real Headless Chromium execution locally in minutes.
>   👉 **Get the Full 12-Scaffold Pack + GitHub Actions CI + Batch Runner + FAQ Guide (¥59)**: [**Full 12-Scaffold Pack on mbd.pub →**](https://mbd.pub/o/bread/YZaZm51tZg==)

---

## Showcase / 项目总览与视觉回归效果

![Playwright 12 Scaffolds Cover](assets/cover_1280x640.jpg)

![Full 12-Scaffold Visual Preview Sheet](assets/preview_sheet_web.jpg)

### Visual Pixel-Diff Regression Triptych (Included in Full 12-Scaffold Pack)
![Visual Regression Diff Triptych](assets/diff_changed_triptych.png)

---

## What's Included in This Free Starter / 免费体验版包含内容

| File / 文件 | Description / 核心功能 |
| :--- | :--- |
| `local_demo_site.py` | 100% offline stdlib `http.server` multi-page test web app (health pages, paginated tables, responsive grid, fault routes) — zero external network requests. |
| `pw_helpers.py` | Shared Playwright Chromium launch helpers, deterministic wait/timeout utilities, and structured report writers. |
| `verify_env.py` | 5-step local environment check (Python 3.9+, Playwright/Pillow/NumPy/Pytest/OpenPyXL, offline server boot, Headless Chromium navigation check). |
| `scaffolds/01_health_smoke_check.py` | Release smoke gate: checks HTTP status codes, `console.error`, `pageerror`, broken images, and runs a negative-probe self-verification. |
| `scaffolds/02_paginated_table_to_csv_excel.py` | Multi-page HTML table pagination extractor with primary-key deduplication and UTF-8-SIG CSV / JSON / XLSX export. |
| `scaffolds/06_multi_viewport_responsive_audit.py` | Multi-viewport responsive layout audit across Desktop (`1440×900`), Tablet (`768×1024`), and Mobile (`390×844`) with horizontal overflow detection and full-page screenshots. |

---

## Quick Start / 2 步离线运行

```bash
# 1. Install dependencies, Chromium runtime, and run environment self-check
pip install -r requirements.txt
playwright install chromium
python3 verify_env.py

# 2. Run all 3 starter scaffolds against the built-in offline demo site
python3 scaffolds/01_health_smoke_check.py --out teaser_outputs
python3 scaffolds/02_paginated_table_to_csv_excel.py --out teaser_outputs
python3 scaffolds/06_multi_viewport_responsive_audit.py --out teaser_outputs
```

All generated JSON reports, CSV/XLSX tables, and responsive PNG screenshots are saved to `teaser_outputs/`.

---

## Upgrade to the Full 12-Scaffold Pack / 升级完整版 12 套脚手架包（¥59）

👉 **[立即获取完整版 12 套脚手架（¥59 · 面包多 mbd.pub）](https://mbd.pub/o/bread/YZaZm51tZg==)** | **[Get Full 12-Scaffold Pack (¥59)](https://mbd.pub/o/bread/YZaZm51tZg==)**

In addition to the 3 starter scaffolds above, the full pack includes **9 more engineering scaffolds + GitHub Actions CI workflow + `run_all.py` batch runner + `FAQ与环境排错指南.md`**:

| # | Scaffold / 脚手架 | Capability / 核心工程能力 |
| :--- | :--- | :--- |
| 03 | `03_auth_storage_state_reuse.py` | Single login + `storage_state.json` session reuse across browser contexts & 401 guard check |
| 04 | `04_api_route_mock_and_assert.py` | `page.route` API mocking and response contract assertions |
| 05 | `05_pdf_and_fullpage_evidence.py` | Timestamped A4 PDF + 2x full-page PNG + SHA-256 evidence manifest archiving |
| 07 | `07_file_upload_download_verify.py` | Deterministic file upload & download round-trip with 3-way SHA-256 integrity check |
| 08 | `08_slow_network_retry_resilience.py` | HTTP 503 exponential backoff retry + timeout guard + HTTP 500 failure screenshot/HTML capture |
| 09 | `09_visual_pixel_diff_regression.py` | Local Pillow + NumPy pixel-level visual regression diff with red-highlighted triptych |
| 10 | `10_concurrent_context_pool.py` | `asyncio` + `Semaphore` bounded concurrent browser context pool |
| 11 | `11_pytest_ci_regression_suite.py` | Pytest fixture architecture + multi-step wizard E2E + JUnit XML report for CI/CD |
| 12 | `12_scheduled_monitor_with_html_report.py` | Scheduled availability monitor + standalone HTML status dashboard |

---

## More Free Starter Kits by AnityaLab

- 📈 [**sci-plot-templates-starter**](https://github.com/AnityaLab/sci-plot-templates-starter) — Publication-ready 300 DPI Nature/Science/Cell Python & Matplotlib scientific plotting templates (3 free templates + style engine)
- 📊 [**excel-pdf-offline-toolbox-starter**](https://github.com/AnityaLab/excel-pdf-offline-toolbox-starter) — 100% offline local Python Excel & PDF office automation toolbox (3 free scripts + sample data generator)

## License

MIT License — see [LICENSE](LICENSE).
