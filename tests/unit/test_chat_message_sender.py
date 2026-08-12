import json

from DrissionPage.common import Keys

from chat_message_sender import (
    ChatPageError,
    inspect_current_chat,
    send_current_chat_message,
)


SELECTORS = {
    "current_name_css": ".base-info-single-detial .name-box",
    "editor_css": '.boss-chat-editor-input[contenteditable="true"]',
    "message_list_css": ".chat-message-list",
    "own_message_css": ".chat-message-list .item-myself",
    "risk_css_selectors": [".geetest_panel", ".captcha-box"],
    "risk_keywords": ["请完成安全验证", "滑块验证"],
}


class FakePage:
    def __init__(self, payloads):
        self.payloads = list(payloads)
        self.calls = []

    def run_js(self, script, *args):
        self.calls.append((script, args))
        payload = self.payloads.pop(0)
        if isinstance(payload, Exception):
            raise payload
        return payload


def _payload(**overrides):
    value = {
        "url": "https://www.zhipin.com/web/chat/index",
        "names": ["徐诚君"],
        "editorReady": True,
        "editorText": "",
        "messageListReady": True,
        "duplicateCount": 0,
        "conversationIdentity": "",
        "identityConfidence": "name_only",
        "riskDetected": False,
        "riskDetail": "",
    }
    value.update(overrides)
    return json.dumps(value, ensure_ascii=False)


def _assert_rejected(payload, expected_text):
    page = FakePage([payload])
    try:
        inspect_current_chat(page, "徐诚君", "固定消息", SELECTORS)
    except ChatPageError as exc:
        assert expected_text in str(exc)
    else:
        raise AssertionError("不安全的聊天页面应被拒绝")


def test_inspection_accepts_exact_current_chat_and_counts_own_duplicate():
    page = FakePage([_payload(duplicateCount=1)])

    result = inspect_current_chat(page, "徐诚君", "固定消息", SELECTORS)

    assert result.current_name == "徐诚君"
    assert result.editor_text == ""
    assert result.duplicate_count == 1
    assert result.identity_confidence == "name_only"


def test_inspection_passes_message_and_selectors_as_script_arguments():
    message = '包含"引号"和换行\n的消息'
    page = FakePage([_payload()])

    inspect_current_chat(page, "徐诚君", message, SELECTORS)

    script, args = page.calls[0]
    assert message not in script
    assert args == (
        SELECTORS["current_name_css"],
        SELECTORS["editor_css"],
        SELECTORS["message_list_css"],
        SELECTORS["own_message_css"],
        message,
        json.dumps(SELECTORS["risk_css_selectors"], ensure_ascii=False),
        json.dumps(SELECTORS["risk_keywords"], ensure_ascii=False),
    )


def test_inspection_rejects_wrong_url():
    _assert_rejected(_payload(url="https://www.zhipin.com/web/geek/recommend"), "聊天页面")
    _assert_rejected(_payload(url="https://www.zhipin.com/web/chat/index-evil"), "聊天页面")
    _assert_rejected(_payload(url="https://www.zhipin.com.evil/web/chat/index"), "聊天页面")


def test_inspection_rejects_name_mismatch():
    _assert_rejected(_payload(names=["其他人"]), "姓名不匹配")


def test_inspection_rejects_missing_or_conflicting_names():
    _assert_rejected(_payload(names=[]), "无法唯一确认")
    _assert_rejected(_payload(names=["徐诚君", "其他人"]), "无法唯一确认")


def test_inspection_rejects_unready_editor_or_message_list():
    _assert_rejected(_payload(editorReady=False), "输入框")
    _assert_rejected(_payload(messageListReady=False), "消息列表")


def test_inspection_rejects_captcha_or_risk_state():
    _assert_rejected(
        _payload(riskDetected=True, riskDetail="请完成安全验证"),
        "安全验证",
    )


def test_inspection_rejects_invalid_payload_types():
    _assert_rejected("not-json", "页面检查结果")
    _assert_rejected(_payload(duplicateCount="0"), "页面检查结果")


def test_inspection_requires_all_selectors():
    page = FakePage([_payload()])
    incomplete = dict(SELECTORS)
    incomplete.pop("own_message_css")

    try:
        inspect_current_chat(page, "徐诚君", "固定消息", incomplete)
    except ChatPageError as exc:
        assert "选择器" in str(exc)
    else:
        raise AssertionError("缺少选择器时应停止")

    assert page.calls == []


class FakeEditor:
    def __init__(self, fail_on=None):
        self.inputs = []
        self.fail_on = fail_on

    def input(self, value):
        self.inputs.append(value)
        if value == self.fail_on:
            raise RuntimeError("input failed")

    def clear(self):
        self.inputs.append("<clear>")


