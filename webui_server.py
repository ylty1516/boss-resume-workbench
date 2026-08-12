"""Loopback-only HTTP API and static server for the real WebUI workbench."""
from __future__ import annotations

import json
import mimetypes
import secrets
import time
import webbrowser
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, unquote, urlsplit

from browser_runtime import (
    BrowserRuntimeError,
    browser_has_recommend_page,
    connect_project_browser,
    describe_browser_readiness,
    ensure_project_browser,
    get_debug_port,
    inspect_project_browser,
    wait_for_recommend_page,
)
from paths import (
    CANDIDATES_PATH,
    CONFIG_PATH,
    CONTACT_QUEUE_PATH,
    JOB_CONFIG_DRAFT_PATH,
    get_workbench_task_state_path,
)
from webui_preview import get_webui_dir, _validate_webui_dir
from workbench_ai_config import (
    fetch_remote_models,
    load_ai_config_view,
    probe_ai_config,
    save_ai_config,
)
from workbench_data import (
    get_job_config_view,
    list_candidates,
    list_contact_queue,
    list_jobs,
    read_stats,
)
from workbench_greet import (
    build_greeting_sender,
    dry_run_greet,
    get_quota_snapshot,
    list_greet_candidates,
    mark_candidate_suitable,
    read_boss_remaining_from_page,
    run_workbench_greet,
)
from workbench_job_config import activate_draft, reset_draft_from_active, save_draft, validate_for_activate
from workbench_tasks import TaskConflictError, WorkbenchTaskManager
from storage import read_candidates_snapshot, save_candidates_all


CSP_POLICY = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "connect-src 'self'; object-src 'none'; base-uri 'none'; "
    "frame-ancestors 'none'"
)
FEATURES = {
    "scan": True,
    "contact_batch": False,
    # 筛选结果页单人真实打招呼已开放；批量联系仍关闭。
    "real_messaging": True,
}


class BadRequestError(ValueError):
    """The client supplied an invalid API request."""


@dataclass(frozen=True)
class Response:
    status: int
    body: bytes
    content_type: str = "application/json; charset=utf-8"


def _json_response(status: int, payload: Any) -> Response:
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return Response(status, body)


def _header(headers: dict[str, str], name: str) -> str:
    target = name.casefold()
    for key, value in headers.items():
        if key.casefold() == target:
            return str(value)
    return ""


def _public_browser(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        key: payload[key]
        for key in (
            "status",
            "message",
            "pid",
            "port",
            "recommend_ready",
            "platform",
            "profile_dir",
        )
        if key in payload
    }


def safe_static_path(root: Path, request_path: str) -> Path | None:
    clean = unquote(urlsplit(request_path).path)
    relative = "index.html" if clean in {"", "/"} else clean.lstrip("/")
    candidate = (root / relative).resolve(strict=False)
    root_resolved = root.resolve(strict=False)
    try:
        candidate.relative_to(root_resolved)
    except ValueError:
        return None
    return candidate


def format_sse(event: str, payload: Any) -> str:
    data = json.dumps(payload, ensure_ascii=False)
    return f"event: {event}\ndata: {data}\n\n"


def build_sse_events(
    previous_revision: int,
    revision: int,
    snapshot: dict[str, Any],
) -> list[tuple[str, dict[str, Any]]]:
    if revision == previous_revision:
        return [("heartbeat", {"revision": revision})]
    events = [("task", snapshot)]
    if snapshot.get("data_changed"):
        events.append(("data_changed", {"revision": revision}))
    return events


