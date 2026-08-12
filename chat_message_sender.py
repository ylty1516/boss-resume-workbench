"""Fail-closed DOM adapter for one existing BOSS chat conversation."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Callable
from urllib.parse import urlparse

from DrissionPage.common import Keys


CHAT_URL_HOST = "www.zhipin.com"
CHAT_URL_PATH = "/web/chat/index"
_REQUIRED_SELECTORS = (
    "current_name_css",
    "editor_css",
    "message_list_css",
    "own_message_css",
)


class ChatPageError(RuntimeError):
    """Raised when the current page cannot be proven safe for the target chat."""


@dataclass(frozen=True)
class ChatInspection:
    url: str
    current_name: str
    conversation_identity: str
    identity_confidence: str
    editor_ready: bool
    editor_text: str
    duplicate_count: int


@dataclass(frozen=True)
class ChatSendResult:
    status: str
    verification: str
    error: str = ""


_INSPECTION_SCRIPT = r"""
const nameSelector = arguments[0];
const editorSelector = arguments[1];
const messageListSelector = arguments[2];
const ownMessageSelector = arguments[3];
const expectedMessage = arguments[4];
const riskSelectors = JSON.parse(arguments[5]);
const riskKeywords = JSON.parse(arguments[6]);
const visible = (element) => Boolean(
    element && (element.offsetWidth || element.offsetHeight || element.getClientRects().length)
);
const names = Array.from(document.querySelectorAll(nameSelector))
    .filter(visible)
    .map((element) => (element.textContent || '').trim())
    .filter(Boolean);
const editor = document.querySelector(editorSelector);
const messageList = document.querySelector(messageListSelector);
const duplicateCount = Array.from(document.querySelectorAll(ownMessageSelector))
    .filter(visible)
    .filter((element) => (element.textContent || '').trim() === expectedMessage.trim())
    .length;
