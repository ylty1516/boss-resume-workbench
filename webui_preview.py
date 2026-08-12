"""Serve the packaged WebUI as a local, read-only static preview."""
from __future__ import annotations

import functools
import http.server
import sys
import webbrowser
from pathlib import Path


CSP_POLICY = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "connect-src 'none'; object-src 'none'; base-uri 'none'; "
    "frame-ancestors 'none'"
)

REQUIRED_ASSETS = (
    "index.html",
    "styles.css",
    "app.js",
    "wave.js",
    "three.core.min.js",
    "three.module.min.js",
)


class _PreviewHandler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("Pragma", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", CSP_POLICY)
        super().end_headers()

    def log_message(self, _format: str, *_args) -> None:
        return


class _PreviewServer(http.server.ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def get_webui_dir() -> Path:
    """Return the source or PyInstaller data directory containing the preview."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "webui"
    return Path(__file__).resolve().parent / "webui"


def _validate_webui_dir(directory: Path) -> None:
    missing = [name for name in REQUIRED_ASSETS if not (directory / name).is_file()]
    if missing:
        raise FileNotFoundError("静态工作台资源不完整：" + ", ".join(missing))


def serve_webui_preview(
    *,
    port: int = 8096,
    open_browser: bool = True,
) -> int:
    """Serve on loopback only; this preview has no API or browser controls."""
    if not 1024 <= port <= 65535:
        print(f"静态工作台端口超出范围：{port}")
        return 2

    directory = get_webui_dir()
    try:
        _validate_webui_dir(directory)
    except FileNotFoundError as exc:
        print(exc)
        return 1

    handler = functools.partial(_PreviewHandler, directory=str(directory))
    try:
        server = _PreviewServer(("127.0.0.1", port), handler)
    except OSError as exc:
        print(f"无法启动静态工作台（端口 {port}）：{exc}")
        return 1

    url = f"http://127.0.0.1:{port}"
    print(f"静态工作台预览：{url}")
    print("此页面不连接后端、BOSS 或项目专用浏览器。按 Ctrl+C 关闭。")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n静态工作台已关闭。")
    finally:
        server.server_close()
    return 0
