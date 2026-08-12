"""Launch and attach only to the project's dedicated browser profile."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

import psutil
from DrissionPage import ChromiumOptions, ChromiumPage

from paths import BASE_DIR


WINDOWS_DEBUG_PORT = 19222
OTHER_DEBUG_PORT = 9222
DEFAULT_START_URL = "https://www.zhipin.com/web/chat/recommend"
RECOMMEND_PAGE_MARKERS = (
    "zhipin.com/web/chat/recommend",
    "zhipin.com/web/frame/recommend",
)
_APP_DIR_NAME = "BossResumeFilter"


class BrowserRuntimeError(RuntimeError):
    """The dedicated browser cannot be launched or safely identified."""


@dataclass(frozen=True)
class BrowserInstance:
    pid: int
    port: int
    profile_dir: Path


def get_browser_profile_dir() -> Path:
    """Return the persistent profile used only by this application."""
    override = os.environ.get("BOSS_RESUME_FILTER_BROWSER_PROFILE", "").strip()
    if override:
        return Path(override).expanduser().resolve(strict=False)
    if sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA")
        root = (
            Path(local_app_data)
            if local_app_data
            else Path.home() / "AppData" / "Local"
        )
        return root / _APP_DIR_NAME / "BrowserProfile"
    return BASE_DIR / "browser" / "profile"


def get_debug_port() -> int:
    """Return the dedicated CDP port, rejecting malformed overrides."""
    default = WINDOWS_DEBUG_PORT if sys.platform == "win32" else OTHER_DEBUG_PORT
    raw = os.environ.get("BOSS_RESUME_FILTER_BROWSER_PORT", str(default)).strip()
    try:
        port = int(raw)
    except ValueError as exc:
        raise BrowserRuntimeError(f"浏览器调试端口不是整数：{raw}") from exc
    if not 1024 <= port <= 65535:
        raise BrowserRuntimeError(f"浏览器调试端口超出范围：{port}")
    return port


def _normalized_path(value: str | Path) -> str:
    path = Path(str(value).strip().strip('"')).expanduser().resolve(strict=False)
    return os.path.normcase(os.path.normpath(str(path)))


def _argument_value(arguments: Iterable[str], name: str) -> str:
    args = list(arguments)
    prefix = f"{name}="
    for index, argument in enumerate(args):
        if argument.startswith(prefix):
            return argument[len(prefix):].strip().strip('"')
        if argument == name and index + 1 < len(args):
            return args[index + 1].strip().strip('"')
    return ""


def _command_uses_profile(arguments: Iterable[str], profile_dir: Path) -> bool:
    value = _argument_value(arguments, "--user-data-dir")
    return bool(value) and _normalized_path(value) == _normalized_path(profile_dir)


def _command_uses_port(arguments: Iterable[str], port: int) -> bool:
    return _argument_value(arguments, "--remote-debugging-port") == str(port)


def _listener_pids(port: int) -> set[int]:
    try:
        connections = psutil.net_connections(kind="tcp")
    except (OSError, psutil.Error) as exc:
        raise BrowserRuntimeError(f"无法检查浏览器调试端口：{exc}") from exc

    pids: set[int] = set()
    unknown_owner = False
    for connection in connections:
        address = connection.laddr
        if not address or address.port != port:
            continue
        if connection.status != psutil.CONN_LISTEN:
            continue
        if connection.pid is None:
            unknown_owner = True
        else:
            pids.add(connection.pid)
    if unknown_owner:
        raise BrowserRuntimeError(
            f"端口 {port} 已被占用，但 Windows 未提供进程归属；为避免误连已停止"
        )
    return pids


def inspect_project_browser(
    profile_dir: Path | None = None,
    port: int | None = None,
) -> BrowserInstance | None:
    """Return the owned browser or fail closed when the port is foreign."""
    profile = (profile_dir or get_browser_profile_dir()).resolve(strict=False)
    debug_port = port or get_debug_port()
    pids = _listener_pids(debug_port)
    if not pids:
        return None
    if len(pids) != 1:
        raise BrowserRuntimeError(
            f"端口 {debug_port} 同时对应多个进程，无法确认专用浏览器归属"
        )

    pid = next(iter(pids))
    try:
        command = psutil.Process(pid).cmdline()
    except (OSError, psutil.Error) as exc:
        raise BrowserRuntimeError(
            f"无法读取端口 {debug_port} 的进程信息；为避免误连已停止"
        ) from exc
    if not _command_uses_profile(command, profile) or not _command_uses_port(
        command, debug_port
    ):
        raise BrowserRuntimeError(
            f"端口 {debug_port} 已被其他程序占用，不会连接该浏览器。"
            "请关闭占用程序后重试"
        )
    return BrowserInstance(pid=pid, port=debug_port, profile_dir=profile)


def list_browser_targets(port: int | None = None, *, timeout: float = 1.5) -> list[dict[str, Any]]:
    """Read CDP target list from the dedicated browser without attaching."""
    debug_port = int(port or get_debug_port())
    url = f"http://127.0.0.1:{debug_port}/json/list"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8", errors="replace"))
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, UnicodeError) as exc:
        raise BrowserRuntimeError(f"无法读取专用浏览器页面列表：{exc}") from exc
    if not isinstance(payload, list):
        raise BrowserRuntimeError("专用浏览器页面列表格式无效")
    return [item for item in payload if isinstance(item, dict)]


def browser_has_recommend_page(
    browser: BrowserInstance | dict[str, Any] | None = None,
    *,
    port: int | None = None,
    timeout: float = 1.5,
) -> bool:
    """Return True when the dedicated browser currently has a recommend page."""
    if isinstance(browser, BrowserInstance):
        debug_port = browser.port
    elif isinstance(browser, dict) and browser.get("port") is not None:
        try:
            debug_port = int(browser.get("port"))
        except (TypeError, ValueError):
            debug_port = port or get_debug_port()
    else:
        debug_port = port or get_debug_port()
    targets = list_browser_targets(debug_port, timeout=timeout)
    for target in targets:
        haystack = " ".join(
            str(target.get(key) or "") for key in ("url", "title", "devtoolsFrontendUrl")
        ).casefold()
        if any(marker in haystack for marker in RECOMMEND_PAGE_MARKERS):
            return True
    return False


def _profile_processes(profile_dir: Path) -> list[int]:
    pids: list[int] = []
    for process in psutil.process_iter(["pid", "cmdline"]):
        try:
            command = process.info.get("cmdline") or []
            if _command_uses_profile(command, profile_dir):
                pids.append(int(process.info["pid"]))
        except (OSError, psutil.Error, TypeError, ValueError):
            continue
    return pids


def _windows_browser_candidates() -> list[Path]:
    env = os.environ
    candidates: list[Path] = []
    roots = [
        env.get("PROGRAMFILES(X86)"),
        env.get("PROGRAMFILES"),
        env.get("LOCALAPPDATA"),
    ]
    for root in filter(None, roots):
        candidates.append(
            Path(root) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
        )
    for root in filter(None, roots):
        candidates.append(
            Path(root) / "Google" / "Chrome" / "Application" / "chrome.exe"
        )
    return candidates


def find_browser_executable() -> Path:
    """Prefer system Edge on Windows, then fall back to Chrome."""
    override = os.environ.get("BOSS_RESUME_FILTER_BROWSER_PATH", "").strip()
    if override:
        path = Path(override).expanduser()
        if path.is_file():
            return path.resolve()
        raise BrowserRuntimeError(f"指定的浏览器不存在：{path}")

    candidates: list[Path] = []
    command_names: tuple[str, ...]
    if sys.platform == "win32":
        candidates.extend(_windows_browser_candidates())
        command_names = ("msedge.exe", "chrome.exe")
    else:
        candidates.append(BASE_DIR / "browser" / "chrome" / "chrome")
        command_names = (
            "microsoft-edge",
            "microsoft-edge-stable",
            "google-chrome",
            "google-chrome-stable",
            "chromium",
        )
    for path in candidates:
        if path.is_file():
            return path.resolve()
    for name in command_names:
        found = shutil.which(name)
        if found:
            return Path(found).resolve()
    raise BrowserRuntimeError(
        "未找到 Microsoft Edge 或 Google Chrome。Windows 10/11 默认自带 Edge；"
        "也可通过 BOSS_RESUME_FILTER_BROWSER_PATH 指定浏览器路径"
    )


def _launch_process(command: list[str]) -> subprocess.Popen:
    kwargs = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = (
            subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
        )
    else:
        kwargs["start_new_session"] = True
    return subprocess.Popen(command, **kwargs)


def ensure_project_browser(
    start_url: str = DEFAULT_START_URL,
    *,
    timeout: float = 20.0,
) -> BrowserInstance:
    """Reuse or launch the visible browser backed by the persistent profile."""
    profile = get_browser_profile_dir().resolve(strict=False)
    port = get_debug_port()
    current = inspect_project_browser(profile, port)
    if current:
        return current

    profile_users = _profile_processes(profile)
    if profile_users:
        raise BrowserRuntimeError(
            "项目专用 profile 正被另一个浏览器进程使用，但它没有监听项目调试端口。"
            "请先关闭该专用浏览器后重试"
        )

    profile.mkdir(parents=True, exist_ok=True)
    browser = find_browser_executable()
    command = [
        str(browser),
        f"--remote-debugging-port={port}",
        "--remote-debugging-address=127.0.0.1",
        f"--user-data-dir={profile}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-background-mode",
        "--lang=zh-CN",
        "--start-maximized",
    ]
    if sys.platform.startswith("linux"):
        command.append("--no-sandbox")
    command.append(start_url)
    process = _launch_process(command)

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        current = inspect_project_browser(profile, port)
        if current:
            return current
        return_code = process.poll()
        if return_code is not None:
            raise BrowserRuntimeError(
                f"专用浏览器启动失败，进程退出码：{return_code}"
            )
        time.sleep(0.15)
    raise BrowserRuntimeError(f"等待专用浏览器启动超时（端口 {port}）")


def validate_project_browser_page(page) -> BrowserInstance:
    """Verify that an externally supplied page belongs to the dedicated browser."""
    instance = inspect_project_browser()
    if instance is None:
        raise BrowserRuntimeError("项目专用浏览器未运行，不接受外部浏览器页面")
    address = str(getattr(page, "address", "")).strip().rstrip("/").casefold()
    expected = f"127.0.0.1:{instance.port}"
    if address != expected:
        raise BrowserRuntimeError(
            f"外部页面地址 {address or '(未知)'} 不属于项目专用浏览器 {expected}"
        )
    return instance


def connect_project_browser(start_url: str = DEFAULT_START_URL):
    """Connect DrissionPage only after the browser's ownership is verified."""
    instance = ensure_project_browser(start_url)
    options = ChromiumOptions(read_file=False)
    options.set_address(f"127.0.0.1:{instance.port}")
    options.existing_only(True)
    try:
        page = ChromiumPage(options)
    except Exception as exc:
        raise BrowserRuntimeError(f"连接项目专用浏览器失败：{exc}") from exc
    inspect_project_browser(instance.profile_dir, instance.port)
    return page
