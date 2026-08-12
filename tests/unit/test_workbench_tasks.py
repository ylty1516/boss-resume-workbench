import tempfile
import threading
import time
from pathlib import Path

from safe_json_store import load_json_snapshot

import workbench_tasks


def _wait_for_status(manager, status, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        snapshot = manager.snapshot()
        if snapshot["status"] == status:
            return snapshot
        time.sleep(0.01)
    raise AssertionError(f"任务未进入 {status}: {manager.snapshot()}")


def test_manager_starts_idle_and_completes_one_scan():
    progress_ready = threading.Event()
    release = threading.Event()

    def runner(job_name, ai_eval, *, progress_callback, stop_event):
        assert job_name == "小学英语老师"
        assert ai_eval is True
        progress_callback(42, "正在筛选候选人")
        progress_ready.set()
        release.wait(1)
        return 0

    with tempfile.TemporaryDirectory() as tmpdir:
        manager = workbench_tasks.WorkbenchTaskManager(
            Path(tmpdir) / "task.json",
            scan_runner=runner,
        )
        assert manager.snapshot()["status"] == "idle"

        started = manager.start_scan("小学英语老师", True)
        assert started["status"] in {"queued", "running"}
        assert progress_ready.wait(1)
        running = manager.snapshot()
        assert running["progress"] == 42
        assert running["message"] == "正在筛选候选人"
        assert running["logs"][-1]["message"] == "正在筛选候选人"

        release.set()
        completed = _wait_for_status(manager, "completed")

    assert completed["progress"] == 100
    assert completed["data_changed"] is True
    assert completed["finished_at"]


def test_manager_rejects_second_active_task_across_instances():
    release = threading.Event()

    def runner(_job_name, _ai_eval, *, progress_callback, stop_event):
        release.wait(1)
        return 0

    with tempfile.TemporaryDirectory() as tmpdir:
        path = Path(tmpdir) / "task.json"
        manager = workbench_tasks.WorkbenchTaskManager(path, scan_runner=runner)
        manager.start_scan("岗位一", False)
        _wait_for_status(manager, "running")
        second = workbench_tasks.WorkbenchTaskManager(path, scan_runner=runner)
        assert second.snapshot()["status"] == "running"
        try:
            second.start_scan("岗位二", False)
        except workbench_tasks.TaskConflictError:
            pass
        else:
            raise AssertionError("不同 manager 实例必须共享活动任务约束")
        try:
            second.stop_current()
        except workbench_tasks.TaskConflictError:
            pass
        else:
            raise AssertionError("非任务 owner 不得伪装停止成功")
        release.set()
        _wait_for_status(manager, "completed")


def test_stop_sets_event_and_finishes_stopped():
    runner_started = threading.Event()

    def runner(_job_name, _ai_eval, *, progress_callback, stop_event):
        runner_started.set()
        assert stop_event.wait(1)
        return 0

    with tempfile.TemporaryDirectory() as tmpdir:
        manager = workbench_tasks.WorkbenchTaskManager(
            Path(tmpdir) / "task.json", scan_runner=runner
        )
        manager.start_scan("岗位一", False)
        assert runner_started.wait(1)
        stopping = manager.stop_current()
        assert stopping["status"] == "stopping"
        stopped = _wait_for_status(manager, "stopped")

    assert stopped["message"] == "任务已停止"


def test_manager_starts_greet_task_and_completes():
    release = threading.Event()

    def greet_runner(job_name, *, confirm_phrase, limit=None, boss_remaining=None, candidate_ids=None, progress_callback=None, stop_event=None):
        assert job_name == "小学英语老师"
        assert confirm_phrase == "确认发送1人"
        assert candidate_ids in (None, [])
        if progress_callback:
            progress_callback(50, "准备发送")
        release.wait(1)
        return {"ok": True, "sent": 1, "failed": 0, "pending": 0}

    with tempfile.TemporaryDirectory() as tmpdir:
        manager = workbench_tasks.WorkbenchTaskManager(
            Path(tmpdir) / "task.json",
            greet_runner=greet_runner,
        )
        started = manager.start_greet(
            "小学英语老师",
            confirm_phrase="确认发送1人",
            limit=1,
            boss_remaining=5,
        )
        assert started["kind"] == "greet"
        assert started["status"] in {"queued", "running"}
        release.set()
        completed = _wait_for_status(manager, "completed")
    assert completed["data_changed"] is True
    assert "成功 1" in completed["message"]


def test_manager_rejects_greet_while_scan_running():
    release = threading.Event()

    def scan_runner(_job_name, _ai_eval, *, progress_callback, stop_event):
        release.wait(1)
        return 0

    def greet_runner(*_args, **_kwargs):
        raise AssertionError("greet must not start while scan is active")

    with tempfile.TemporaryDirectory() as tmpdir:
        manager = workbench_tasks.WorkbenchTaskManager(
            Path(tmpdir) / "task.json",
            scan_runner=scan_runner,
            greet_runner=greet_runner,
        )
        manager.start_scan("岗位一", False)
        _wait_for_status(manager, "running")
        try:
            manager.start_greet("岗位一", confirm_phrase="确认发送1人", limit=1)
        except workbench_tasks.TaskConflictError:
            pass
        else:
            raise AssertionError("greet must conflict with active scan")
        release.set()
        _wait_for_status(manager, "completed")


def test_nonzero_return_and_exception_become_failed():
    with tempfile.TemporaryDirectory() as tmpdir:
        first = workbench_tasks.WorkbenchTaskManager(
            Path(tmpdir) / "first.json",
            scan_runner=lambda *args, **kwargs: 2,
        )
        first.start_scan("岗位一", False)
        assert _wait_for_status(first, "failed")["error"] == "筛选退出码：2"

        def broken(*args, **kwargs):
            raise RuntimeError("browser disconnected")

        second = workbench_tasks.WorkbenchTaskManager(
            Path(tmpdir) / "second.json", scan_runner=broken
        )
        second.start_scan("岗位二", False)
        assert "browser disconnected" in _wait_for_status(second, "failed")["error"]


def test_logs_are_bounded_and_lines_are_truncated():
    def runner(_job_name, _ai_eval, *, progress_callback, stop_event):
        for index in range(230):
            progress_callback(index % 100, f"{index}:" + "x" * 700)
        return 0

    with tempfile.TemporaryDirectory() as tmpdir:
        manager = workbench_tasks.WorkbenchTaskManager(
            Path(tmpdir) / "task.json", scan_runner=runner
        )
        manager._persist_locked = lambda **_kwargs: None
        manager.start_scan("岗位", False)
        completed = _wait_for_status(manager, "completed")

    assert len(completed["logs"]) == 200
    assert all(len(item["message"]) <= 500 for item in completed["logs"])


def test_state_is_persisted_and_dead_owner_recovers_as_failed():
    with tempfile.TemporaryDirectory() as tmpdir:
        path = Path(tmpdir) / "task.json"
        payload = workbench_tasks._idle_snapshot()
        payload.update({
            "task_id": "dead-task",
            "status": "running",
            "job_name": "岗位",
            "owner_pid": 99999999,
            "started_at": "2026-01-01T00:00:00+08:00",
        })
        workbench_tasks.save_json_snapshot(
            payload,
            path,
            workbench_tasks.validate_task_snapshot,
            backup_path=Path(str(path) + ".bak"),
        )

        restored = workbench_tasks.WorkbenchTaskManager(
            path, scan_runner=lambda *args, **kwargs: 0
        )
        snapshot = restored.snapshot()
        assert snapshot["status"] == "failed"
        assert snapshot["owner_pid"] == 0
        assert "上次在任务执行中退出" in snapshot["error"]


def test_wait_for_revision_returns_after_progress_change():
    release = threading.Event()

    def runner(_job_name, _ai_eval, *, progress_callback, stop_event):
        progress_callback(10, "started")
        release.wait(1)
        return 0

    with tempfile.TemporaryDirectory() as tmpdir:
        manager = workbench_tasks.WorkbenchTaskManager(
            Path(tmpdir) / "task.json", scan_runner=runner
        )
        revision = manager.revision
        manager.start_scan("岗位", False)
        new_revision, snapshot = manager.wait_for_revision(revision, 1)
        release.set()
        _wait_for_status(manager, "completed")

    assert new_revision > revision
    assert snapshot["status"] in {"queued", "running"}