class SendPage(FakePage):
    def __init__(self, payloads, editor=None):
        super().__init__(payloads)
        self.editor = editor
        self.ele_calls = []

    def ele(self, selector, timeout=None):
        self.ele_calls.append((selector, timeout))
        return self.editor


def test_send_submits_exactly_once_and_verifies_new_own_message():
    editor = FakeEditor()
    page = SendPage(
        [_payload(), _payload(editorText="固定消息"), _payload(duplicateCount=1)],
        editor,
    )

    result = send_current_chat_message(
        page,
        "徐诚君",
        "固定消息",
        SELECTORS,
        poll_attempts=2,
        poll_interval=0,
        sleep=lambda _: None,
    )

    assert result.status == "sent"
    assert editor.inputs == ["固定消息", Keys.ENTER]
    assert page.ele_calls == [('css:.boss-chat-editor-input[contenteditable="true"]', 2)]


def test_send_rejects_page_duplicate_before_filling():
    editor = FakeEditor()
    page = SendPage([_payload(duplicateCount=1)], editor)

    try:
        send_current_chat_message(page, "徐诚君", "固定消息", SELECTORS)
    except ChatPageError as exc:
        assert "已经存在" in str(exc)
    else:
        raise AssertionError("页面已有相同消息时应拒绝发送")

    assert editor.inputs == []
    assert page.ele_calls == []


def test_send_rejects_existing_draft_before_filling():
    editor = FakeEditor()
    page = SendPage([_payload(editorText="人工草稿")], editor)

    try:
        send_current_chat_message(page, "徐诚君", "固定消息", SELECTORS)
    except ChatPageError as exc:
        assert "不为空" in str(exc)
    else:
        raise AssertionError("输入框已有草稿时应拒绝发送")

    assert editor.inputs == []
    assert page.ele_calls == []


def test_name_change_after_fill_clears_without_submitting():
    editor = FakeEditor()
    page = SendPage(
        [_payload(), _payload(names=["其他人"], editorText="固定消息")],
        editor,
    )

    result = send_current_chat_message(
        page,
        "徐诚君",
        "固定消息",
        SELECTORS,
        poll_attempts=1,
        poll_interval=0,
        sleep=lambda _: None,
    )

    assert result.status == "failed_before_submit"
    assert editor.inputs == ["固定消息", "<clear>"]
    assert Keys.ENTER not in editor.inputs


def test_filled_text_mismatch_clears_without_submitting():
    editor = FakeEditor()
    page = SendPage([_payload(), _payload(editorText="被页面改写")], editor)

    result = send_current_chat_message(page, "徐诚君", "固定消息", SELECTORS)

    assert result.status == "failed_before_submit"
    assert "不一致" in result.error
    assert editor.inputs == ["固定消息", "<clear>"]
    assert Keys.ENTER not in editor.inputs


def test_missing_editor_fails_before_submit():
    page = SendPage([_payload()], None)

    result = send_current_chat_message(page, "徐诚君", "固定消息", SELECTORS)

    assert result.status == "failed_before_submit"
    assert "输入框" in result.error


def test_input_failure_is_cleared_and_fails_before_submit():
    editor = FakeEditor(fail_on="固定消息")
    page = SendPage([_payload()], editor)

    result = send_current_chat_message(page, "徐诚君", "固定消息", SELECTORS)

    assert result.status == "failed_before_submit"
    assert editor.inputs == ["固定消息", "<clear>"]


def test_exception_after_enter_is_pending_and_never_retries():
    editor = FakeEditor()
    page = SendPage(
        [_payload(), _payload(editorText="固定消息"), RuntimeError("page disconnected")],
        editor,
    )

    result = send_current_chat_message(
        page,
        "徐诚君",
        "固定消息",
        SELECTORS,
        poll_attempts=2,
        poll_interval=0,
        sleep=lambda _: None,
    )

    assert result.status == "pending_verification"
    assert editor.inputs.count(Keys.ENTER) == 1


def test_enter_exception_is_pending_because_submit_result_is_uncertain():
    editor = FakeEditor(fail_on=Keys.ENTER)
    page = SendPage([_payload(), _payload(editorText="固定消息")], editor)

    result = send_current_chat_message(page, "徐诚君", "固定消息", SELECTORS)

    assert result.status == "pending_verification"
    assert editor.inputs.count(Keys.ENTER) == 1


def test_verification_timeout_is_pending_without_second_submit():
    editor = FakeEditor()
    page = SendPage(
        [
            _payload(),
            _payload(editorText="固定消息"),
            _payload(),
            _payload(),
        ],
        editor,
    )

    result = send_current_chat_message(
        page,
        "徐诚君",
        "固定消息",
        SELECTORS,
        poll_attempts=2,
        poll_interval=0,
        sleep=lambda _: None,
    )

    assert result.status == "pending_verification"
    assert editor.inputs.count(Keys.ENTER) == 1
