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
    if sys.platform == "darwin":
        return (
            Path.home()
            / "Library"
            / "Application Support"
            / _APP_DIR_NAME
            / "BrowserProfile"
        )
    # Linux / other source runtimes stay inside the project tree.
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
    text = os.path.normpath(str(path))
    # Windows paths are case-insensitive; Unix paths are case-sensitive.
    if sys.platform == "win32":
        return os.path.normcase(text)
    return text


def _argument_value(arguments: Iterable[str], name: str) -> str:
    args = list(arguments)
    prefix = f"{name}="
    for index, argument in enumerate(args):
        if argument.startswith(prefix):
            return argument[len(prefix) :].strip().strip('"')
        if argument == name and index + 1 < len(args):
            return args[index + 1].strip().strip('"')
    return ""


def _command_uses_profile(arguments: Iterable[str], profile_dir: Path) -> bool:
    value = _argument_value(arguments, "--user-data-dir")
    return bool(value) and _normalized_path(value) == _normalized_path(profile_dir)


def _command_uses_port(arguments: Iterable[str], port: int) -> bool:
    return _argument_value(arguments, "--remote-debugging-port") == str(port)


def _listener_pids_from_connections(port: int) -> set[int]:
    """Best-effort owner PIDs via TCP listen table.

    On macOS, non-root processes often cannot see other users' sockets and may
    also miss same-user Chromium listeners. Callers must fall back to cmdline
    scanning when this returns empty.
    """
    try:
        connections = psutil.net_connections(kind="tcp")
    except (OSError, psutil.AccessDenied, psutil.Error) as exc:
        # macOS frequently raises AccessDenied here; treat as "unknown".
        if sys.platform == "darwin":
            return set()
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
    if unknown_owner and sys.platform == "win32":
        raise BrowserRuntimeError(
            f"端口 {port} 已被占用，但 Windows 未提供进程归属；为避免误连已停止"
        )
    return pids


def _listener_pids_from_cmdline(port: int) -> set[int]:
    """Find processes advertising the dedicated remote-debugging port."""
    pids: set[int] = set()
    for process in psutil.process_iter(["pid", "cmdline"]):
        try:
            command = process.info.get("cmdline") or []
            if _command_uses_port(command, port):
                pids.add(int(process.info["pid"]))
        except (OSError, psutil.Error, TypeError, ValueError):
            continue
    return pids


def _listener_pids(port: int) -> set[int]:
    pids = _listener_pids_from_connections(port)
    if pids:
        return pids
    return _listener_pids_from_cmdline(port)


def _cdp_is_alive(port: int, *, timeout: float = 1.0) -> bool:
    url = f"http://127.0.0.1:{port}/json/version"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8", errors="replace"))
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, UnicodeError):
        return False
    return isinstance(payload, dict) and bool(payload)


def inspect_project_browser(
    profile_dir: Path | None = None,
    port: int | None = None,
) -> BrowserInstance | None:
    """Return the owned browser or fail closed when the port is foreign."""
    profile = (profile_dir or get_browser_profile_dir()).resolve(strict=False)
    debug_port = port or get_debug_port()
    pids = _listener_pids(debug_port)

    # macOS/Linux fallback: CDP is up but net_connections/cmdline race left pids empty.
    if not pids and _cdp_is_alive(debug_port):
        for process in psutil.process_iter(["pid", "cmdline"]):
            try:
                command = process.info.get("cmdline") or []
                if _command_uses_profile(command, profile) and _command_uses_port(
                    command, debug_port
                ):
                    pids.add(int(process.info["pid"]))
            except (OSError, psutil.Error, TypeError, ValueError):
                continue
        if not pids:
            raise BrowserRuntimeError(
                f"端口 {debug_port} 上已有浏览器调试服务，但无法确认是否为本项目专用 profile。"
                "请关闭其他自动化浏览器后重试，或设置 BOSS_RESUME_FILTER_BROWSER_PORT 换端口"
            )

    if not pids:
        return None
    if len(pids) != 1:
        # Prefer the process that matches our profile when multiple appear
        # (Chrome spawns helpers that may also inherit args on some platforms).
        matching: list[int] = []
        for pid in pids:
            try:
                command = psutil.Process(pid).cmdline()
            except (OSError, psutil.Error):
                continue
            if _command_uses_profile(command, profile) and _command_uses_port(
                command, debug_port
            ):
                matching.append(pid)
        if len(matching) == 1:
            pids = {matching[0]}
        else:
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


