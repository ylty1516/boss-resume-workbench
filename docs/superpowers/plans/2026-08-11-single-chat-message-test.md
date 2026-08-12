# 单人已有会话消息测试实现计划

> **面向 AI 代理的工作者：** 必需子技能：使用 superpowers:subagent-driven-development（推荐）或 superpowers:executing-plans 逐任务实现此计划。步骤使用复选框（`- [ ]`）语法来跟踪进度。

**目标：** 增加一个默认 dry-run、显式确认后才会向当前 `徐诚君` 会话发送一条固定索要简历消息的本地 CLI，并以页面核验和独立日志防止重复发送。

**架构：** `chat_message_log.py` 独立保存普通消息尝试状态，`chat_message_sender.py` 封装聊天页只读检查、填写、Enter 提交和发送后核验，`bossmaster.py` 仅做参数编排与人工确认。所有 DOM 规则放进 `selectors.json`；离线单元测试通过假页面对象覆盖失败关闭和一次提交约束。

**技术栈：** Python 3.13、DrissionPage、现有 `safe_json_store.py` 原子 JSON 快照、现有无 pytest 函数式测试运行器。

---

## 文件结构

- 创建 `chat_message_log.py`：普通聊天消息日志、状态校验、防重键和原子状态转换。
- 创建 `chat_message_sender.py`：聊天页检查、姓名匹配、页面防重、输入和一次 Enter 提交、结果核验。
- 创建 `tests/unit/test_chat_message_log.py`：日志验证、状态转换、防重和损坏快照测试。
- 创建 `tests/unit/test_chat_message_sender.py`：使用假页面/假元素覆盖 dry-run、失败关闭、会话切换和提交结果。
- 创建 `tests/unit/test_chat_message_cli.py`：CLI 参数约束、预览、姓名确认和日志编排测试。
- 修改 `paths.py`：增加普通消息日志路径常量。
- 修改 `selectors.json`：增加聊天页姓名、编辑器、消息列表和己方消息选择器。
- 修改 `bossmaster.py`：增加独立 CLI 入口并调用新模块，不把 DOM 逻辑写入主文件。
- 修改 `README.md`：记录测试命令、默认 dry-run 与不可逆发送警告。

## 固定接口

实现过程中保持以下公开接口和状态名不变：

```python
# chat_message_log.py
MESSAGE_LOG_VERSION = 1
BLOCKING_STATUSES = frozenset({"sending", "sent", "pending_verification"})

@dataclass(frozen=True)
class MessageIdentity:
    key: str
    target_name: str
    conversation_identity: str
    identity_confidence: str
    message_sha256: str

class ChatMessageLog:
    def __init__(self, path: str | Path): ...
    def find(self, identity: MessageIdentity) -> dict[str, Any] | None: ...
    def blocks_send(self, identity: MessageIdentity) -> bool: ...
    def claim_sending(self, identity: MessageIdentity, *, verification: str = "发送前页面和姓名检查通过", now: str | None = None) -> bool: ...
    def record(self, identity: MessageIdentity, status: str, *, verification: str = "", error: str = "", now: str | None = None) -> dict[str, Any]: ...

def build_message_identity(target_name: str, message: str, *, conversation_identity: str = "", identity_confidence: str = "name_only") -> MessageIdentity: ...

# chat_message_sender.py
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
    status: str  # sent | pending_verification | failed_before_submit
    verification: str
    error: str = ""

class ChatPageError(RuntimeError): ...

def inspect_current_chat(page: Any, expected_name: str, message: str, selectors: dict[str, Any]) -> ChatInspection: ...
def send_current_chat_message(page: Any, expected_name: str, message: str, selectors: dict[str, Any], *, poll_attempts: int = 10, poll_interval: float = 0.5, sleep: Callable[[float], None] = time.sleep) -> ChatSendResult: ...

# bossmaster.py
RESUME_REQUEST_MESSAGE = "您好，我是园区书味苑培训的，目前在招聘教师，看你的简历蛮符合的，方便发份详细的简历过来吗？"
def run_single_chat_message_test(args: Any, *, page: Any = None, input_fn: Callable[[str], str] = input, output_fn: Callable[[str], None] = print, log_path: str | Path = CHAT_MESSAGE_LOG_PATH) -> int: ...
```

### 任务 1：普通消息日志与防重状态机

