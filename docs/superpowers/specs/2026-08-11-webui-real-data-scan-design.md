# WebUI 真实数据与筛选接入设计

> 日期：2026-08-11

## 1. 目标与范围

把现有 `webui/` 从静态预览接成可运行的本地招聘工作台第一阶段。工作台读取真实岗位、候选人和联系队列，管理项目专用浏览器，并能从网页启动、停止一个单岗位筛选任务和查看实时进度。

本阶段不提供任何网页真实沟通能力：不打招呼、不发送普通消息、不创建真实联系批次。现有前端模拟的“已发送”“已拉黑”等假操作必须移除或禁用。

## 2. 已确认业务规则

- 每次筛选只处理一个已配置岗位。
- 默认纯规则筛选，网页可选启用 AI 二次复核。
- 同一时间只允许一个筛选任务运行。
- 网页刷新或关闭不停止后台任务。
- 浏览器登录、短信验证和验证码仍在项目专用可见浏览器中人工处理。
- 后续批次发送采用最多 5 人、分层准入和动态确认短语，但不属于本阶段实现。
- 第一阶段仅监听 `127.0.0.1`，不实现密码、局域网或公网访问。

## 3. 可迁移性约束

代码、测试和前端资源不得包含当前电脑的盘符、用户名、浏览器安装位置、profile 绝对路径或固定业务数据绝对路径。

运行目录规则：

- 源码模式默认使用项目根目录中的现有数据。
- Windows 打包模式默认使用 `%LOCALAPPDATA%/BossResumeFilter/Data`。
- `BOSS_RESUME_FILTER_DATA_DIR` 可覆盖业务数据目录。
- `BOSS_RESUME_FILTER_BROWSER_PROFILE` 可覆盖专用浏览器 profile。
- `BOSS_RESUME_FILTER_BROWSER_PATH` 可覆盖浏览器可执行文件。
- `BOSS_RESUME_FILTER_BROWSER_PORT` 可覆盖 CDP 调试端口。
- WebUI 前端只调用同源相对地址，例如 `/api/jobs`，不写死主机或端口。
- 所有文件路径通过 `pathlib.Path` 和 `paths.py` 生成。

更换电脑后只需要复制数据目录或重新配置、启动专用浏览器并重新登录 BOSS，不需要修改源代码。

## 4. 总体架构

```text
WebUI 浏览器页面
    | 同源 JSON API + SSE
    v
Python 工作台 HTTP 服务
    |-- 只读数据快照
    |-- 专用浏览器状态与启动
    |-- 单任务协调器
    |-- run_smart_scan() 适配器
    `-- 原子任务状态快照