const visibleRiskSelector = riskSelectors.find((selector) => {
    try {
        return Array.from(document.querySelectorAll(selector)).some(visible);
    } catch (_) {
        return false;
    }
}) || '';
const bodyText = (document.body && document.body.innerText) || '';
const visibleRiskKeyword = riskKeywords.find((keyword) => bodyText.includes(keyword)) || '';
const riskDetail = visibleRiskSelector || visibleRiskKeyword;
return JSON.stringify({
    url: window.location.href,
    names,
    editorReady: Boolean(
        visible(editor) &&
        editor.getAttribute('contenteditable') === 'true' &&
        !editor.hasAttribute('disabled') &&
        editor.getAttribute('aria-disabled') !== 'true'
    ),
    editorText: editor ? (editor.textContent || '').trim() : '',
    messageListReady: visible(messageList),
    duplicateCount,
    conversationIdentity: '',
    identityConfidence: 'name_only',
    riskDetected: Boolean(riskDetail),
    riskDetail
});
"""


def _clean_selectors(selectors: dict[str, Any]) -> tuple[str, str, str, str]:
    if not isinstance(selectors, dict):
        raise ChatPageError("聊天页面选择器配置无效")
    values = tuple(str(selectors.get(key) or "").strip() for key in _REQUIRED_SELECTORS)
    if any(not value for value in values):
        raise ChatPageError("聊天页面选择器配置不完整")
    return values


def _parse_inspection_payload(raw: Any) -> dict[str, Any]:
    try:
        payload = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, json.JSONDecodeError) as exc:
        raise ChatPageError("页面检查结果无法解析") from exc
    if not isinstance(payload, dict):
        raise ChatPageError("页面检查结果格式无效")

    valid = (
        isinstance(payload.get("url"), str)
        and isinstance(payload.get("names"), list)
        and all(isinstance(name, str) for name in payload["names"])
        and isinstance(payload.get("editorReady"), bool)
        and isinstance(payload.get("editorText"), str)
        and isinstance(payload.get("messageListReady"), bool)
        and isinstance(payload.get("duplicateCount"), int)
        and not isinstance(payload.get("duplicateCount"), bool)
        and payload["duplicateCount"] >= 0
        and isinstance(payload.get("conversationIdentity"), str)
        and isinstance(payload.get("identityConfidence"), str)
        and isinstance(payload.get("riskDetected"), bool)
        and isinstance(payload.get("riskDetail"), str)
    )
    if not valid:
        raise ChatPageError("页面检查结果字段无效")
    return payload


def inspect_current_chat(
    page: Any,
    expected_name: str,
    message: str,
    selectors: dict[str, Any],
) -> ChatInspection:
    """Read and validate current chat state without modifying the page."""
    clean_name = str(expected_name or "").strip()
    clean_message = str(message or "")
    if not clean_name or not clean_message.strip():
        raise ChatPageError("目标姓名和消息不能为空")
    name_css, editor_css, message_list_css, own_message_css = _clean_selectors(selectors)
    risk_selectors = selectors.get("risk_css_selectors", [])
    risk_keywords = selectors.get("risk_keywords", [])
    if (
        not isinstance(risk_selectors, list)
        or not all(isinstance(value, str) and value for value in risk_selectors)
        or not isinstance(risk_keywords, list)
        or not all(isinstance(value, str) and value for value in risk_keywords)
    ):
        raise ChatPageError("聊天页面风险检测配置无效")

    try:
        raw = page.run_js(
            _INSPECTION_SCRIPT,
            name_css,
            editor_css,
            message_list_css,
            own_message_css,
            clean_message,
            json.dumps(risk_selectors, ensure_ascii=False),
            json.dumps(risk_keywords, ensure_ascii=False),
        )
    except Exception as exc:
        raise ChatPageError(f"页面检查失败：{exc}") from exc
    payload = _parse_inspection_payload(raw)

    parsed_url = urlparse(payload["url"])
    if (
        parsed_url.scheme != "https"
        or parsed_url.hostname != CHAT_URL_HOST
        or parsed_url.path != CHAT_URL_PATH
    ):
        raise ChatPageError("当前页面不是 BOSS 已有聊天页面")
    if payload["riskDetected"]:
        detail = payload["riskDetail"] or "页面存在风险状态"
        raise ChatPageError(f"检测到安全验证或风险状态：{detail}")
    names = {name.strip() for name in payload["names"] if name.strip()}
    if len(names) != 1:
        raise ChatPageError("无法唯一确认当前聊天对象姓名")
    current_name = next(iter(names))
    if current_name != clean_name:
        raise ChatPageError(f"当前聊天对象姓名不匹配：{current_name}")
    if not payload["editorReady"]:
        raise ChatPageError("当前聊天输入框不可用")
    if not payload["messageListReady"]:
        raise ChatPageError("当前聊天消息列表不可用")

    conversation_identity = payload["conversationIdentity"].strip()
    identity_confidence = payload["identityConfidence"].strip() or "name_only"
    return ChatInspection(
        url=payload["url"],
        current_name=current_name,
        conversation_identity=conversation_identity,
        identity_confidence=identity_confidence,
        editor_ready=True,
        editor_text=payload["editorText"],
        duplicate_count=payload["duplicateCount"],
    )


def _clear_editor(editor: Any) -> None:
    try:
        editor.clear()
    except Exception:
        pass


def send_current_chat_message(
    page: Any,
    expected_name: str,
    message: str,
    selectors: dict[str, Any],
    *,
    poll_attempts: int = 10,
    poll_interval: float = 0.5,
    sleep: Callable[[float], None] = time.sleep,
) -> ChatSendResult:
    """Fill once, submit once, then perform read-only verification."""
    before = inspect_current_chat(page, expected_name, message, selectors)
    if before.duplicate_count:
        raise ChatPageError("当前聊天中已经存在完全相同的己方消息")
    if before.editor_text:
        raise ChatPageError("当前聊天输入框不为空，请先人工处理已有草稿")

    editor_css = _clean_selectors(selectors)[1]
    try:
        editor = page.ele(f"css:{editor_css}", timeout=2)
    except Exception as exc:
        return ChatSendResult(
            status="failed_before_submit",
            verification="未触发 Enter 提交",
            error=f"无法定位聊天输入框：{exc}",
        )
    if not editor:
        return ChatSendResult(
            status="failed_before_submit",
            verification="未触发 Enter 提交",
            error="无法定位聊天输入框",
        )

    try:
        editor.input(message)
    except Exception as exc:
        _clear_editor(editor)
        return ChatSendResult(
            status="failed_before_submit",
            verification="消息填写失败，未触发 Enter 提交",
            error=str(exc),
        )

    try:
        after_fill = inspect_current_chat(page, expected_name, message, selectors)
    except ChatPageError as exc:
        _clear_editor(editor)
        return ChatSendResult(
            status="failed_before_submit",
            verification="填写后页面复核失败，未触发 Enter 提交",
            error=str(exc),
        )
    if after_fill.editor_text != message:
        _clear_editor(editor)
        return ChatSendResult(
            status="failed_before_submit",
            verification="填写内容复核失败，未触发 Enter 提交",
            error="聊天输入框内容与固定消息不一致",
        )

    # Set the uncertainty boundary before invoking Enter: an exception cannot
    # prove that the browser did not receive the key event.
    try:
        editor.input(Keys.ENTER)
    except Exception as exc:
        return ChatSendResult(
            status="pending_verification",
            verification="Enter 提交结果不确定",
            error=str(exc),
        )

    attempts = max(1, int(poll_attempts))
    for attempt in range(attempts):
        try:
            current = inspect_current_chat(page, expected_name, message, selectors)
        except ChatPageError as exc:
            return ChatSendResult(
                status="pending_verification",
                verification="Enter 已触发，页面核验失败",
                error=str(exc),
            )
        if current.duplicate_count > before.duplicate_count:
            return ChatSendResult(
                status="sent",
                verification="页面新增一条完全相同的己方消息",
            )
        if attempt + 1 < attempts:
            sleep(max(0.0, float(poll_interval)))

    return ChatSendResult(
        status="pending_verification",
        verification="Enter 已触发，但未在限定时间内核验到新增己方消息",
        error="请人工查看当前聊天，不要自动重试",
    )
