# WebUI 真实数据与筛选接入实现计划

> **面向 AI 代理的工作者：** 必需子技能：使用 superpowers:subagent-driven-development（推荐）或 superpowers:executing-plans 逐任务实现此计划。步骤使用复选框（`- [ ]`）语法来跟踪进度。

**目标：** 将静态 WebUI 接入真实岗位、候选人、联系队列、专用浏览器和单岗位筛选任务，同时强制禁用全部网页沟通能力。

**架构：** 使用 Python 标准库同源 HTTP 服务提供静态资源、JSON API 与 SSE；使用一个持久化的单任务协调器在后台线程调用现有 `run_smart_scan()`。前端改为 API 驱动，静态预览保留但在 API 不可用时显示离线状态。

**技术栈：** Python 3.13、`http.server.ThreadingHTTPServer`、线程/事件、现有原子 JSON 存储、原生 JavaScript、SSE、现有无 pytest 函数发现测试器。

---

## 文件职责

- 修改 `paths.py`：可迁移数据目录覆盖与工作台状态路径。
- 创建 `workbench_data.py`：岗位、候选人、队列和统计 DTO。
- 创建 `workbench_scan.py`：构造只读筛选参数并调用现有扫描入口。
- 创建 `workbench_tasks.py`：单任务线程、停止、日志、持久化和事件订阅。
- 创建 `webui_server.py`：真实静态/API/SSE 服务和请求安全校验。
- 修改 `webui_preview.py`：继续提供只读预览，保留严格 CSP。
- 修改 `bossmaster.py`：新增 `--webui` 分派，不改变扫描默认行为。
- 修改 `webui/index.html`：真实状态、只读岗位、筛选控制和禁用联系批次。
- 修改 `webui/app.js`：同源 API、SSE 和真实数据渲染，删除假发送。
- 修改 `webui/styles.css`：后端状态、只读表单和任务状态样式。
- 修改 `webui/交接文档.md`、`README.md`：真实工作台启动与可迁移配置说明。
- 创建 `tests/unit/test_workbench_data.py`。
- 创建 `tests/unit/test_workbench_scan.py`。
- 创建 `tests/unit/test_workbench_tasks.py`。
- 创建 `tests/unit/test_webui_server.py`。
- 修改 `tests/unit/test_paths.py`、`test_webui_preview.py`、`test_webui_preview.py`。

### 任务 1：可迁移运行路径

**文件：**
- 修改：`paths.py`
- 修改：`tests/unit/test_paths.py`

- [x] **步骤 1：编写失败测试**

增加测试验证：

```python
def test_runtime_data_dir_honors_environment_override():
    with tempfile.TemporaryDirectory() as tmpdir, patch.dict(
        os.environ, {"BOSS_RESUME_FILTER_DATA_DIR": tmpdir}
    ):
        assert paths.get_runtime_data_dir() == Path(tmpdir).resolve()


def test_workbench_state_path_is_inside_runtime_data_dir():
    root = Path("runtime-root")
    assert paths.get_workbench_task_state_path(root) == root / "workbench_task.json"
```

同时扫描生产 Python/JS 文件，断言不存在当前机器用户名或绝对业务盘符。

- [x] **步骤 2：运行测试验证失败**

运行：`py tests/run_unit_tests.py`

预期：新测试因函数缺失失败。

- [x] **步骤 3：实现最小路径接口**

在 `paths.py` 中增加：

```python
def get_runtime_data_dir() -> Path:
    override = os.environ.get("BOSS_RESUME_FILTER_DATA_DIR", "").strip()
    if override:
        return Path(override).expanduser().resolve(strict=False)
    return get_base_dir()


def get_workbench_task_state_path(base_dir: Path | None = None) -> Path:
    return (base_dir or BASE_DIR) / "workbench_task.json"
```

让 `BASE_DIR` 来源改为 `get_runtime_data_dir()`，保持源码/打包默认不变。

- [x] **步骤 4：运行测试并提交**

运行：`py tests/run_unit_tests.py`

提交：`feat: 支持可迁移工作台数据目录`

### 任务 2：真实数据 DTO

**文件：**
- 创建：`workbench_data.py`
- 创建：`tests/unit/test_workbench_data.py`

- [x] **步骤 1：编写失败测试**

测试以下公开接口：

```python
def list_jobs(config_path: Path) -> list[dict]: ...
def list_candidates(candidate_path: Path, job_name: str = "") -> list[dict]: ...
def list_contact_queue(candidate_path: Path, queue_path: Path) -> list[dict]: ...
def build_stats(candidates: list[dict]) -> dict: ...
```

断言：