def wait_for_recommend_page(
    *,
    port: int | None = None,
    timeout: float = 25.0,
    poll_interval: float = 0.5,
) -> bool:
    """Poll until a recommend page appears, or return False on timeout."""
    deadline = time.monotonic() + max(0.5, float(timeout))
    debug_port = port or get_debug_port()
    while time.monotonic() < deadline:
        try:
            if browser_has_recommend_page(port=debug_port, timeout=1.0):
                return True
        except BrowserRuntimeError:
            pass
        time.sleep(max(0.1, float(poll_interval)))
    return False


def describe_browser_readiness(
    browser: BrowserInstance | dict[str, Any] | None = None,
    *,
    port: int | None = None,
) -> dict[str, Any]:
    """Return a small status blob for WebUI / diagnostics."""
    debug_port = port or get_debug_port()
    instance: BrowserInstance | None
    if isinstance(browser, BrowserInstance):
        instance = browser
        debug_port = browser.port
    else:
        try:
            instance = inspect_project_browser(port=debug_port)
        except BrowserRuntimeError as exc:
            return {
                "status": "error",
                "port": debug_port,
                "platform": sys.platform,
                "recommend_ready": False,
                "message": str(exc),
            }
    if instance is None:
        return {
            "status": "stopped",
            "port": debug_port,
            "platform": sys.platform,
            "recommend_ready": False,
            "message": "专用浏览器未运行",
        }
    try:
        recommend_ready = browser_has_recommend_page(instance)
        message = (
            "推荐牛人页已就绪"
            if recommend_ready
            else "专用浏览器已运行，但尚未打开推荐牛人页"
        )
    except BrowserRuntimeError as exc:
        recommend_ready = False
        message = f"专用浏览器已运行，但页面列表读取失败：{exc}"
    return {
        "status": "running",
        "pid": instance.pid,
        "port": instance.port,
        "platform": sys.platform,
        "recommend_ready": recommend_ready,
        "profile_dir": str(instance.profile_dir),
        "message": message,
    }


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


def _macos_browser_candidates() -> list[Path]:
    """Standard Chromium app bundle locations on macOS."""
    home = Path.home()
    app_roots = [
        Path("/Applications"),
        home / "Applications",
    ]
    # Prefer Chrome for automation stability, then Edge.
    bundle_relpaths = [
        Path("Google Chrome.app") / "Contents" / "MacOS" / "Google Chrome",
        Path("Chromium.app") / "Contents" / "MacOS" / "Chromium",
        Path("Microsoft Edge.app") / "Contents" / "MacOS" / "Microsoft Edge",
        Path("Google Chrome Canary.app") / "Contents" / "MacOS" / "Google Chrome Canary",
    ]
    candidates: list[Path] = []
    for root in app_roots:
        for rel in bundle_relpaths:
            candidates.append(root / rel)
    return candidates


def _linux_browser_candidates() -> list[Path]:
    return [
        BASE_DIR / "browser" / "chrome" / "chrome",
        Path("/usr/bin/google-chrome"),
        Path("/usr/bin/google-chrome-stable"),
        Path("/usr/bin/chromium"),
        Path("/usr/bin/chromium-browser"),
        Path("/usr/bin/microsoft-edge"),
        Path("/usr/bin/microsoft-edge-stable"),
        Path("/snap/bin/chromium"),
    ]


