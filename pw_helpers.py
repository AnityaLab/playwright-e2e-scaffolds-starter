"""
pw_helpers.py — Playwright 合规自动化公共工具模块

职责边界：
  1. 统一解析目标站点 URL（优先 --base-url / DEMO_BASE_URL，未提供时自动拉起本地离线演示站）
  2. 提供跨平台 Chromium 启动封装（优先 Playwright 默认内核；若版本未下载，自动回退至本机已缓存
     ms-playwright Chromium 或系统 Chrome/Edge，解决离线环境与弱网报错）
  3. 统一输出目录管理、UTC/本地时间戳与 JSON 报告写入

合规声明：本模块不包含任何身份伪造、指纹对抗或安全校验规避逻辑，仅用于自有与授权站点测试与合规自动化。
"""

from __future__ import annotations

import glob
import json
import os
import platform
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

from local_demo_site import run_local_demo_server


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def utc_timestamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def write_json(path: Path, data: Any) -> Path:
    ensure_dir(path.parent)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _discover_cached_chromium_executables() -> List[str]:
    """Find locally installed Playwright Chromium or Chrome binaries without touching network."""
    candidates: List[str] = []
    explicit = os.environ.get("PW_EXECUTABLE_PATH", "").strip()
    if explicit and Path(explicit).is_file():
        candidates.append(explicit)

    system = platform.system()
    home = Path.home()

    patterns: List[str] = []
    if system == "Darwin":
        cache_root = home / "Library" / "Caches" / "ms-playwright"
        patterns.extend(
            [
                str(cache_root / "chromium-*" / "chrome-mac*" / "Google Chrome for Testing.app" / "Contents" / "MacOS" / "Google Chrome for Testing"),
                str(cache_root / "chromium-*" / "chrome-mac*" / "Chromium.app" / "Contents" / "MacOS" / "Chromium"),
            ]
        )
        system_bins = [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        ]
    elif system == "Windows":
        local_app = Path(os.environ.get("LOCALAPPDATA", str(home / "AppData" / "Local")))
        cache_root = local_app / "ms-playwright"
        patterns.extend(
            [
                str(cache_root / "chromium-*" / "chrome-win*" / "chrome.exe"),
            ]
        )
        system_bins = [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        ]
    else:
        cache_root = home / ".cache" / "ms-playwright"
        patterns.extend(
            [
                str(cache_root / "chromium-*" / "chrome-linux*" / "chrome"),
            ]
        )
        system_bins = [
            "/usr/bin/chromium",
            "/usr/bin/chromium-browser",
            "/usr/bin/google-chrome",
        ]

    for pat in patterns:
        matches = sorted(glob.glob(pat), reverse=True)
        for m in matches:
            if os.path.isfile(m) and m not in candidates:
                candidates.append(m)

    for sb in system_bins:
        if os.path.isfile(sb) and sb not in candidates:
            candidates.append(sb)

    return candidates


def launch_chromium_sync(playwright_obj: Any, headless: bool = True, **kwargs: Any) -> Tuple[Any, str]:
    """Launch Chromium synchronously with graceful fallback to local cached Chromium/Chrome."""
    explicit = os.environ.get("PW_EXECUTABLE_PATH", "").strip()
    if explicit and Path(explicit).is_file():
        browser = playwright_obj.chromium.launch(headless=headless, executable_path=explicit, **kwargs)
        return browser, f"env:{Path(explicit).name}"

    try:
        browser = playwright_obj.chromium.launch(headless=headless, **kwargs)
        return browser, "playwright-default"
    except Exception as first_err:
        last_err: Exception = first_err
        for exe in _discover_cached_chromium_executables():
            try:
                browser = playwright_obj.chromium.launch(headless=headless, executable_path=exe, **kwargs)
                return browser, f"local-cache:{Path(exe).name}"
            except Exception as exc:
                last_err = exc
        raise RuntimeError(
            "无法启动 Chromium。请运行 `playwright install chromium`，或设置环境变量 PW_EXECUTABLE_PATH 指向本机 Chrome/Chromium。"
        ) from last_err


async def launch_chromium_async(playwright_obj: Any, headless: bool = True, **kwargs: Any) -> Tuple[Any, str]:
    """Launch Chromium asynchronously with graceful fallback to local cached Chromium/Chrome."""
    explicit = os.environ.get("PW_EXECUTABLE_PATH", "").strip()
    if explicit and Path(explicit).is_file():
        browser = await playwright_obj.chromium.launch(headless=headless, executable_path=explicit, **kwargs)
        return browser, f"env:{Path(explicit).name}"

    try:
        browser = await playwright_obj.chromium.launch(headless=headless, **kwargs)
        return browser, "playwright-default"
    except Exception as first_err:
        last_err: Exception = first_err
        for exe in _discover_cached_chromium_executables():
            try:
                browser = await playwright_obj.chromium.launch(headless=headless, executable_path=exe, **kwargs)
                return browser, f"local-cache:{Path(exe).name}"
            except Exception as exc:
                last_err = exc
        raise RuntimeError(
            "无法启动 Chromium。请运行 `playwright install chromium`，或设置环境变量 PW_EXECUTABLE_PATH 指向本机 Chrome/Chromium。"
        ) from last_err


@contextmanager
def resolve_base_url(base_url: Optional[str] = None) -> Iterator[str]:
    """Use supplied base_url / DEMO_BASE_URL, or spin up an ephemeral offline demo server."""
    target = (base_url or os.environ.get("DEMO_BASE_URL", "")).strip().rstrip("/")
    if target:
        yield target
        return
    with run_local_demo_server() as url:
        yield url