- 岗位返回 `name`、`job_uuid`、`runnable`、规则摘要。
- 候选人返回稳定 `candidate_id` 和前端字段，不返回 `resume_file`、原始全文、Cookie 或路径。
- `55–64`、`>=65`、黑名单、待复核和沟通状态保持可见。
- 队列绑定最新候选人。
- 统计正确计算总数、`>=55`、已打招呼和有简历人数。
- 损坏 JSON 抛出明确异常，不伪装成空列表。

- [x] **步骤 2：运行测试验证失败**

运行：`py tests/run_unit_tests.py`

预期：模块不存在。

- [x] **步骤 3：实现 DTO 映射**

复用：

```python
load_job_config_snapshot(CONFIG_PATH, backup_path=...)
read_candidates_snapshot(str(CANDIDATES_PATH))
load_contact_queue(candidates, CONTACT_QUEUE_PATH)
derive_candidate_decision(candidate)
```

候选人 ID 使用 `geek_id + job_identity_token` 的 SHA-256 摘要，不暴露内部复合键实现。

- [x] **步骤 4：运行测试并提交**

运行：`py tests/run_unit_tests.py`

提交：`feat: 提供工作台真实数据快照`

### 任务 3：只读扫描适配器与后台单任务

**文件：**
- 创建：`workbench_scan.py`
- 创建：`workbench_tasks.py`
- 创建：`tests/unit/test_workbench_scan.py`
- 创建：`tests/unit/test_workbench_tasks.py`

- [x] **步骤 1：编写扫描参数失败测试**

定义：

```python
def build_scan_args(job_name: str, ai_eval: bool) -> argparse.Namespace: ...
def run_workbench_scan(job_name, ai_eval, *, progress_callback, stop_event, runner=None) -> int: ...
```

断言参数固定：

```python
assert args.job == "小学英语老师"
assert args.greet is False
assert args.re_greet is False
assert args.no_offer_greet is True
assert args.test_chat_message is False
assert args.send is False
assert args.ai_eval is True
```

`runner` 收到 `offer_greet_callback`，调用结果始终为 `False`。

- [x] **步骤 2：编写任务协调器失败测试**

定义：

```python
class WorkbenchTaskManager:
    def snapshot(self) -> dict: ...
    def start_scan(self, job_name: str, ai_eval: bool) -> dict: ...
    def stop_current(self) -> dict: ...
    def wait_for_revision(self, revision: int, timeout: float) -> tuple[int, dict]: ...
```

覆盖：

- 初始 `idle`。
- 一次只启动一个任务，第二次抛 `TaskConflictError`。
- 进度回调更新 `progress/message/logs`。
- 日志最多 200 行且单行截断。
- 停止设置事件并进入 `stopping`。
- runner 返回 0 -> `completed`；非 0 -> `failed` 或 `stopped`。
- 异常 -> `failed`，错误文本持久化。
- 重启读取 `running` 快照 -> `failed`，不自动恢复。
- 状态文件使用 `save_json_snapshot()`。

- [x] **步骤 3：运行测试验证失败**

运行：`py tests/run_unit_tests.py`

预期：模块不存在。

- [x] **步骤 4：实现最小扫描适配器和任务协调器**

任务线程调用注入的 `scan_runner`，默认指向 `run_workbench_scan`。每次变化增加 revision 并通过 `Condition.notify_all()` 唤醒 SSE。

任务完成后发布 `data_changed=True` 一次，前端据此刷新数据。

- [x] **步骤 5：运行测试并提交**

运行：`py tests/run_unit_tests.py`

提交：`feat: 增加工作台筛选任务协调器`

### 任务 4：真实 HTTP API 与 SSE

**文件：**
- 创建：`webui_server.py`
- 创建：`tests/unit/test_webui_server.py`
- 修改：`webui_preview.py`
- 修改：`tests/unit/test_webui_preview.py`
- 修改：`bossmaster.py`

- [x] **步骤 1：编写应用路由失败测试**

把路由逻辑放在可离线测试的应用对象：

```python
@dataclass(frozen=True)
class ApiResponse:
    status: int
    content_type: str
    body: bytes

class WorkbenchApplication:
    def handle(self, method, target, headers, body) -> ApiResponse: ...
```

覆盖：

- `/api/bootstrap` 返回 feature flags，发送功能为 false。
- jobs/candidates/queue/stats 返回注入 provider 的 JSON。
- browser GET/POST 返回状态和启动结果，不泄漏 profile 路径。
- scan POST 校验 JSON、岗位、CSRF 和 Origin。
- 第二个任务返回 409。
- stop POST 调用 manager。
- 未知 API 404 JSON。
- API 异常 500 JSON，不返回 traceback。
- 静态路径阻止 `..` 穿越。
- CSP 为 `connect-src 'self'`。

SSE 使用单独生成器测试：初始 `snapshot`、任务变化、`data_changed` 和 heartbeat 格式正确。

- [x] **步骤 2：运行测试验证失败**