def find_browser_executable() -> Path:
    """Locate Edge/Chrome/Chromium for the current platform."""
    override = os.environ.get("BOSS_RESUME_FILTER_BROWSER_PATH", "").strip()
    if override:
        path = Path(override).expanduser()
        # Allow pointing at a macOS .app bundle.
        if path.suffix == ".app" and path.is_dir():
            mac_binary = path / "Contents" / "MacOS" / path.stem
            # Chrome's binary name is "Google Chrome", stem of .app is "Google Chrome"
            if not mac_binary.is_file():
                # Try common binary names inside the bundle.
                mac_os_dir = path / "Contents" / "MacOS"
                if mac_os_dir.is_dir():
                    nested = sorted(p for p in mac_os_dir.iterdir() if p.is_file())
                    if nested:
                        return nested[0].resolve()
            if mac_binary.is_file():
                return mac_binary.resolve()
        if path.is_file():
            return path.resolve()
        raise BrowserRuntimeError(f"指定的浏览器不存在：{path}")

    candidates: list[Path] = []
    command_names: tuple[str, ...]
    if sys.platform == "win32":
        candidates.extend(_windows_browser_candidates())
        command_names = ("msedge.exe", "chrome.exe")
    elif sys.platform == "darwin":
        candidates.extend(_macos_browser_candidates())
        command_names = (
            "google-chrome",
            "chromium",
            "microsoft-edge",
            "chrome",
        )
    else:
        candidates.extend(_linux_browser_candidates())
        command_names = (
            "microsoft-edge",
            "microsoft-edge-stable",
            "google-chrome",
            "google-chrome-stable",
            "chromium",
            "chromium-browser",
        )

    for path in candidates:
        if path.is_file():
            return path.resolve()
    for name in command_names:
        found = shutil.which(name)
        if found:
            return Path(found).resolve()

    if sys.platform == "darwin":
        raise BrowserRuntimeError(
            "未找到 Google Chrome 或 Microsoft Edge。"
            "请先安装 Chrome（推荐），或设置环境变量 "
            "BOSS_RESUME_FILTER_BROWSER_PATH 指向浏览器可执行文件 / .app"
        )
    if sys.platform == "win32":
        raise BrowserRuntimeError(
            "未找到 Microsoft Edge 或 Google Chrome。Windows 10/11 默认自带 Edge；"
            "也可通过 BOSS_RESUME_FILTER_BROWSER_PATH 指定浏览器路径"
        )
    raise BrowserRuntimeError(
        "未找到 Chrome / Chromium / Edge。"
        "请安装浏览器或通过 BOSS_RESUME_FILTER_BROWSER_PATH 指定路径"
    )


def _launch_process(command: list[str]) -> subprocess.Popen:
    kwargs: dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = (
            subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS  # type: ignore[attr-defined]
        )
    else:
        kwargs["start_new_session"] = True
    return subprocess.Popen(command, **kwargs)


def ensure_project_browser(
    start_url: str = DEFAULT_START_URL,
    *,
    timeout: float = 25.0,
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
    ]
    # --start-maximized is mainly useful on Windows; keep it there only.
    if sys.platform == "win32":
        command.append("--start-maximized")
    if sys.platform.startswith("linux"):
        command.append("--no-sandbox")
    # macOS automation is more reliable when Chrome skips some session restore prompts.
    if sys.platform == "darwin":
        command.append("--disable-session-crashed-bubble")
        command.append("--disable-features=TranslateUI")
    command.append(start_url)
    process = _launch_process(command)

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        current = inspect_project_browser(profile, port)
        if current:
            return current
        # Also accept CDP-alive + matching profile process during cold start races.
        if _cdp_is_alive(port):
            for pid in _profile_processes(profile):
                try:
                    command_line = psutil.Process(pid).cmdline()
                except (OSError, psutil.Error):
                    continue
                if _command_uses_port(command_line, port):
                    return BrowserInstance(pid=pid, port=port, profile_dir=profile)
        return_code = process.poll()
        if return_code is not None:
            hint = ""
            if sys.platform == "darwin":
                hint = (
                    "。macOS 请确认已安装 Google Chrome，并允许终端/Python 控制浏览器；"
                    "也可设置 BOSS_RESUME_FILTER_BROWSER_PATH"
                )
            raise BrowserRuntimeError(
                f"专用浏览器启动失败，进程退出码：{return_code}{hint}"
            )
        time.sleep(0.15)
    platform_hint = ""
    if sys.platform == "darwin":
        platform_hint = (
            "。若反复超时：1) 手动打开 Chrome 确认可联网；"
            "2) 检查 9222 端口是否被占用；"
            "3) 设置 BOSS_RESUME_FILTER_BROWSER_PATH 指向 Chrome"
        )
    raise BrowserRuntimeError(f"等待专用浏览器启动超时（端口 {port}）{platform_hint}")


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