class WorkbenchApplication:
    """Protocol-independent API router used by the HTTP handler and tests."""

    def __init__(
        self,
        *,
        manager: WorkbenchTaskManager,
        csrf_token: str,
        origin: str,
        jobs_provider: Callable[[], list[dict[str, Any]]],
        candidates_provider: Callable[[str], list[dict[str, Any]]],
        queue_provider: Callable[[], list[dict[str, Any]]],
        stats_provider: Callable[[], dict[str, Any]],
        browser_status_provider: Callable[[], dict[str, Any]],
        browser_start_provider: Callable[[], dict[str, Any]],
        browser_scan_ready_provider: Callable[[dict[str, Any]], bool] | None = None,
        job_config_provider: Callable[[], dict[str, Any]] | None = None,
        job_draft_saver: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
        job_draft_validator: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
        job_activator: Callable[[bool], dict[str, Any]] | None = None,
        job_draft_resetter: Callable[[], dict[str, Any]] | None = None,
        greet_quota_provider: Callable[[str], dict[str, Any]] | None = None,
        greet_candidates_provider: Callable[[str], dict[str, Any]] | None = None,
        mark_suitable_provider: Callable[[str, str], dict[str, Any]] | None = None,
        greet_dry_run_provider: Callable[..., dict[str, Any]] | None = None,
        greet_start_provider: Callable[..., dict[str, Any]] | None = None,
        ai_config_provider: Callable[[], dict[str, Any]] | None = None,
        ai_config_saver: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
        ai_probe_provider: Callable[[], dict[str, Any]] | None = None,
        ai_models_provider: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    ) -> None:
        self.manager = manager
        self.csrf_token = csrf_token
        self.origin = origin.rstrip("/")
        self.jobs_provider = jobs_provider
        self.candidates_provider = candidates_provider
        self.queue_provider = queue_provider
        self.stats_provider = stats_provider
        self.browser_status_provider = browser_status_provider
        self.browser_start_provider = browser_start_provider
        self.browser_scan_ready_provider = browser_scan_ready_provider or (
            lambda _browser: True
        )
        self.job_config_provider = job_config_provider or (lambda: {})
        self.job_draft_saver = job_draft_saver or (lambda _payload: {"ok": False, "error": "未配置岗位草稿保存"})
        self.job_draft_validator = job_draft_validator or (lambda _payload: {"ok": False, "error": "未配置岗位体检"})
        self.job_activator = job_activator or (lambda _confirm: {"ok": False, "error": "未配置岗位启用"})
        self.job_draft_resetter = job_draft_resetter or (lambda: {"ok": False, "error": "未配置草稿重置"})
        self.greet_quota_provider = greet_quota_provider or (
            lambda _job: {"batch_allowed": False, "block_reason": "未配置额度服务"}
        )
        self.greet_candidates_provider = greet_candidates_provider or (
            lambda _job: {"auto": [], "pending": [], "approved_pending": []}
        )
        self.mark_suitable_provider = mark_suitable_provider or (
            lambda _candidate_id, _job: {"ok": False, "error": "未配置标记合适"}
        )
        self.greet_dry_run_provider = greet_dry_run_provider or (
            lambda _job, _limit=None, _candidate_ids=None: {
                "ok": False,
                "error": "未配置打招呼 dry-run",
            }
        )
        self.greet_start_provider = greet_start_provider or (
            lambda _job, _phrase, _limit=None, _candidate_ids=None: (
                _ for _ in ()
            ).throw(TaskConflictError("未配置打招呼执行器"))
        )
        self.ai_config_provider = ai_config_provider or (
            lambda: {"api_provider": "", "base_url": "", "model": "", "has_api_key": False}
        )
        self.ai_config_saver = ai_config_saver or (
            lambda _payload: {"ok": False, "error": "未配置 AI 保存"}
        )
        self.ai_probe_provider = ai_probe_provider or (
            lambda: {"ok": False, "message": "未配置连通测试"}
        )
        self.ai_models_provider = ai_models_provider or (
            lambda _payload: {"ok": False, "error": "未配置模型列表拉取", "models": [], "count": 0}
        )
        self.allowed_host = urlsplit(self.origin).netloc.casefold()

    def allows_host(self, headers: dict[str, str]) -> bool:
        host = _header(headers, "Host").strip().casefold()
        return bool(host) and secrets.compare_digest(host, self.allowed_host)

    def handle(
        self,
        method: str,
        target: str,
        headers: dict[str, str],
        body: bytes,
    ) -> Response:
        try:
            if not self.allows_host(headers):
                return _json_response(403, {"error": "拒绝无效 Host"})
            return self._handle(method.upper(), target, headers, body)
        except TaskConflictError as exc:
            return _json_response(409, {"error": str(exc)})
        except (BadRequestError, json.JSONDecodeError) as exc:
            return _json_response(400, {"error": str(exc)})
        except BrowserRuntimeError as exc:
            return _json_response(409, {"error": str(exc)})
        except Exception:
            return _json_response(500, {"error": "服务器内部错误"})

    def _handle(
        self,
        method: str,
        target: str,
        headers: dict[str, str],
        body: bytes,
    ) -> Response:
        parsed = urlsplit(target)
        path = parsed.path.rstrip("/") or "/"
        if method == "GET":
            if path == "/api/bootstrap":
                try:
                    from constants import APP_LINE, APP_VERSION

                    app_version = str(APP_VERSION)
                    app_line = str(APP_LINE)
                except Exception:
                    app_version = "2.28.0-macos-crossplatform"
                    app_line = "macos-crossplatform"
                return _json_response(200, {
                    "features": dict(FEATURES),
                    "app_version": app_version,
                    "app_line": app_line,
                    "csrf_token": self.csrf_token,
                    "task": self.manager.snapshot(),
                    "browser": _public_browser(self.browser_status_provider()),
                })
            if path == "/api/jobs":
                return _json_response(200, {"items": self.jobs_provider()})
            if path == "/api/jobs/config":
                return _json_response(200, self.job_config_provider())
            if path == "/api/ai/config":
                return _json_response(200, self.ai_config_provider())
            if path == "/api/greet/quota":
                job_name = parse_qs(parsed.query).get("job_name", [""])[0].strip()
                if not job_name:
                    raise BadRequestError("缺少 job_name")
                return _json_response(200, self.greet_quota_provider(job_name))
            if path == "/api/greet/candidates":
                job_name = parse_qs(parsed.query).get("job_name", [""])[0].strip()
                if not job_name:
                    raise BadRequestError("缺少 job_name")
                return _json_response(200, self.greet_candidates_provider(job_name))
            if path == "/api/candidates":
                query = parse_qs(parsed.query)
                job_name = query.get("job", [""])[0]
                scope = query.get("scope", ["latest"])[0]
                # Provider may accept only job_name; pass scope when supported.
                try:
                    items = self.candidates_provider(job_name, scope)  # type: ignore[misc]
                except TypeError:
                    items = self.candidates_provider(job_name)
                return _json_response(200, {"items": items, "scope": scope or "latest"})
            if path == "/api/contact-queue":
                return _json_response(200, {"items": self.queue_provider()})
            if path == "/api/stats":
                return _json_response(200, self.stats_provider())
            if path == "/api/browser/status":
                return _json_response(200, _public_browser(self.browser_status_provider()))
            if path == "/api/tasks/current":
                return _json_response(200, self.manager.snapshot())
            return _json_response(404, {"error": "接口不存在"})

        if method not in {"POST", "PUT"}:
            return _json_response(405, {"error": "请求方法不支持"})
        content_type = _header(headers, "Content-Type").split(";", 1)[0].strip().casefold()
        if content_type != "application/json":
            return _json_response(415, {"error": "仅接受 application/json"})
        if _header(headers, "Origin").rstrip("/") != self.origin:
            return _json_response(403, {"error": "拒绝非同源请求"})
        if not secrets.compare_digest(_header(headers, "X-Workbench-CSRF"), self.csrf_token):
            return _json_response(403, {"error": "CSRF token 无效"})
        payload = json.loads(body.decode("utf-8") or "{}")
        if not isinstance(payload, dict):
            raise BadRequestError("请求正文必须是 JSON 对象")

        if path == "/api/browser/start":
            return _json_response(200, _public_browser(self.browser_start_provider()))
        if path == "/api/tasks/current/stop":
            return _json_response(200, self.manager.stop_current())
        if path == "/api/jobs/draft":
            if method != "PUT":
                return _json_response(405, {"error": "请求方法不支持"})
            result = self.job_draft_saver(payload)
            if not result.get("ok"):
                return _json_response(400, result)
            return _json_response(200, result)
        if path == "/api/ai/config":
            if method != "PUT":
                return _json_response(405, {"error": "请求方法不支持"})
            result = self.ai_config_saver(payload)
            if not result.get("ok"):
                return _json_response(400, result)
            return _json_response(200, result)
        if path == "/api/ai/probe":
            if method != "POST":
                return _json_response(405, {"error": "请求方法不支持"})
            result = self.ai_probe_provider()
            status = 200 if result.get("ok") else 400
            return _json_response(status, result)
        if path == "/api/ai/models":
            if method != "POST":
                return _json_response(405, {"error": "请求方法不支持"})
            result = self.ai_models_provider(payload)
            status = 200 if result.get("ok") else 400
            return _json_response(status, result)
        if path == "/api/jobs/draft/validate":
            if method != "POST":
                return _json_response(405, {"error": "请求方法不支持"})
            return _json_response(200, self.job_draft_validator(payload))
        if path == "/api/jobs/draft/reset":
            if method != "POST":
                return _json_response(405, {"error": "请求方法不支持"})
            result = self.job_draft_resetter()
            if not result.get("ok"):
                return _json_response(400, result)
            return _json_response(200, result)
        if path == "/api/jobs/activate":
            if method != "POST":
                return _json_response(405, {"error": "请求方法不支持"})
            result = self.job_activator(bool(payload.get("confirm_warnings", False)))
            if not result.get("ok"):
                status = 409 if result.get("needs_warning_confirmation") else 400
                return _json_response(status, result)
            return _json_response(200, result)
        if path.startswith("/api/candidates/") and path.endswith("/mark-suitable"):
            if method != "POST":
                return _json_response(405, {"error": "请求方法不支持"})
            candidate_id = path[len("/api/candidates/"):-len("/mark-suitable")].strip("/")
            if not candidate_id:
                raise BadRequestError("缺少候选人标识")
            job_name = str(payload.get("job_name") or "").strip()
            result = self.mark_suitable_provider(candidate_id, job_name)
            if not result.get("ok"):
                return _json_response(400, result)
            return _json_response(200, result)
        if path == "/api/tasks/scan":
            if method != "POST":
                return _json_response(405, {"error": "请求方法不支持"})
            job_name = str(payload.get("job_name") or "").strip()
            known_jobs = {str(item.get("name") or "") for item in self.jobs_provider()}
            if job_name not in known_jobs:
                raise BadRequestError("岗位不存在或不可运行")
            browser = self.browser_status_provider()
            if browser.get("status") != "running":
                raise BrowserRuntimeError("项目专用浏览器未运行，请先启动并完成登录")
            if not self.browser_scan_ready_provider(browser):
                raise BrowserRuntimeError(
                    "当前没有打开 BOSS 推荐牛人页面，请在专用浏览器进入推荐牛人后再开始"
                )
            task = self.manager.start_scan(job_name, bool(payload.get("ai_eval", False)))
            return _json_response(202, task)
        if path == "/api/tasks/greet/dry-run":
            if method != "POST":
                return _json_response(405, {"error": "请求方法不支持"})
            if not FEATURES.get("real_messaging"):
                return _json_response(409, {"error": "真实打招呼尚未开放"})
            job_name = str(payload.get("job_name") or "").strip()
            if not job_name:
                raise BadRequestError("缺少 job_name")
            limit_raw = payload.get("limit")
            limit = None if limit_raw in (None, "") else int(limit_raw)
            candidate_ids = payload.get("candidate_ids") or []
            if not isinstance(candidate_ids, list):
                raise BadRequestError("candidate_ids 必须是数组")
            candidate_ids = [str(item).strip() for item in candidate_ids if str(item).strip()]
            # 结果页单人打招呼：未传 limit 时默认 1
            if candidate_ids and limit is None:
                limit = len(candidate_ids)
            result = self.greet_dry_run_provider(job_name, limit, candidate_ids)
            status = 200 if result.get("ok") else 400
            return _json_response(status, result)
        if path == "/api/tasks/greet":
            if method != "POST":
                return _json_response(405, {"error": "请求方法不支持"})
            if not FEATURES.get("real_messaging"):
                return _json_response(409, {"error": "真实打招呼尚未开放"})
            job_name = str(payload.get("job_name") or "").strip()
            confirm_phrase = str(payload.get("confirm_phrase") or "").strip()
            if not job_name:
                raise BadRequestError("缺少 job_name")
            if not confirm_phrase:
                raise BadRequestError("缺少确认短语")
            limit_raw = payload.get("limit")
            limit = None if limit_raw in (None, "") else int(limit_raw)
            candidate_ids = payload.get("candidate_ids") or []
            if not isinstance(candidate_ids, list):
                raise BadRequestError("candidate_ids 必须是数组")
            candidate_ids = [str(item).strip() for item in candidate_ids if str(item).strip()]
            if candidate_ids and limit is None:
                limit = len(candidate_ids)
            # 结果页当前只允许单人真实发送，避免误触批量
            if candidate_ids and len(candidate_ids) != 1:
                raise BadRequestError("筛选结果页每次只能向 1 人打招呼")
            browser = self.browser_status_provider()
            if browser.get("status") != "running":
                raise BrowserRuntimeError("项目专用浏览器未运行，请先启动并完成登录")
            task = self.greet_start_provider(
                job_name, confirm_phrase, limit, candidate_ids
            )
            return _json_response(202, task)
        return _json_response(404, {"error": "接口不存在"})