**文件：**
- 创建：`chat_message_log.py`
- 修改：`paths.py`
- 测试：`tests/unit/test_chat_message_log.py`

- [x] **步骤 1：编写失败的身份与状态测试**

创建测试，使用 `tempfile.TemporaryDirectory()`，至少包含：

```python
from pathlib import Path
import tempfile

from chat_message_log import ChatMessageLog, build_message_identity


def test_identity_is_stable_and_does_not_store_plain_message():
    first = build_message_identity("徐诚君", "固定消息")
    second = build_message_identity("徐诚君", "固定消息")
    assert first == second
    assert first.message_sha256
    assert "固定消息" not in first.key


def test_sending_sent_and_pending_all_block_resend():
    with tempfile.TemporaryDirectory() as temp_dir:
        log = ChatMessageLog(Path(temp_dir) / "chat_message_log.json")
        identity = build_message_identity("徐诚君", "固定消息")
        for status in ("sending", "sent", "pending_verification"):
            log.record(identity, status, now="20260811_200000")
            assert log.blocks_send(identity) is True


def test_failed_before_submit_can_retry():
    with tempfile.TemporaryDirectory() as temp_dir:
        log = ChatMessageLog(Path(temp_dir) / "chat_message_log.json")
        identity = build_message_identity("徐诚君", "固定消息")
        log.record(identity, "failed_before_submit", error="输入框不可用")
        assert log.blocks_send(identity) is False
```

再覆盖：未知状态拒绝保存、损坏主文件和备份时抛出 `JsonSnapshotError`、日志文件不保存消息全文。

- [x] **步骤 2：运行日志测试并确认失败**

运行：

```bash
py tests/run_unit_tests.py --verbose
```

预期：`test_chat_message_log.py` 导入 `chat_message_log` 失败；现有测试保持通过。

- [x] **步骤 3：实现最小日志模块**

在 `paths.py` 增加：

```python
CHAT_MESSAGE_LOG_PATH = BASE_DIR / "chat_message_log.json"
```

在 `chat_message_log.py`：

- 使用 `hashlib.sha256` 计算消息摘要和防重键。
- 姓名使用 `str.strip()`，空姓名或空消息抛出 `ValueError`。
- 快照结构固定为 `{"version": 1, "records": [...]}`。
- 每条记录只保存身份字段、状态、`verification`、脱敏后的 `error`、`created_at`、`updated_at`，不保存消息全文。
- `_validate_payload()` 严格验证版本、列表、唯一 key 和允许状态。
- 使用模块级 `threading.RLock()` 包裹 `load_json_snapshot()` / `save_json_snapshot()`。
- `record()` 保留原 `created_at` 并更新 `updated_at`。
- `sending`、`sent`、`pending_verification` 返回阻塞；`failed_before_submit` 允许重新确认后尝试。

核心身份计算：

```python
message_sha256 = sha256(message.encode("utf-8")).hexdigest()
identity_value = conversation_identity.strip() or target_name.strip()
key_material = f"{identity_confidence}\0{identity_value}\0{message_sha256}"
key = sha256(key_material.encode("utf-8")).hexdigest()
```

- [x] **步骤 4：运行日志测试并确认通过**

运行：

```bash
py tests/run_unit_tests.py --verbose
```

预期：新增日志测试全部 PASS，测试总失败数为 0。

- [x] **步骤 5：提交任务 1**

```bash
git add paths.py chat_message_log.py tests/unit/test_chat_message_log.py
git commit -m "feat: 增加普通消息防重日志"
```

### 任务 2：聊天页只读检查与页面防重

**文件：**
- 创建：`chat_message_sender.py`
- 修改：`selectors.json`
- 测试：`tests/unit/test_chat_message_sender.py`

- [x] **步骤 1：编写失败的页面检查测试**

用只实现 `run_js()` 的 `FakePage` 返回 JSON 字符串，覆盖：

