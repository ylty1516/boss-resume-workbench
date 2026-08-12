"""Safe adapter from WebUI scan requests to the existing CLI scanner."""
from __future__ import annotations

import argparse
import threading
from typing import Any, Callable


def build_scan_args(job_name: str, ai_eval: bool) -> argparse.Namespace:
    """Build a scan-only namespace; WebUI requests cannot enable messaging."""
    clean_job = str(job_name or "").strip()
    if not clean_job:
        raise ValueError("筛选岗位不能为空")
    return argparse.Namespace(
        browser_only=False,
        configure_job=False,
        configure_ai=False,
        open_data_dir=False,
        webui=False,
        webui_preview=False,
        webui_port=8096,
        test_chat_message=False,
        chat_name=None,
        send=False,
        clear=False,
        keep_greeted=False,
        job=clean_job,
        greet=False,
        re_greet=False,
        no_offer_greet=True,
        greet_level="normal",
        greet_names=None,
        list_candidates=False,
        rounds=30,
        max_candidates=160,
        dom_only=False,
        listener_first=False,
        verbose=False,
        ai_eval=bool(ai_eval),
        no_ai_eval=not bool(ai_eval),
    )


def run_workbench_scan(
    job_name: str,
    ai_eval: bool,
    *,
    progress_callback: Callable[[int, str], Any],
    stop_event: threading.Event,
    runner: Callable[..., Any] | None = None,
) -> int:
    """Run one scan while refusing every greeting or message confirmation."""
    if runner is None:
        from bossmaster import run_smart_scan
        runner = run_smart_scan
    args = build_scan_args(job_name, ai_eval)
    failed_summary = False

    def tracked_progress(percentage: int, message: str) -> Any:
        nonlocal failed_summary
        text = str(message or "").strip()
        if text.startswith(("[扫描中断]", "[出错]")):
            failed_summary = True
        return progress_callback(percentage, message)

    result = runner(
        args,
        progress_callback=tracked_progress,
        stop_event=stop_event,
        confirm_callback=lambda _message: True,
        job_config_callback=lambda _text, has_error: not bool(has_error),
        job_match_callback=lambda _expected, _actual: False,
        greet_confirm_callback=lambda _message: False,
        offer_greet_callback=lambda _text, _eligible: False,
    )
    if isinstance(result, list):
        return 1 if failed_summary else 0
    if isinstance(result, int):
        return result
    return 1