def _browser_status() -> dict[str, Any]:
    try:
        return describe_browser_readiness()
    except BrowserRuntimeError as exc:
        return {
            "status": "error",
            "port": get_debug_port(),
            "recommend_ready": False,
            "message": str(exc),
        }


def _browser_start() -> dict[str, Any]:
    instance = ensure_project_browser()
    # Give the default recommend URL a short chance to finish loading.
    ready = wait_for_recommend_page(port=instance.port, timeout=8.0)
    status = describe_browser_readiness(instance)
    if not ready and not status.get("recommend_ready"):
        status["message"] = (
            "专用浏览器已启动。请确认已登录 BOSS，并停留在推荐牛人页后再开始筛选"
        )
    return status


def _make_handler(app: WorkbenchApplication, static_root: Path):
    class Handler(BaseHTTPRequestHandler):
        server_version = "BossWorkbench/1"

        def do_GET(self) -> None:
            if self.path.startswith("/api/events") or self.path.startswith("/api/tasks/events"):
                self._serve_events()
                return
            if self.path.startswith("/api/"):
                self._serve_api("GET")
                return
            self._serve_static()

        def do_POST(self) -> None:
            self._serve_api("POST")

        def do_PUT(self) -> None:
            self._serve_api("PUT")

        def _serve_api(self, method: str) -> None:
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length > 1024 * 1024:
                self._send_response(_json_response(413, {"error": "请求正文过大"}))
                return
            body = self.rfile.read(length) if length else b""
            response = app.handle(method, self.path, dict(self.headers.items()), body)
            self._send_response(response)

        def _serve_static(self) -> None:
            path = safe_static_path(static_root, self.path)
            if path is None or not path.is_file():
                self._send_response(_json_response(404, {"error": "资源不存在"}))
                return
            content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            self._send_response(Response(200, path.read_bytes(), content_type))

        def _serve_events(self) -> None:
            if not app.allows_host(dict(self.headers.items())):
                self._send_response(_json_response(403, {"error": "拒绝无效 Host"}))
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self._security_headers()
            self.end_headers()
            revision = -1
            try:
                while True:
                    previous_revision = revision
                    revision, snapshot = app.manager.wait_for_revision(revision, 15.0)
                    for event, payload in build_sse_events(previous_revision, revision, snapshot):
                        self.wfile.write(format_sse(event, payload).encode("utf-8"))
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                return

        def _send_response(self, response: Response) -> None:
            self.send_response(response.status)
            self.send_header("Content-Type", response.content_type)
            self.send_header("Content-Length", str(len(response.body)))
            self.send_header("Cache-Control", "no-store")
            self._security_headers()
            self.end_headers()
            self.wfile.write(response.body)

        def _security_headers(self) -> None:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", CSP_POLICY)

        def log_message(self, _format: str, *_args) -> None:
            return

    return Handler


