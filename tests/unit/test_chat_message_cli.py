from pathlib import Path
from types import SimpleNamespace
import tempfile
from unittest.mock import patch

import bossmaster
from chat_message_log import ChatMessageLog, build_message_identity
from chat_message_sender import ChatInspection, ChatSendResult


TARGET = "徐诚君"
MESSAGE = bossmaster.RESUME_REQUEST_MESSAGE if hasattr(bossmaster, "RESUME_REQUEST_MESSAGE") else ""


def _args(*, name=TARGET, send=False):
    return SimpleNamespace(test_chat_message=True, chat_name=name, send=send)


def _inspection(*, duplicate_count=0):
    return ChatInspection(
        url="https://www.zhipin.com/web/chat/index",
        current_name=TARGET,
        conversation_identity="",
        identity_confidence="name_only",
        editor_ready=True,
        editor_text="",
        duplicate_count=duplicate_count,
    )


def test_dry_run_never_calls_sender():
    output = []
    with tempfile.TemporaryDirectory() as temp_dir, patch.object(
        bossmaster, "inspect_current_chat", return_value=_inspection()
    ), patch.object(bossmaster, "send_current_chat_message") as sender:
        code = bossmaster.run_single_chat_message_test(
            _args(),
            page=object(),
            input_fn=lambda _: "",
            output_fn=output.append,
            log_path=Path(temp_dir) / "log.json",
        )

    assert code == 0
    sender.assert_not_called()
    assert any("DRY-RUN" in line for line in output)
    assert any(TARGET in line for line in output)
    assert any(bossmaster.RESUME_REQUEST_MESSAGE in line for line in output)


def test_send_requires_full_exact_name_confirmation():
    output = []
    with tempfile.TemporaryDirectory() as temp_dir, patch.object(
        bossmaster, "inspect_current_chat", return_value=_inspection()
    ), patch.object(bossmaster, "send_current_chat_message") as sender:
        code = bossmaster.run_single_chat_message_test(
            _args(send=True),
            page=object(),
            input_fn=lambda _: "y",
            output_fn=output.append,
            log_path=Path(temp_dir) / "log.json",
        )

    assert code == 2
    sender.assert_not_called()
    assert any("取消" in line for line in output)


def test_target_is_restricted_before_page_inspection():
    with tempfile.TemporaryDirectory() as temp_dir, patch.object(
        bossmaster, "inspect_current_chat"
    ) as inspect:
        code = bossmaster.run_single_chat_message_test(
            _args(name="其他人"),
            page=object(),
            output_fn=lambda _: None,
            log_path=Path(temp_dir) / "log.json",
        )

    assert code == 2
    inspect.assert_not_called()


def test_duplicate_log_blocks_before_confirmation():
    input_called = []
    with tempfile.TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / "log.json"
        identity = build_message_identity(TARGET, bossmaster.RESUME_REQUEST_MESSAGE)
        ChatMessageLog(path).record(identity, "sent")
        with patch.object(
            bossmaster, "inspect_current_chat", return_value=_inspection()
        ), patch.object(bossmaster, "send_current_chat_message") as sender:
            code = bossmaster.run_single_chat_message_test(
                _args(send=True),
                page=object(),
                input_fn=lambda _: input_called.append(True) or TARGET,
                output_fn=lambda _: None,
                log_path=path,
            )

    assert code == 2
    assert input_called == []
    sender.assert_not_called()


def test_page_duplicate_is_recorded_as_sent_without_confirmation():
    input_called = []
    with tempfile.TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / "log.json"
        with patch.object(
            bossmaster, "inspect_current_chat", return_value=_inspection(duplicate_count=1)
        ), patch.object(bossmaster, "send_current_chat_message") as sender:
            code = bossmaster.run_single_chat_message_test(
                _args(send=True),
                page=object(),
                input_fn=lambda _: input_called.append(True) or TARGET,
                output_fn=lambda _: None,
                log_path=path,
            )
        identity = build_message_identity(TARGET, bossmaster.RESUME_REQUEST_MESSAGE)
        record = ChatMessageLog(path).find(identity)

    assert code == 2
    assert record["status"] == "sent"
    assert input_called == []
    sender.assert_not_called()


def test_failed_atomic_claim_blocks_sender():
    with tempfile.TemporaryDirectory() as temp_dir, patch.object(
        bossmaster, "inspect_current_chat", return_value=_inspection()
    ), patch.object(
        bossmaster.ChatMessageLog, "claim_sending", return_value=False
    ), patch.object(bossmaster, "send_current_chat_message") as sender:
        code = bossmaster.run_single_chat_message_test(
            _args(send=True),
            page=object(),
            input_fn=lambda _: TARGET,
            output_fn=lambda _: None,
            log_path=Path(temp_dir) / "log.json",
        )

    assert code == 2
    sender.assert_not_called()


def test_sent_result_transitions_from_sending_and_returns_zero():
    observed_status = []
    with tempfile.TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / "log.json"

        def fake_send(*args, **kwargs):
            identity = build_message_identity(TARGET, bossmaster.RESUME_REQUEST_MESSAGE)
            observed_status.append(ChatMessageLog(path).find(identity)["status"])
            return ChatSendResult("sent", "页面新增己方消息")

        with patch.object(
            bossmaster, "inspect_current_chat", return_value=_inspection()
        ), patch.object(bossmaster, "send_current_chat_message", side_effect=fake_send):
            code = bossmaster.run_single_chat_message_test(
                _args(send=True),
                page=object(),
                input_fn=lambda _: TARGET,
                output_fn=lambda _: None,
                log_path=path,
            )
        identity = build_message_identity(TARGET, bossmaster.RESUME_REQUEST_MESSAGE)
        record = ChatMessageLog(path).find(identity)

    assert code == 0
    assert observed_status == ["sending"]
    assert record["status"] == "sent"


def test_pending_result_is_persisted_and_returns_three():
    output = []
    with tempfile.TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / "log.json"
        result = ChatSendResult(
            "pending_verification",
            "Enter 已触发",
            "页面连接中断",
        )
        with patch.object(
            bossmaster, "inspect_current_chat", return_value=_inspection()
        ), patch.object(bossmaster, "send_current_chat_message", return_value=result):
            code = bossmaster.run_single_chat_message_test(
                _args(send=True),
                page=object(),
                input_fn=lambda _: TARGET,
                output_fn=output.append,
                log_path=path,
            )
        identity = build_message_identity(TARGET, bossmaster.RESUME_REQUEST_MESSAGE)
        record = ChatMessageLog(path).find(identity)

    assert code == 3
    assert record["status"] == "pending_verification"
    assert any("不要重跑" in line for line in output)


def test_failed_before_submit_is_persisted_and_returns_one():
    with tempfile.TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / "log.json"
        result = ChatSendResult("failed_before_submit", "未提交", "输入失败")
        with patch.object(
            bossmaster, "inspect_current_chat", return_value=_inspection()
        ), patch.object(bossmaster, "send_current_chat_message", return_value=result):
            code = bossmaster.run_single_chat_message_test(
                _args(send=True),
                page=object(),
                input_fn=lambda _: TARGET,
                output_fn=lambda _: None,
                log_path=path,
            )
        identity = build_message_identity(TARGET, bossmaster.RESUME_REQUEST_MESSAGE)
        record = ChatMessageLog(path).find(identity)

    assert code == 1
    assert record["status"] == "failed_before_submit"
