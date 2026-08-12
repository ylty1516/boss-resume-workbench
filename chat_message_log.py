"""Atomic duplicate-prevention log for ordinary chat messages."""
from __future__ import annotations

import hashlib
import os
import threading
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from safe_json_store import load_json_snapshot, save_json_snapshot


MESSAGE_LOG_VERSION = 1
ALLOWED_STATUSES = frozenset(
    {"sending", "sent", "pending_verification", "failed_before_submit"}
)
BLOCKING_STATUSES = frozenset({"sending", "sent", "pending_verification"})
_LOG_FILE_LOCK = threading.RLock()
_FILE_LOCK_TIMEOUT_SECONDS = 3.0
_FILE_LOCK_STALE_SECONDS = 30.0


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
                raise TimeoutError("普通消息日志正被其他进程占用")
            time.sleep(0.05)
    try:
        yield
    finally:
        os.close(fd)
        try:
            lock_path.unlink()
        except FileNotFoundError:
            pass


@dataclass(frozen=True)
class MessageIdentity:
    key: str
    target_name: str
    conversation_identity: str
    identity_confidence: str
    message_sha256: str


def build_message_identity(
    target_name: str,
    message: str,
    *,
    conversation_identity: str = "",
    identity_confidence: str = "name_only",
) -> MessageIdentity:
    """Build a stable key without retaining the message body."""
    clean_name = str(target_name or "").strip()
    clean_message = str(message or "")
    if not clean_name or not clean_message.strip():
        raise ValueError("目标姓名和消息不能为空")

    clean_conversation = str(conversation_identity or "").strip()
    clean_confidence = str(identity_confidence or "name_only").strip() or "name_only"
    message_sha256 = hashlib.sha256(clean_message.encode("utf-8")).hexdigest()
    identity_value = clean_conversation or clean_name
    key_material = f"{clean_confidence}\0{identity_value}\0{message_sha256}"
    key = hashlib.sha256(key_material.encode("utf-8")).hexdigest()
    return MessageIdentity(
        key=key,
        target_name=clean_name,
        conversation_identity=clean_conversation,
        identity_confidence=clean_confidence,
        message_sha256=message_sha256,
    )


def _validate_payload(payload: Any) -> None:
    if not isinstance(payload, dict) or payload.get("version") != MESSAGE_LOG_VERSION:
        raise ValueError("普通消息日志版本无效")
    records = payload.get("records")
    if not isinstance(records, list):
        raise ValueError("普通消息日志 records 必须是列表")

    seen: set[str] = set()
    required_strings = {
        "key",
        "target_name",
        "conversation_identity",
        "identity_confidence",
        "message_sha256",
        "status",
        "verification",
        "error",
        "created_at",
        "updated_at",
    }
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("普通消息日志记录必须是对象")
        if any(not isinstance(record.get(field), str) for field in required_strings):
            raise ValueError("普通消息日志记录字段无效")
        key = record["key"]
        if not key or key in seen:
            raise ValueError("普通消息日志 key 重复或为空")
        seen.add(key)
        if record["status"] not in ALLOWED_STATUSES:
            raise ValueError("普通消息日志状态无效")
        if not record["target_name"] or len(record["message_sha256"]) != 64:
            raise ValueError("普通消息日志身份字段无效")


class ChatMessageLog:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.backup_path = Path(str(self.path) + ".bak")

    def _load(self) -> dict[str, Any]:
        payload = load_json_snapshot(
            self.path,
            _validate_payload,
            backup_path=self.backup_path,
            default=None,
        )
        if payload is None:
            return {"version": MESSAGE_LOG_VERSION, "records": []}
        return payload

    def find(self, identity: MessageIdentity) -> dict[str, Any] | None:
        with _LOG_FILE_LOCK:
            payload = self._load()
            for record in payload["records"]:
                if record["key"] == identity.key:
                    return dict(record)
        return None

    def blocks_send(self, identity: MessageIdentity) -> bool:
        record = self.find(identity)
        return bool(record and record["status"] in BLOCKING_STATUSES)

    def _save_record(
        self,
        payload: dict[str, Any],
        identity: MessageIdentity,
        status: str,
        *,
        verification: str,
        error: str,
        timestamp: str,
    ) -> dict[str, Any]:
        existing = next(
            (item for item in payload["records"] if item["key"] == identity.key),
            None,
        )
        created_at = existing["created_at"] if existing else timestamp
        record = {
            **asdict(identity),
            "status": status,
            "verification": str(verification or ""),
            "error": str(error or ""),
            "created_at": created_at,
            "updated_at": timestamp,
        }
        if existing is None:
            payload["records"].append(record)
        else:
            existing.clear()
            existing.update(record)
        save_json_snapshot(
            payload,
            self.path,
            _validate_payload,
            backup_path=self.backup_path,
        )
        return dict(record)

    def claim_sending(
        self,
        identity: MessageIdentity,
        *,
        verification: str = "发送前页面和姓名检查通过",
        now: str | None = None,
    ) -> bool:
        timestamp = now or datetime.now().strftime("%Y%m%d_%H%M%S")
        with _LOG_FILE_LOCK, _exclusive_file_lock(self.path):
            payload = self._load()
            existing = next(
                (item for item in payload["records"] if item["key"] == identity.key),
                None,
            )
            if existing and existing["status"] in BLOCKING_STATUSES:
                return False
            self._save_record(
                payload,
                identity,
                "sending",
                verification=verification,
                error="",
                timestamp=timestamp,
            )
            return True

    def record(
        self,
        identity: MessageIdentity,
        status: str,
        *,
        verification: str = "",
        error: str = "",
        now: str | None = None,
    ) -> dict[str, Any]:
        if status not in ALLOWED_STATUSES:
            raise ValueError(f"未知普通消息状态：{status}")
        timestamp = now or datetime.now().strftime("%Y%m%d_%H%M%S")

        with _LOG_FILE_LOCK, _exclusive_file_lock(self.path):
            payload = self._load()
            return self._save_record(
                payload,
                identity,
                status,
                verification=verification,
                error=error,
                timestamp=timestamp,
            )