```

后端继续使用 Python 标准库 `http.server.ThreadingHTTPServer`，不新增 Flask、FastAPI、Node 或前端构建依赖。静态资源与 API 由同一服务提供。

后台筛选由单独 daemon 线程执行。HTTP 请求线程只负责校验、创建任务、返回状态和发出停止信号，不直接执行长时间扫描。

## 5. 模块边界

### 5.1 `paths.py`

新增可覆盖的数据目录解析，并提供工作台任务状态路径。模块导入时仍生成统一的运行时路径常量，其他模块不得自行拼接当前机器路径。

### 5.2 `workbench_data.py`

只负责把现有内部数据映射为前端可公开的 JSON 结构：

- 岗位列表：名称、`job_uuid`、是否可运行、规则摘要。
- 候选人列表：稳定身份、姓名、岗位、分数、推荐级别、学历、经验、薪资、资格/复核/沟通状态。
- 联系队列：候选人、岗位、状态、消息、尝试次数和更新时间。
- 首页统计：候选人总数、通过线人数、已打招呼人数、已导入简历人数。

该模块使用现有 `job_config_store`、`storage.read_candidates_snapshot()` 和 `contact_queue.load_contact_queue()`，不复制文件解析逻辑。API 不返回 Cookie、浏览器 profile 路径、AI 密钥、简历文件绝对路径或完整原始候选人对象。

### 5.3 `workbench_tasks.py`

管理唯一活动任务，公开：

- 当前状态快照。
- 创建单岗位筛选任务。
- 发出停止信号。
- 订阅状态变化。

任务状态字段：

```json
{
  "task_id": "随机标识",
  "kind": "scan",
  "status": "idle|queued|running|stopping|completed|failed|stopped",
  "job_name": "小学英语老师",
  "ai_eval": false,
  "progress": 0,
  "message": "",
  "logs": [],
  "started_at": "",
  "finished_at": "",
  "error": ""
}
```

日志保留最近 200 行，每行限制长度；候选人详情和消息正文不写入任务日志。每次状态变化通过 `safe_json_store.py` 原子保存到数据目录。服务重启后可恢复最后状态用于展示；若快照显示 `queued`、`running` 或 `stopping`，恢复为 `failed`，原因标记为“服务上次在任务执行中退出”，绝不自动恢复任务。

### 5.4 `workbench_scan.py`

把 Web 请求转换为现有 `run_smart_scan()` 可接受的 `argparse.Namespace`，并注入：

- `progress_callback` 更新任务进度。
- `stop_event` 支持停止。
- `job_match_callback` 和既有岗位逻辑完成岗位切换与核对。
- `offer_greet_callback` 固定返回拒绝。

安全硬约束：

- `greet=False`
- `re_greet=False`
- `no_offer_greet=True`
- 不允许 `test_chat_message` 或 `send`
- 请求只能选择 `workbench_data.py` 返回的真实岗位名称
- AI 开关只映射为 `ai_eval=True/False`

即使前端参数被篡改，也不能从本阶段 API 触发任何真实消息。

### 5.5 `webui_server.py`

提供静态资源、JSON API 和 SSE。默认绑定 `127.0.0.1`，仅允许配置的高位端口。

所有修改状态的请求要求：

- `Content-Type: application/json`
- `Origin` 缺失或与当前服务同源
- `X-Workbench-CSRF` 与启动时生成、通过 `/api/bootstrap` 返回的内存 token 一致

第一阶段无认证，但仍阻止普通跨站表单和脚本直接触发任务。token 随服务重启变化。

## 6. API 设计

### 6.1 启动信息

`GET /api/bootstrap`

返回 API 版本、CSRF token、浏览器状态、当前任务摘要和功能开关：

```json
{
  "api_version": 1,
  "csrf_token": "...",
  "features": {
    "scan": true,
    "contact_batch": false,
    "real_messaging": false
  },
  "browser": {"status": "running|stopped|error", "message": ""},
  "task": {}
}
```

### 6.2 真实数据

- `GET /api/jobs`
- `GET /api/candidates?job=<name>`
- `GET /api/contact-queue`
- `GET /api/stats`

数据损坏时返回明确的 `500` JSON 错误，不自动从网页请求中修改业务文件。候选人读取使用只读快照接口。

### 6.3 浏览器

- `GET /api/browser`
- `POST /api/browser/start`

启动接口调用 `ensure_project_browser()`。返回专用浏览器 pid、调试端口和状态，但不返回 profile 绝对路径。第一阶段不提供网页关闭浏览器接口。

### 6.4 筛选任务

- `GET /api/tasks/current`
- `POST /api/tasks/scan`
- `POST /api/tasks/current/stop`
- `GET /api/events`

创建请求：

```json
{"job_name": "小学英语老师", "ai_eval": false}
```

存在 `queued`、`running` 或 `stopping` 任务时返回 `409`。创建成功返回 `202`。停止仅设置 `stop_event`，不强杀浏览器或线程。

SSE 事件类型：

- `snapshot`：建立连接时的完整任务状态。
- `task`：状态或进度变化。
- `data_changed`：筛选完成后通知前端重新读取统计和候选人。
- `heartbeat`：空闲期间保持连接。

SSE 断线后前端退避重连；页面始终可通过 `GET /api/tasks/current` 恢复状态。

## 7. 前端行为

### 7.1 启动与共享状态

`app.js` 启动时请求 `/api/bootstrap`，保存 CSRF token，加载岗位、统计、候选人、队列并连接 SSE。所有状态来自后端；不再使用空数组作为真实状态来源。

API 不可用时显示“后端未连接”，所有运行按钮禁用，不制造本地假数据。

### 7.2 首页

四个统计改为真实值。浏览器和当前任务状态在首页可见。启动浏览器按钮调用真实 API。

### 7.3 岗位页

第一阶段只读展示真实岗位规则摘要。现有本地编辑和“保存”模拟禁用，并提示岗位配置仍通过现有配置入口维护。

### 7.4 运行页

- 岗位下拉来自 `/api/jobs`。
- 提供“启用 AI 复核”开关。
- “开始筛选”调用 `/api/tasks/scan`。
- “停止”调用停止 API。
- 进度条、状态和日志由 SSE/状态接口驱动。
- 页面刷新后恢复当前任务展示。
- 所有招呼、补发和联系级别控件从第一阶段运行表单移除。

### 7.5 筛选结果页

显示真实候选人并保留全部、推荐 `>=65`、强烈推荐 `>=75`、已打招呼和搜索过滤。操作列不再提供会制造假成功的“打招呼”或“拉黑”按钮。

页面显示禁用的“创建联系批次”按钮及“第二阶段开放”状态，不调用发送 API。

### 7.6 联系清单与统计

联系清单显示真实持久化队列状态，不提供假“记录跟进”。统计页使用真实候选人和队列数据计算现有图表；缺少历史序列的数据保持明确空状态，不生成虚构数字。

## 8. 错误与停止策略

- 浏览器未运行：筛选 API 拒绝启动，提示先启动专用浏览器。
- 未登录、页面错误、岗位切换失败、验证码或风控：沿用现有扫描错误处理，任务进入 `failed` 或 `stopped`。
- 数据文件损坏：API 返回错误，前端显示错误状态；不静默回退成空数组。
- 同时启动第二个任务：返回 `409`。
- 停止请求：状态先变为 `stopping`，由扫描线程在安全检查点变为 `stopped`。
- 服务退出：不自动继续真实任务；下次启动把未完成快照标记为失败。
- 任一错误都不得触发打招呼或普通消息发送。

## 9. 安全边界

- 默认只监听 loopback。
- API 与静态资源同源。
- CSP 改为 `connect-src 'self'`，其余限制保留。
- 修改状态的 API 使用同源校验和 CSRF token。
- 不返回 AI Key、Cookie、profile 路径、简历绝对路径或聊天消息正文。
- 第一阶段没有任何真实发送 API。
- 当前单人测试 CLI 保留，但不暴露到 WebUI。

## 10. 测试与验收

离线测试覆盖：

- 数据目录环境变量覆盖及默认路径。
- 岗位、候选人、队列和统计的 DTO 映射与敏感字段剔除。
- 浏览器状态和启动 API。
- 单任务并发阻断、停止、状态持久化和异常恢复。
- 扫描参数强制关闭所有沟通功能。
- API 路由、JSON 错误、CSRF、同源检查和 SSE 快照。
- 前端不再包含本地假发送逻辑，使用同源 API。

现场验收：

1. 启动工作台后显示真实岗位和统计。
2. 网页启动专用浏览器，并能反映运行状态。
3. 选择一个岗位启动纯规则筛选。
4. 页面实时显示进度；刷新页面后状态仍存在。
5. 筛选结束后结果页显示真实候选人。
6. 停止按钮能在安全检查点停止任务。
7. 结果页没有可触发真实发送的操作。
8. 代码与测试中不存在当前电脑绝对业务路径。
9. 完整离线测试、Python 编译、JavaScript 语法检查和 `git diff --check` 通过。

## 11. 非目标

- 密码登录、局域网或公网部署。
- 多用户、多租户和权限系统。
- 网页编辑岗位配置。
- 网页真实打招呼、普通消息或批次发送。
- 自动处理验证码。
- 服务进程重启后自动恢复正在执行的筛选。
- 数据库迁移、前端框架迁移或桌面容器打包。
