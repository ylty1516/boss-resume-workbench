"""Persistent single-task coordinator for the WebUI workbench."""
from __future__ import annotations

import copy
import os
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import psutil

from safe_json_store import load_json_snapshot, save_json_snapshot
from workbench_scan import run_workbench_scan


TASK_VERSION = 1
ACTIVE_STATUSES = frozenset({"queued", "running", "stopping"})
TERMINAL_STATUSES = frozenset({"idle", "completed", "failed", "stopped"})
ALL_STATUSES = ACTIVE_STATUSES | TERMINAL_STATUSES
MAX_LOGS = 200
MAX_LOG_LENGTH = 500
_TASK_FILE_LOCK = threading.RLock()
_FILE_LOCK_TIMEOUT_SECONDS = 3.0
_FILE_LOCK_STALE_SECONDS = 30.0


class TaskConflictError(RuntimeError):
    """Only one workbench task may run at a time."""


@contextmanager
def _exclusive_file_lock(path: Path):
    lock_path = Path(str(path) + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + _FILE_LOCK_TIMEOUT_SECONDS
    fd: int | None = None
    while fd is None:
        try:
            fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode("ascii"))
        except FileExistsError:
            try:
                if time.time() - lock_path.stat().st_mtime > _FILE_LOCK_STALE_SECONDS:
                    lock_path.unlink()
                    continue
            except FileNotFoundError:
                continue
            if time.monotonic() >= deadline:
                raise TimeoutError("工作台任务状态正被其他进程占用")
            time.sleep(0.05)
    try:
        yield
    finally:
        os.close(fd)
        try:
            lock_path.unlink()
        except FileNotFoundError:
            pass


def _process_is_alive(pid: int) -> bool:
    return pid > 0 and psutil.pid_exists(pid)


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _idle_snapshot() -> dict[str, Any]:
    return {
        "version": TASK_VERSION,
        "task_id": "",
        "owner_pid": 0,
        "kind": "scan",
        "status": "idle",
        "job_name": "",
        "ai_eval": False,
        "progress": 0,
        "message": "尚未运行筛选任务",
        "logs": [],
        "started_at": "",
        "finished_at": "",
        "error": "",
        "data_changed": False,
    }


def validate_task_snapshot(payload: Any) -> None:
    if not isinstance(payload, dict):
        raise ValueError("工作台任务状态必须是对象")
    if payload.get("version") != TASK_VERSION:
        raise ValueError("工作台任务状态版本无效")
    if payload.get("status") not in ALL_STATUSES:
        raise ValueError("工作台任务状态无效")
    if not isinstance(payload.get("owner_pid", 0), int):
        raise ValueError("工作台任务 owner_pid 必须是整数")
    if not isinstance(payload.get("logs"), list):
        raise ValueError("工作台任务日志必须是列表")
    if not isinstance(payload.get("progress"), int):
        raise ValueError("工作台任务进度必须是整数")