```python
class FakePage:
    def __init__(self, payloads):
        self.payloads = list(payloads)
        self.calls = []

    def run_js(self, script, *args, **kwargs):
        self.calls.append((script, args))
        return self.payloads.pop(0)


def test_inspection_accepts_exact_current_chat_and_counts_own_duplicate():
    page = FakePage(['{"url":"https://www.zhipin.com/web/chat/index","names":["徐诚君"],"editorReady":true,"duplicateCount":1,"conversationIdentity":"","identityConfidence":"name_only"}'])
    result = inspect_current_chat(page, "徐诚君", "固定消息", SELECTORS)
    assert result.current_name == "徐诚君"
    assert result.duplicate_count == 1


def test_inspection_rejects_name_mismatch():
    page = FakePage(['{"url":"https://www.zhipin.com/web/chat/index","names":["其他人"],"editorReady":true,"duplicateCount":0,"conversationIdentity":"","identityConfidence":"name_only"}'])
    try:
        inspect_current_chat(page, "徐诚君", "固定消息", SELECTORS)
    except ChatPageError as exc:
        assert "姓名不匹配" in str(exc)
    else:
        raise AssertionError("应拒绝错误会话")
```

再覆盖：错误 URL、姓名缺失、多个冲突姓名、编辑器不可用、只统计 `.item-myself` 完全文本而不统计对方消息。测试脚本参数中传消息文本，不把文本插值进 JavaScript 源码。

- [x] **步骤 2：运行页面检查测试并确认失败**

运行：

```bash
py tests/run_unit_tests.py --verbose
```

预期：`test_chat_message_sender.py` 因缺少模块或函数失败。

- [x] **步骤 3：添加聊天选择器和最小检查实现**

在 `selectors.json` 增加：

```json
"chat_message": {
  "_desc": "已有聊天会话的姓名、编辑器和己方消息定位",
  "current_name_css": ".base-info-single-detial .name-box",
  "editor_css": ".boss-chat-editor-input[contenteditable=\"true\"]",
  "message_list_css": ".chat-message-list",
  "own_message_css": ".chat-message-list .item-myself"
}
```

`inspect_current_chat()` 通过一次只读 `run_js()` 返回结构化 JSON：

- URL 必须以 `https://www.zhipin.com/web/chat/index` 开头。
- 只从 `current_name_css` 读取当前详情姓名，不使用左侧列表 `.geek-name`。
- 姓名去空白后必须恰好只有一个唯一值并精确等于目标。
- 编辑器必须可见、`contenteditable=true` 且不带禁用属性。
- 页面防重只遍历 `own_message_css`，以 `textContent.strip()` 与完整消息比较。
- 若页面可提取稳定会话 ID，返回高置信身份；本次没有时返回姓名和 `name_only`。
- JSON 解析失败、字段类型错误均抛出 `ChatPageError`，不返回宽松默认值。

- [x] **步骤 4：运行页面检查测试并确认通过**

运行：

```bash
py tests/run_unit_tests.py --verbose
```

预期：页面检查测试全部 PASS，总失败数为 0。

- [x] **步骤 5：提交任务 2**

```bash
git add selectors.json chat_message_sender.py tests/unit/test_chat_message_sender.py
git commit -m "feat: 增加聊天页只读检查"
```

### 任务 3：一次 Enter 提交与发送后核验

**文件：**
- 修改：`chat_message_sender.py`
- 修改：`tests/unit/test_chat_message_sender.py`

- [x] **步骤 1：编写失败的提交状态测试**

扩展假页面，使其同时实现 `ele()` 并返回 `FakeEditor`：

```python
class FakeEditor:
    def __init__(self, on_submit=None):
        self.inputs = []
        self.on_submit = on_submit

    def input(self, value):
        self.inputs.append(value)
        if value == "\n" and self.on_submit:
            self.on_submit()

    def clear(self):
        self.inputs.append("<clear>")
```

至少覆盖：

```python
def test_send_submits_exactly_once_and_verifies_new_own_message():
    # 检查前 duplicateCount=0，二次姓名检查仍匹配，提交后 duplicateCount=1。
    result = send_current_chat_message(page, "徐诚君", "固定消息", SELECTORS, poll_attempts=2, poll_interval=0, sleep=lambda _: None)
    assert result.status == "sent"
    assert editor.inputs.count("\n") == 1


def test_name_change_after_fill_clears_without_submitting():
    result = send_current_chat_message(page_that_switches_name, "徐诚君", "固定消息", SELECTORS, poll_attempts=1, poll_interval=0, sleep=lambda _: None)
    assert result.status == "failed_before_submit"
    assert "<clear>" in editor.inputs
    assert "\n" not in editor.inputs


def test_exception_after_enter_is_pending_and_never_retries():
    result = send_current_chat_message(page_that_fails_after_enter, "徐诚君", "固定消息", SELECTORS, poll_attempts=2, poll_interval=0, sleep=lambda _: None)
    assert result.status == "pending_verification"
    assert editor.inputs.count("\n") == 1
```