def serve_workbench(*, port: int = 8096, open_browser: bool = True) -> int:
    """Serve the real workbench on loopback; no messaging API is exposed."""
    if not 1024 <= int(port) <= 65535:
        print(f"工作台端口超出范围：{port}")
        return 2
    static_root = get_webui_dir()
    try:
        _validate_webui_dir(static_root)
    except FileNotFoundError as exc:
        print(exc)
        return 1
    origin = f"http://127.0.0.1:{int(port)}"

    def _jobs() -> list[dict[str, Any]]:
        return list_jobs(CONFIG_PATH, JOB_CONFIG_DRAFT_PATH)

    def _job_config() -> dict[str, Any]:
        return get_job_config_view(CONFIG_PATH, JOB_CONFIG_DRAFT_PATH)

    def _save_job_draft(payload: dict[str, Any]) -> dict[str, Any]:
        return save_draft(
            payload,
            draft_path=JOB_CONFIG_DRAFT_PATH,
            active_path=CONFIG_PATH,
        )

    def _validate_job_draft(payload: dict[str, Any]) -> dict[str, Any]:
        issues = validate_for_activate(payload)
        return {
            "ok": not any(str(item.get("severity") or "") == "error" for item in issues),
            "issues": issues,
        }

    def _activate_jobs(confirm_warnings: bool) -> dict[str, Any]:
        return activate_draft(
            draft_path=JOB_CONFIG_DRAFT_PATH,
            active_path=CONFIG_PATH,
            confirm_warnings=confirm_warnings,
        )

    def _reset_job_draft() -> dict[str, Any]:
        return reset_draft_from_active(
            draft_path=JOB_CONFIG_DRAFT_PATH,
            active_path=CONFIG_PATH,
        )

    def _active_job_config() -> dict[str, Any]:
        return get_job_config_view(CONFIG_PATH, JOB_CONFIG_DRAFT_PATH).get("active") or {}

    def _read_boss_remaining() -> int | None:
        try:
            browser = _browser_status()
            if browser.get("status") != "running":
                return None
            page = connect_project_browser()
            return read_boss_remaining_from_page(page)
        except Exception:
            return None

    def _greet_quota(job_name: str) -> dict[str, Any]:
        return get_quota_snapshot(
            job_name,
            candidates=read_candidates_snapshot(str(CANDIDATES_PATH)),
            job_config=_active_job_config(),
            boss_remaining=_read_boss_remaining(),
        )

    def _greet_candidates(job_name: str) -> dict[str, Any]:
        return list_greet_candidates(
            job_name,
            candidates=read_candidates_snapshot(str(CANDIDATES_PATH)),
            job_config=_active_job_config(),
        )

    def _mark_suitable(candidate_id: str, job_name: str) -> dict[str, Any]:
        candidates = read_candidates_snapshot(str(CANDIDATES_PATH))
        result = mark_candidate_suitable(
            candidates,
            candidate_id=candidate_id,
            job_name=job_name,
        )
        if result.get("ok"):
            save_candidates_all(candidates, str(CANDIDATES_PATH))
        return result

    def _greet_dry_run(
        job_name: str,
        limit: int | None = None,
        candidate_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        return dry_run_greet(
            job_name,
            candidates=read_candidates_snapshot(str(CANDIDATES_PATH)),
            job_config=_active_job_config(),
            boss_remaining=_read_boss_remaining(),
            limit=limit,
            candidate_ids=candidate_ids,
        )

    def _greet_runner(
        job_name: str,
        *,
        confirm_phrase: str,
        limit: int | None = None,
        boss_remaining: int | None = None,
        candidate_ids: list[str] | None = None,
        progress_callback=None,
        stop_event=None,
    ) -> dict[str, Any]:
        candidates = read_candidates_snapshot(str(CANDIDATES_PATH))
        try:
            page = connect_project_browser()
        except Exception as exc:
            return {
                "ok": False,
                "error": f"无法连接专用浏览器：{exc}",
                "sent": 0,
                "failed": 0,
                "pending": 0,
                "stopped_reason": "browser_unavailable",
            }
        live_remaining = boss_remaining
        if live_remaining is None:
            live_remaining = read_boss_remaining_from_page(page)
        sender = build_greeting_sender(page, stop_event=stop_event)
        result = run_workbench_greet(
            job_name,
            candidates=candidates,
            job_config=_active_job_config(),
            boss_remaining=live_remaining,
            confirm_phrase=confirm_phrase,
            sender=sender,
            limit=limit,
            candidate_ids=candidate_ids,
            progress_callback=progress_callback,
            stop_event=stop_event,
        )
        # Persist any pending/sent mutations even if the batch stopped early.
        save_candidates_all(candidates, str(CANDIDATES_PATH))
        return result

    manager = WorkbenchTaskManager(
        get_workbench_task_state_path(),
        greet_runner=_greet_runner,
    )

    def _start_greet(
        job_name: str,
        confirm_phrase: str,
        limit: int | None = None,
        candidate_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        return manager.start_greet(
            job_name,
            confirm_phrase=confirm_phrase,
            limit=limit,
            boss_remaining=_read_boss_remaining(),
            candidate_ids=candidate_ids,
        )

    app = WorkbenchApplication(
        manager=manager,
        csrf_token=secrets.token_urlsafe(32),
        origin=origin,
        jobs_provider=_jobs,
        candidates_provider=lambda job="", scope="latest": list_candidates(
            CANDIDATES_PATH, job, scope=scope
        ),
        queue_provider=lambda: list_contact_queue(CANDIDATES_PATH, CONTACT_QUEUE_PATH),
        stats_provider=lambda: read_stats(CANDIDATES_PATH),
        browser_status_provider=_browser_status,
        browser_start_provider=_browser_start,
        browser_scan_ready_provider=lambda browser: browser_has_recommend_page(browser),
        job_config_provider=_job_config,
        job_draft_saver=_save_job_draft,
        job_draft_validator=_validate_job_draft,
        job_activator=_activate_jobs,
        job_draft_resetter=_reset_job_draft,
        greet_quota_provider=_greet_quota,
        greet_candidates_provider=_greet_candidates,
        mark_suitable_provider=_mark_suitable,
        greet_dry_run_provider=_greet_dry_run,
        greet_start_provider=_start_greet,
        ai_config_provider=load_ai_config_view,
        ai_config_saver=lambda payload: save_ai_config(payload, probe=bool(payload.get("probe"))),
        ai_probe_provider=probe_ai_config,
        ai_models_provider=lambda payload: fetch_remote_models(
            provider=str(payload.get("api_provider") or ""),
            base_url=str(payload.get("base_url") or ""),
            api_key=str(payload.get("api_key") or ""),
            persist=True,
        ),
    )
    handler = _make_handler(app, static_root)
    try:
        server = ThreadingHTTPServer(("127.0.0.1", int(port)), handler)
    except OSError as exc:
        print(f"无法启动工作台（端口 {port}）：{exc}")
        return 1
    server.daemon_threads = True
    print(f"真实招聘工作台：{origin}")
    print("仅允许本机访问；网页沟通与发送能力已禁用。按 Ctrl+C 关闭。")
    if open_browser:
        webbrowser.open(origin)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n工作台已关闭。")
    finally:
        server.server_close()
    return 0