class WorkbenchTaskManager:
    """Own one background scan and publish revisioned state snapshots."""

    def __init__(
        self,
        state_path: str | Path,
        *,
        scan_runner: Callable[..., int] = run_workbench_scan,
        greet_runner: Callable[..., dict[str, Any]] | None = None,
    ) -> None:
        self.state_path = Path(state_path)
        self.backup_path = Path(str(self.state_path) + ".bak")
        self._scan_runner = scan_runner
        self._greet_runner = greet_runner
        self._condition = threading.Condition(threading.RLock())
        self._revision = 0
        self._stop_event: threading.Event | None = None
        self._thread: threading.Thread | None = None
        with _TASK_FILE_LOCK, _exclusive_file_lock(self.state_path):
            loaded = self._load_disk_state()
            self._state = dict(loaded) if loaded else _idle_snapshot()
            self._state["owner_pid"] = int(self._state.get("owner_pid") or 0)
            self._state["logs"] = [dict(item) for item in self._state.get("logs", [])]
            if self._state["status"] in ACTIVE_STATUSES and not _process_is_alive(self._state["owner_pid"]):
                self._state.update({
                    "owner_pid": 0,
                    "status": "failed",
                    "message": "上次筛选任务异常中断",
                    "finished_at": _now(),
                    "error": "服务上次在任务执行中退出，未自动恢复",
                    "data_changed": False,
                })
                self._persist_locked(file_locked=True)

    @property
    def revision(self) -> int:
        with self._condition:
            return self._revision

    def snapshot(self) -> dict[str, Any]:
        with self._condition:
            return copy.deepcopy(self._state)

    def start_scan(self, job_name: str, ai_eval: bool) -> dict[str, Any]:
        clean_job = str(job_name or "").strip()
        if not clean_job:
            raise ValueError("筛选岗位不能为空")
        with self._condition, _TASK_FILE_LOCK, _exclusive_file_lock(self.state_path):
            latest = self._load_disk_state()
            if latest and latest["status"] in ACTIVE_STATUSES:
                raise TaskConflictError("已有筛选任务正在运行")
            self._stop_event = threading.Event()
            self._state = {
                "version": TASK_VERSION,
                "task_id": uuid.uuid4().hex,
                "owner_pid": os.getpid(),
                "kind": "scan",
                "status": "queued",
                "job_name": clean_job,
                "ai_eval": bool(ai_eval),
                "progress": 0,
                "message": "筛选任务已排队",
                "logs": [],
                "started_at": _now(),
                "finished_at": "",
                "error": "",
                "data_changed": False,
            }
            self._publish_locked(file_locked=True)
            thread = threading.Thread(
                target=self._run_scan,
                args=(clean_job, bool(ai_eval), self._stop_event),
                name=f"workbench-scan-{self._state['task_id'][:8]}",
                daemon=True,
            )
            self._thread = thread
            thread.start()
            return copy.deepcopy(self._state)

    def start_greet(
        self,
        job_name: str,
        *,
        confirm_phrase: str,
        limit: int | None = None,
        boss_remaining: int | None = None,
        candidate_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        clean_job = str(job_name or "").strip()
        if not clean_job:
            raise ValueError("打招呼岗位不能为空")
        if self._greet_runner is None:
            raise TaskConflictError("当前服务未配置打招呼执行器")
        clean_ids = [str(item).strip() for item in (candidate_ids or []) if str(item).strip()]
        with self._condition, _TASK_FILE_LOCK, _exclusive_file_lock(self.state_path):
            latest = self._load_disk_state()
            if latest and latest["status"] in ACTIVE_STATUSES:
                raise TaskConflictError("已有任务正在运行")
            self._stop_event = threading.Event()
            self._state = {
                "version": TASK_VERSION,
                "task_id": uuid.uuid4().hex,
                "owner_pid": os.getpid(),
                "kind": "greet",
                "status": "queued",
                "job_name": clean_job,
                "ai_eval": False,
                "progress": 0,
                "message": "打招呼任务已排队",
                "logs": [],
                "started_at": _now(),
                "finished_at": "",
                "error": "",
                "data_changed": False,
            }
            self._publish_locked(file_locked=True)
            thread = threading.Thread(
                target=self._run_greet,
                args=(
                    clean_job,
                    str(confirm_phrase or ""),
                    limit,
                    boss_remaining,
                    clean_ids,
                    self._stop_event,
                ),
                name=f"workbench-greet-{self._state['task_id'][:8]}",
                daemon=True,
            )
            self._thread = thread
            thread.start()
            return copy.deepcopy(self._state)

    def stop_current(self) -> dict[str, Any]:
        with self._condition:
            if self._state["status"] not in ACTIVE_STATUSES:
                return copy.deepcopy(self._state)
            if int(self._state.get("owner_pid") or 0) != os.getpid() or self._stop_event is None:
                raise TaskConflictError("当前服务不是该任务的执行进程，不能停止")
            self._stop_event.set()
            self._state["status"] = "stopping"
            self._state["message"] = "正在安全停止任务"
            self._append_log_locked("正在安全停止任务")
            self._publish_locked()
            return copy.deepcopy(self._state)

    def wait_for_revision(
        self,
        revision: int,
        timeout: float,
    ) -> tuple[int, dict[str, Any]]:
        with self._condition:
            self._condition.wait_for(
                lambda: self._revision > revision,
                timeout=max(0.0, float(timeout)),
            )
            return self._revision, copy.deepcopy(self._state)

    def _run_scan(
        self,
        job_name: str,
        ai_eval: bool,
        stop_event: threading.Event,
    ) -> None:
        with self._condition:
            self._state["status"] = "running"
            self._state["message"] = "筛选任务已启动"
            self._append_log_locked("筛选任务已启动")
            self._publish_locked()
        try:
            code = self._scan_runner(
                job_name,
                ai_eval,
                progress_callback=self._on_progress,
                stop_event=stop_event,
            )
        except Exception as exc:
            with self._condition:
                self._finish_locked(
                    "stopped" if stop_event.is_set() else "failed",
                    "任务已停止" if stop_event.is_set() else "筛选任务执行失败",
                    error="" if stop_event.is_set() else str(exc),
                )
            return
        with self._condition:
            if stop_event.is_set():
                self._finish_locked("stopped", "任务已停止")
            elif int(code or 0) == 0:
                self._state["progress"] = 100
                self._state["data_changed"] = True
                self._finish_locked("completed", "筛选任务已完成")
            else:
                self._finish_locked(
                    "failed",
                    "筛选任务未完成",
                    error=f"筛选退出码：{int(code)}",
                )

    def _run_greet(
        self,
        job_name: str,
        confirm_phrase: str,
        limit: int | None,
        boss_remaining: int | None,
        candidate_ids: list[str] | None,
        stop_event: threading.Event,
    ) -> None:
        with self._condition:
            self._state["status"] = "running"
            self._state["message"] = "打招呼任务已启动"
            self._append_log_locked("打招呼任务已启动")
            self._publish_locked()
        try:
            assert self._greet_runner is not None
            result = self._greet_runner(
                job_name,
                confirm_phrase=confirm_phrase,
                limit=limit,
                boss_remaining=boss_remaining,
                candidate_ids=candidate_ids,
                progress_callback=self._on_progress,
                stop_event=stop_event,
            )
        except Exception as exc:
            with self._condition:
                self._finish_locked(
                    "stopped" if stop_event.is_set() else "failed",
                    "任务已停止" if stop_event.is_set() else "打招呼任务执行失败",
                    error="" if stop_event.is_set() else str(exc),
                )
            return
        with self._condition:
            if stop_event.is_set():
                self._finish_locked("stopped", "任务已停止")
                return
            ok = bool(isinstance(result, dict) and result.get("ok"))
            sent = int((result or {}).get("sent") or 0) if isinstance(result, dict) else 0
            if ok:
                self._state["progress"] = 100
                self._state["data_changed"] = sent > 0
                self._finish_locked("completed", f"打招呼任务已完成：成功 {sent} 人")
            else:
                error = ""
                if isinstance(result, dict):
                    error = str(result.get("error") or result.get("stopped_reason") or "打招呼未完成")
                self._state["data_changed"] = sent > 0
                self._finish_locked("failed", "打招呼任务未完成", error=error)

    def _on_progress(self, progress: int, message: str) -> None:
        with self._condition:
            self._state["progress"] = max(0, min(100, int(progress)))
            self._state["message"] = str(message or "")[:MAX_LOG_LENGTH]
            self._append_log_locked(self._state["message"])
            self._publish_locked()

    def _finish_locked(self, status: str, message: str, *, error: str = "") -> None:
        self._state["owner_pid"] = 0
        self._state["status"] = status
        self._state["message"] = message
        self._state["finished_at"] = _now()
        self._state["error"] = str(error or "")[:MAX_LOG_LENGTH]
        self._append_log_locked(error or message)
        self._publish_locked()

    def _append_log_locked(self, message: str) -> None:
        clean = " ".join(str(message or "").split())[:MAX_LOG_LENGTH]
        if not clean:
            return
        self._state["logs"].append({"at": _now(), "message": clean})
        self._state["logs"] = self._state["logs"][-MAX_LOGS:]

    def _load_disk_state(self) -> dict[str, Any] | None:
        return load_json_snapshot(
            self.state_path,
            validate_task_snapshot,
            backup_path=self.backup_path,
            default=None,
        )

    def _persist_locked(self, *, file_locked: bool = False) -> None:
        def save() -> None:
            save_json_snapshot(
                self._state,
                self.state_path,
                validate_task_snapshot,
                backup_path=self.backup_path,
            )

        if file_locked:
            save()
        else:
            with _TASK_FILE_LOCK, _exclusive_file_lock(self.state_path):
                save()

    def _publish_locked(self, *, file_locked: bool = False) -> None:
        self._persist_locked(file_locked=file_locked)
        self._revision += 1
        self._condition.notify_all()