运行：`py tests/run_unit_tests.py`

预期：模块不存在。

- [x] **步骤 3：实现服务**

公开：

```python
def serve_workbench(*, host="127.0.0.1", port=8096, open_browser=True) -> int: ...
```

handler 只做 HTTP 解析/写响应，业务路由委托 `WorkbenchApplication`。SSE 连接在 handler 中循环读取 manager revision，断连后结束。

保留 `serve_webui_preview()` 和 `connect-src 'none'`；新增真实服务使用 `connect-src 'self'`。

`bossmaster.py` 新增互斥参数：

```text
--webui          启动真实工作台
--webui-preview  启动只读静态预览
--webui-port     两者共用端口
```

- [x] **步骤 4：运行测试并提交**

运行：`py tests/run_unit_tests.py`

提交：`feat: 提供工作台 API 与实时事件`

### 任务 5：前端接入真实数据和筛选

**文件：**
- 修改：`webui/index.html`
- 修改：`webui/app.js`
- 修改：`webui/styles.css`
- 修改：`tests/unit/test_webui_preview.py`

- [x] **步骤 1：编写失败的静态契约测试**

断言：

- `app.js` 包含相对 `/api/bootstrap`、`/api/tasks/scan` 和 `EventSource('/api/events')`。
- 不存在 `c.greeted = true`、假拉黑或“已向 ... 发送”的逻辑。
- `index.html` 不再显示“静态预览 · 未接后端”。
- 运行页不存在 `run-greet`、`run-regreet`、`run-offer-greet`。
- 存在浏览器启动按钮、真实岗位下拉、AI 开关、任务进度、禁用联系批次按钮。

- [x] **步骤 2：运行测试验证失败**

运行：`py tests/run_unit_tests.py`

预期：静态契约断言失败。

- [x] **步骤 3：实现 API 客户端和页面状态**

前端状态：

```javascript
const state = {
  csrfToken: '', jobs: [], candidates: [], queue: [], stats: {},
  browser: {}, task: {}, connected: false,
};
```

统一请求函数为修改请求附加 `X-Workbench-CSRF`。初始化并行加载 bootstrap/jobs/stats/candidates/queue，连接 SSE；SSE 失败时显示断线并退避重连。

运行页只保留：目标岗位、AI 开关、启动专用浏览器、开始筛选、停止、进度和日志。

岗位页改为只读摘要。结果页操作列改为状态，不提供真实动作；顶部增加禁用的“创建联系批次（第二阶段）”。联系清单只读。

- [x] **步骤 4：运行 JS 语法和完整测试**

运行：

```bash
node --check webui/app.js
py tests/run_unit_tests.py
```

- [x] **步骤 5：提交**

提交：`feat: 接入真实招聘工作台前端`

### 任务 6：文档、现场验收与最终回归

**文件：**
- 修改：`README.md`
- 修改：`webui/交接文档.md`
- 修改：`docs/superpowers/plans/2026-08-11-webui-real-data-scan.md`

- [x] **步骤 1：更新文档**

记录：

```bash
py bossmaster.py --webui
py bossmaster.py --webui --webui-port 8096
```

说明 `--webui-preview` 仍为只读预览；列出数据目录、浏览器路径/profile/端口环境变量；明确当前只监听本机且无网页发送能力。

- [x] **步骤 2：运行静态和离线验证**

```bash
py -m compileall -q bossmaster.py paths.py workbench_data.py workbench_scan.py workbench_tasks.py webui_server.py webui_preview.py tests/unit
node --check webui/app.js
py tests/run_unit_tests.py
git diff --check
```

预期全部退出 0。

- [x] **步骤 3：启动真实工作台现场验收**

在空闲端口启动：

```bash
py bossmaster.py --webui --webui-port 8097
```

通过 HTTP 验证：

- `/api/bootstrap` 为 200，`real_messaging=false`。
- `/api/jobs` 返回真实岗位且无绝对路径。
- `/api/stats` 与数据快照一致。
- 静态首页加载成功，CSP 含 `connect-src 'self'`。

使用浏览器截图检查桌面和移动视口：首页、运行、岗位、结果、联系清单无重叠，真实空/非空状态清晰。

不在自动验收中启动真实筛选，除非用户再次确认当前 BOSS 页面和岗位可用于一次只读现场扫描。

- [x] **步骤 4：安全审查**

确认：

- API 无发送路由。
- 扫描参数强制关闭沟通。
- 前端无假成功逻辑。
- 工作区无候选人数据、任务状态、截图或日志被追踪。
- 生产代码无当前电脑绝对业务路径。

- [x] **步骤 5：提交并报告**

提交：`docs: 说明真实工作台使用方式`

报告分支、提交、测试总数、工作台 URL 和尚未开放的第二阶段能力。