再覆盖：填写前已重复则拒绝、输入失败为 `failed_before_submit`、轮询超时为 `pending_verification`、提交后当前会话切换为 `pending_verification`。

- [x] **步骤 2：运行提交测试并确认失败**

运行：

```bash
py tests/run_unit_tests.py --verbose
```

预期：新增提交测试失败，但已有检查和日志测试通过。

- [x] **步骤 3：实现最小一次提交逻辑**

`send_current_chat_message()` 按固定顺序执行：

1. `inspect_current_chat()` 获取提交前己方重复数；非 0 直接抛 `ChatPageError`。
2. 通过 `page.ele(f"css:{editor_css}", timeout=2)` 取得编辑器。
3. 调用 `editor.input(message)` 一次。
4. 再次运行只读检查；姓名或页面变化时 `editor.clear()` 并返回 `failed_before_submit`。
5. 调用 `editor.input("\n")` 恰好一次，并立即设置本地 `submitted=True`。
6. 在有限轮询中要求当前姓名仍匹配，且己方完全相同消息数大于提交前计数。
7. 满足条件返回 `sent`；提交后的异常、切换或超时返回 `pending_verification`。
8. `finally` 中不得再次输入 Enter；提交前异常尽力清空已填文本。

不要在 sender 内自动重试填写或 Enter；`poll_attempts` 只用于只读核验。

- [x] **步骤 4：运行提交测试并确认通过**

运行：

```bash
py tests/run_unit_tests.py --verbose
```

预期：`test_chat_message_sender.py` 全部 PASS，总失败数为 0。

- [x] **步骤 5：提交任务 3**

```bash
git add chat_message_sender.py tests/unit/test_chat_message_sender.py
git commit -m "feat: 支持单次聊天消息提交与核验"
```

### 任务 4：CLI dry-run、显式确认与日志编排

**文件：**
- 修改：`bossmaster.py`
- 创建：`tests/unit/test_chat_message_cli.py`

- [x] **步骤 1：编写失败的 CLI 编排测试**

用 `unittest.mock.patch` 替换浏览器连接、sender 和日志，至少覆盖：

```python
def test_dry_run_never_calls_sender():
    args = SimpleNamespace(test_chat_message=True, chat_name="徐诚君", send=False)
    code = run_single_chat_message_test(args, page=fake_page, input_fn=lambda _: "", output_fn=output.append, log_path=temp_path)
    assert code == 0
    sender.assert_not_called()


def test_send_requires_full_exact_name_confirmation():
    args = SimpleNamespace(test_chat_message=True, chat_name="徐诚君", send=True)
    code = run_single_chat_message_test(args, page=fake_page, input_fn=lambda _: "y", output_fn=output.append, log_path=temp_path)
    assert code == 2
    sender.assert_not_called()


def test_duplicate_log_blocks_before_confirmation():
    # 预置 sent，确认 input_fn 不应被调用，sender 不应被调用。
    assert code == 2


def test_pending_result_is_persisted_and_returns_nonzero():
    # sender 返回 pending_verification，日志状态必须相同，退出码为 3。
    assert code == 3
```

再覆盖：只允许目标 `徐诚君`、页面已有重复时补记 `sent` 并停止、提交前写入 `sending`、`sent` 返回 0、`failed_before_submit` 返回 1。

- [x] **步骤 2：运行 CLI 测试并确认失败**

运行：

```bash
py tests/run_unit_tests.py --verbose
```

预期：缺少 `run_single_chat_message_test()` 或参数时测试失败。

- [x] **步骤 3：增加参数和独立早期分派**

在 `run_smart_scan()` 的 `utility_group` 增加：

```python
utility_group.add_argument(
    "--test-chat-message",
    action="store_true",
    help="检查当前已有聊天会话；配合 --send 才会真实发送固定索要简历消息",
)
parser.add_argument("--chat-name", type=str, help="单人聊天消息测试的目标姓名")
parser.add_argument("--send", action="store_true", help="允许单人聊天测试进入真实发送确认")
```

解析后、加载岗位配置前执行参数约束：

