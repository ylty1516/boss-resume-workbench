import json
from pathlib import Path
import tempfile

from chat_message_log import ChatMessageLog, build_message_identity
from safe_json_store import JsonSnapshotError


def test_identity_is_stable_and_does_not_contain_plain_message():
    first = build_message_identity(" 徐诚君 ", "固定消息")
    second = build_message_identity("徐诚君", "固定消息")

    assert first == second
    assert len(first.message_sha256) == 64
    assert "固定消息" not in first.key
    assert first.target_name == "徐诚君"


def test_identity_rejects_empty_name_or_message():
    for name, message in (("", "固定消息"), ("徐诚君", ""), ("  ", "固定消息")):
        try:
            build_message_identity(name, message)
        except ValueError:
            pass
        else:
            raise AssertionError("空姓名或空消息应被拒绝")


def test_sending_sent_and_pending_all_block_resend():
    with tempfile.TemporaryDirectory() as temp_dir:
        for status in ("sending", "sent", "pending_verification"):
            log = ChatMessageLog(Path(temp_dir) / f"{status}.json")
            identity = build_message_identity("徐诚君", "固定消息")
            log.record(identity, status, now="20260811_200000")

            assert log.blocks_send(identity) is True


def test_failed_before_submit_can_retry():
    with tempfile.TemporaryDirectory() as temp_dir:
        log = ChatMessageLog(Path(temp_dir) / "chat_message_log.json")
        identity = build_message_identity("徐诚君", "固定消息")
        log.record(identity, "failed_before_submit", error="输入框不可用")

        assert log.blocks_send(identity) is False


def test_claim_sending_is_atomic_and_blocks_second_claim():
    with tempfile.TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / "chat_message_log.json"
        identity = build_message_identity("徐诚君", "固定消息")
        first = ChatMessageLog(path)
        second = ChatMessageLog(path)

        assert first.claim_sending(identity, now="20260811_200000") is True
        assert second.claim_sending(identity, now="20260811_200001") is False
        assert second.find(identity)["status"] == "sending"


def test_claim_sending_allows_retry_after_proven_pre_submit_failure():
    with tempfile.TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / "chat_message_log.json"
        identity = build_message_identity("徐诚君", "固定消息")
        log = ChatMessageLog(path)
        log.record(identity, "failed_before_submit", now="20260811_200000")

        assert log.claim_sending(identity, now="20260811_200001") is True
        assert log.find(identity)["status"] == "sending"


def test_record_preserves_created_time_and_updates_existing_identity():
    with tempfile.TemporaryDirectory() as temp_dir:
        log = ChatMessageLog(Path(temp_dir) / "chat_message_log.json")
        identity = build_message_identity("徐诚君", "固定消息")
        log.record(identity, "sending", now="20260811_200000")
        updated = log.record(
            identity,
            "sent",
            verification="页面新增己方消息",
            now="20260811_200100",
        )

        assert updated["created_at"] == "20260811_200000"
        assert updated["updated_at"] == "20260811_200100"
        assert updated["status"] == "sent"
        assert log.find(identity) == updated


def test_unknown_status_is_rejected_without_creating_snapshot():
    with tempfile.TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / "chat_message_log.json"
        log = ChatMessageLog(path)
        identity = build_message_identity("徐诚君", "固定消息")

        try:
            log.record(identity, "unknown")
        except ValueError:
            pass
        else:
            raise AssertionError("未知状态应被拒绝")

        assert not path.exists()


def test_snapshot_never_stores_plain_message():
    with tempfile.TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / "chat_message_log.json"
        log = ChatMessageLog(path)
        message = "这段消息不能写进日志"
        identity = build_message_identity("徐诚君", message)
        log.record(identity, "sending", error="页面检查通过")

        raw = path.read_text(encoding="utf-8")
        payload = json.loads(raw)
        assert message not in raw
        assert payload["version"] == 1
        assert len(payload["records"]) == 1


def test_corrupt_primary_and_backup_raise_snapshot_error():
    with tempfile.TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / "chat_message_log.json"
        path.write_text("not-json", encoding="utf-8")
        Path(str(path) + ".bak").write_text("also-not-json", encoding="utf-8")
        log = ChatMessageLog(path)
        identity = build_message_identity("徐诚君", "固定消息")

        try:
            log.find(identity)
        except JsonSnapshotError:
            pass
        else:
            raise AssertionError("主文件与备份均损坏时应停止")
