import threading

import workbench_scan


def test_build_scan_args_forces_all_messaging_features_off():
    args = workbench_scan.build_scan_args("小学英语老师", ai_eval=True)

    assert args.job == "小学英语老师"
    assert args.greet is False
    assert args.re_greet is False
    assert args.no_offer_greet is True
    assert args.greet_names is None
    assert args.test_chat_message is False
    assert args.chat_name is None
    assert args.send is False
    assert args.ai_eval is True
    assert args.no_ai_eval is False
    assert args.clear is False


def test_run_workbench_scan_passes_safe_callbacks_and_progress():
    observed = {}
    progress = []

    def runner(args, **kwargs):
        observed["args"] = args
        observed["kwargs"] = kwargs
        kwargs["progress_callback"](37, "正在筛选")
        assert kwargs["offer_greet_callback"]("是否打招呼", [1, 2]) is False
        assert kwargs["greet_confirm_callback"]("确认发送") is False
        return [{"name": "候选人"}]

    result = workbench_scan.run_workbench_scan(
        "小学英语老师",
        False,
        progress_callback=lambda pct, message: progress.append((pct, message)),
        stop_event=threading.Event(),
        runner=runner,
    )

    assert result == 0
    assert progress == [(37, "正在筛选")]
    assert observed["args"].greet is False
    assert observed["args"].no_offer_greet is True
    assert observed["kwargs"]["confirm_callback"]("切换岗位") is True
    assert observed["kwargs"]["job_config_callback"]("配置", False) is True
    assert observed["kwargs"]["job_config_callback"]("配置", True) is False
    assert observed["kwargs"]["job_match_callback"]("配置岗位", "页面岗位") is False


def test_run_workbench_scan_treats_interrupted_list_result_as_failure():
    progress = []

    def runner(_args, **kwargs):
        kwargs["progress_callback"](
            100,
            "[扫描中断] 筛选结果 规则筛选：0 / 0 人通过 扫描范围 页面已离开推荐牛人页面",
        )
        return []

    result = workbench_scan.run_workbench_scan(
        "小学英语老师",
        False,
        progress_callback=lambda pct, message: progress.append((pct, message)),
        stop_event=threading.Event(),
        runner=runner,
    )

    assert result == 1
    assert progress[-1][1].startswith("[扫描中断]")


def test_run_workbench_scan_treats_none_as_failure():
    result = workbench_scan.run_workbench_scan(
        "小学英语老师",
        False,
        progress_callback=lambda _pct, _message: None,
        stop_event=threading.Event(),
        runner=lambda *args, **kwargs: None,
    )
    assert result == 1


def test_run_workbench_scan_preserves_explicit_exit_code():
    result = workbench_scan.run_workbench_scan(
        "小学英语老师",
        False,
        progress_callback=lambda _pct, _message: None,
        stop_event=threading.Event(),
        runner=lambda *args, **kwargs: 2,
    )
    assert result == 2