- `--test-chat-message` 必须搭配 `--chat-name 徐诚君`。
- `--send` 只能与 `--test-chat-message` 一起使用。
- 该模式不得与 `--clear`、`--greet`、`--re-greet`、`--job`、`--ai-eval` 等扫描参数组合。
- 合法时立即调用 `run_single_chat_message_test()` 并返回，绝不加载岗位配置或进入扫描。

`run_single_chat_message_test()` 编排顺序：

1. 连接或校验项目专用浏览器。
2. 读取 `load_selectors()["chat_message"]` 并调用只读检查。
3. 用检查得到的身份和固定消息构建 `MessageIdentity`。
4. 页面存在重复时记录 `sent` 并退出，不要求确认。
5. 日志阻塞时显示状态并退出，不要求确认。
6. 输出当前目标、完整消息和 `DRY-RUN`/`真实发送` 模式。
7. dry-run 直接返回 0。
8. 真实发送要求输入完整 `徐诚君`；不一致返回 2。
9. 调用 sender 前记录 `sending`。
10. 将 sender 的 `sent`、`pending_verification`、`failed_before_submit` 映射到日志；退出码分别为 0、3、1。
11. `pending_verification` 明确提示“请人工查看当前聊天，不要重跑”。

- [x] **步骤 4：运行 CLI 测试并确认通过**

运行：

```bash
py tests/run_unit_tests.py --verbose
```

预期：所有 CLI 和现有单元测试 PASS，总失败数为 0。

- [x] **步骤 5：提交任务 4**

```bash
git add bossmaster.py tests/unit/test_chat_message_cli.py
git commit -m "feat: 增加单人聊天消息测试命令"
```

### 任务 5：文档、离线回归与只读现场验收

**文件：**
- 修改：`README.md`
- 复核：`docs/superpowers/specs/2026-08-11-single-chat-message-test-design.md`

- [x] **步骤 1：更新 README 使用说明**

在“受控打招呼”之后增加“已有会话单人消息测试”，写明：

```bash
# 只读检查，不填写、不发送
py bossmaster.py --test-chat-message --chat-name "徐诚君"

# 真实发送；仍需输入完整姓名确认
py bossmaster.py --test-chat-message --chat-name "徐诚君" --send
```

明确区分 `/wapi/zpjob/chat/start` 首次招呼与已有会话普通消息，说明 `sending`/`pending_verification` 会阻止重发，并警告不要手工删除日志绕过防重。

- [x] **步骤 2：运行格式和完整离线回归**

运行：

```bash
py -m compileall -q bossmaster.py chat_message_log.py chat_message_sender.py tests/unit
py tests/run_unit_tests.py

git diff --check
```

预期：编译退出码 0；单元测试 `failures=0`；`git diff --check` 无输出。

- [x] **步骤 3：运行默认 dry-run 现场验收**

前提：用户已手动打开 `徐诚君` 的当前聊天窗口。运行：

```bash
py bossmaster.py --test-chat-message --chat-name "徐诚君"
```

预期输出包含：

```text
模式：DRY-RUN（不会填写或发送）
当前聊天对象：徐诚君
页面检查：通过
消息：您好，我是园区书味苑培训的，目前在招聘教师，看你的简历蛮符合的，方便发份详细的简历过来吗？
```

并人工确认页面输入框仍为空、聊天中没有新增消息。若 dry-run 失败，停止并修复，不进入真实发送。

- [x] **步骤 4：提交任务 5**

```bash
git add README.md
git commit -m "docs: 说明单人聊天消息测试"
```

- [ ] **步骤 5：请求真实发送的当次授权**

向用户重新展示：

- 当前聊天对象：`徐诚君`
- 完整待发送消息
- dry-run 检查结果
- 本地日志防重状态

只有用户在此时再次明确同意，才运行：

```bash
py bossmaster.py --test-chat-message --chat-name "徐诚君" --send
```

此命令还会要求用户在终端输入完整姓名。未获得当次授权时，到此结束，不执行真实发送。

## 完成条件

- 所有新增和现有离线单元测试通过。
- dry-run 在当前 `徐诚君` 会话中通过，且未改变输入框或聊天记录。
- 任何实际发送都必须在计划执行完成后另行取得用户当次授权。
- 全过程只保留本地 commit，不执行 `git push`、不创建远程 PR。
