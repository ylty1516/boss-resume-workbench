# BOSS直聘招聘筛选工具

面向托教 / 课程辅导机构的 BOSS直聘招聘自动化工具。

它帮你从推荐牛人里把人捞出来、按规则硬筛、按关键词打分，可选 AI 二次复核，再导出 Excel 和管理联系队列。需要时也可以受控自动打招呼。

业务规则以 [`要求.md`](要求.md) 为准。改招聘标准先改那份文档，再改配置。

---

## 目录

1. [它做什么 / 不做什么](#它做什么--不做什么)
2. [两种使用方式](#两种使用方式)
3. [Windows 成品包（推荐）](#windows-成品包推荐)
4. [源码运行](#源码运行)
5. [标准使用流程](#标准使用流程)
6. [命令完整说明](#命令完整说明)
7. [岗位配置怎么写](#岗位配置怎么写)
8. [AI 模型配置](#ai-模型配置)
9. [评分怎么算](#评分怎么算)
10. [数据放哪、怎么备份](#数据放哪怎么备份)
11. [安全与隐私边界](#安全与隐私边界)
12. [招聘工作台](#招聘工作台)
13. [常见问题](#常见问题)
14. [开发、测试与打包](#开发测试与打包)
15. [目录结构](#目录结构)

---

## 它做什么 / 不做什么

### 能做

| 能力 | 说明 |
| --- | --- |
| 专用浏览器 | 只启动项目自己的 Edge/Chrome，登录态落在独立 profile |
| 候选人提取 | 推荐页 DOM 滚动 + 页面监听 + API 补全（三路） |
| 规则筛选 | 学历 / 经验 / 年龄 / 性别 / 地点 / 薪资 / 必要条件硬筛 |
| 关键词评分 | 技能与优先条件加权，输出推荐等级 |
| AI 复核 | 可选，对通过规则筛选的人做 LLM 二次评分 |
| 数据落地 | JSON 全生命周期 + Excel 导出 + 联系队列 + 自动备份 |
| 受控打招呼 | 显式加参数才发，默认只扫描不沟通 |

### 明确不做

- **不连接你日常用的 Chrome / Edge**
- **不提供网页登录 API、扫码后端、短信登录后端**
- **不导入 / 导出 Cookie**
- **不在空岗位配置时启动浏览器，也不会自动塞演示岗位**
- **默认运行不发送任何 BOSS 消息**
- **真实工作台只允许本机访问，第一阶段只能读取数据和运行无沟通筛选**

一句话：人在专用浏览器里登录；程序只接管这个专用浏览器干活。

---

## 两种使用方式

| 方式 | 适合谁 | 入口 |
| --- | --- | --- |
| **Windows 成品包** | 日常招聘使用 | `dist/BossResumeFilter-Windows-x64.zip` |
| **源码运行** | 开发、改规则、跑测试 | `python3 bossmaster.py ...` |

Windows 包是 onedir 结构，解压即用，不需要再装 Python。

---

## Windows 成品包（推荐）

### 系统要求

- Windows 10 / 11 x64
- 系统自带 Microsoft Edge，或已安装 Google Chrome
- **BOSS直聘招聘者账号**（求职者账号不能验收招聘端功能）

### 安装

1. 拿到 `BossResumeFilter-Windows-x64.zip`
2. 解压到任意目录（建议路径不要太深，也不要放 OneDrive 同步盘）
3. 你会看到这些文件：

| 文件 | 作用 |
| --- | --- |
| `BossResumeFilter.exe` | 主程序 |
| `1-打开专用浏览器.bat` | 只开浏览器，给人登录 |
| `2-配置岗位.bat` | 粘贴 JD，生成岗位配置 |
| `3-配置AI模型.bat` | 配置模型；Key 进系统凭据库 |
| `4-开始筛选.bat` | 默认只扫描，不打招呼 |
| `5-打开数据目录.bat` | 打开本机数据文件夹 |
| `6-静态工作台预览.bat` | 打开只读静态界面预览 |
| `使用说明.md` | Windows 专用说明 |
| `_internal/` | 运行时依赖，不要删 |

### 本机数据路径（Windows）

| 内容 | 路径 |
| --- | --- |
| 浏览器登录态 profile | `%LOCALAPPDATA%\BossResumeFilter\BrowserProfile` |
| 岗位 / 候选人 / 队列 / 备份 | `%LOCALAPPDATA%\BossResumeFilter\Data` |
| 专用调试端口 | `127.0.0.1:19222` |

关闭浏览器不会清登录态。下次再开 `1-打开专用浏览器.bat` 一般还在。

---

## 源码运行

### 环境

```bash
pip install -r requirements.txt
```

主要依赖：DrissionPage、openpyxl、requests、psutil、keyring、pdfminer.six、python-docx、striprtf、Pillow。

### 源码数据路径

| 环境 | 浏览器 profile | 数据目录 | 调试端口 |
| --- | --- | --- | --- |
| Windows EXE | `%LOCALAPPDATA%\BossResumeFilter\BrowserProfile` | `%LOCALAPPDATA%\BossResumeFilter\Data` | `127.0.0.1:19222` |
| 源码 / Linux | 项目下 `browser/profile` | 项目根目录 | `127.0.0.1:9222` |

### 基本命令

```bash
python3 bossmaster.py --browser-only   # 启动专用浏览器
python3 bossmaster.py --configure-job  # 配置岗位
python3 bossmaster.py --configure-ai   # 配置 AI
python3 bossmaster.py                  # 只扫描，不打招呼
python3 bossmaster.py --help
```

Windows 成品包把上面的 `python3 bossmaster.py` 换成 `BossResumeFilter.exe` 即可，参数完全一样。

---

## 标准使用流程

下面按**第一次正式用**来写。Windows 用 bat；源码用对应命令。

### 第 1 步：打开专用浏览器并登录

```bat
1-打开专用浏览器.bat
```

或：

```bash
python3 bossmaster.py --browser-only
```

然后在弹出的**专用浏览器**里：

1. 人工完成二维码 / 短信 / 验证码登录
2. 确认是**招聘者端**，不是求职端
3. 切到「推荐牛人」页面
4. 关掉再开一次浏览器，确认登录还在

程序不会替你登录，也不会帮你搬 Cookie。

### 第 2 步：配置岗位

```bat
2-配置岗位.bat
```

或：

```bash
python3 bossmaster.py --configure-job
```

1. 把完整职位描述粘贴进去
2. 单独一行输入 `END` 结束
3. 程序解析后写入 `job_config.json`

空岗位配置时，程序会在启动浏览器、改候选人数据之前直接退出：

```text
岗位配置为空，未启动浏览器，也未修改候选人数据。请先运行 --configure-job。
```

退出码为 `2`。

建议 JD 里写清楚：

```text
职位名称：托教老师
工作地点：苏州
薪资：6-9K
任职要求：
1. 本科及以上学历
2. 至少1年托教或小学辅导经验
3. 持有小学教师资格证
4. 熟悉小学数学和英语辅导
```

`职位名称：xxx` 这种显式标签会被优先识别；不要只靠默认值。

### 第 3 步（可选）：配置 AI

只在需要 `--ai-eval` 时才配。

```bat
3-配置AI模型.bat
```

或：

```bash
python3 bossmaster.py --configure-ai
```

按提示输入：

1. 提供商名称（如 `yunyun` / `openai`）
2. Base URL（如 `https://api.yunyun.baby/v1`）
3. 模型名
4. 读取超时（秒）
5. API Key

**API Key 不写进 JSON。**

| 系统 | Key 存放位置 |
| --- | --- |
| Windows | Windows 凭据管理器 |
| macOS | Keychain |
| Linux | Secret Service / KWallet |

模型配置本身：

- Windows EXE → `%LOCALAPPDATA%\BossResumeFilter\Data\api_config.json`
- 源码模式 → 优先 `api_config.local.json`（已被 git 忽略）

### 第 4 步：先只读扫描

**第一次务必不要加 `--greet`。**

```bat
4-开始筛选.bat
```

或：

```bash
python3 bossmaster.py
python3 bossmaster.py --job "托教老师"
python3 bossmaster.py --ai-eval
```

程序会：

1. 检查岗位配置是否为空 / 是否有冲突
2. 连接专用浏览器
3. 在推荐页滚动提取候选人
4. 规则硬筛 + 打分
5. 如开启 `--ai-eval`，再做 AI 二次评分
6. 写入 `candidates_all.json`，并导出 Excel

### 第 5 步：看结果

```bat
5-打开数据目录.bat
```

重点看：

| 文件 | 内容 |
| --- | --- |
| `candidates_all.json` | 候选人全量数据 |
| `candidates_all.xlsx` | Excel 导出，方便人工复核 |
| `contact_queue.json` | 联系队列 |
| `job_config.json` | 当前岗位规则 |
| `logs/` | 运行日志 |
| `backups/` | 自动备份 |

确认提取字段、分数、推荐等级都合理后，再考虑打招呼。

### 第 6 步：受控打招呼（可选）

确认无误后，再小范围发送：

```bash
# 扫描后，给新匹配的人打招呼
python3 bossmaster.py --greet

# 只补发：已匹配但还没打过招呼的
python3 bossmaster.py --re-greet

# 只补发「强烈推荐」
python3 bossmaster.py --re-greet --greet-level strong

# 点对点补发指定姓名
python3 bossmaster.py --re-greet --greet-names 张三,李四
```

`--greet` / `--re-greet` 会产生**真实沟通动作**。首次验收请先只读扫描。

### 已有会话单人消息测试

此命令只用于手工打开的 `徐诚君` 会话，发送固定的索要简历消息。它不搜索候选人、不切换会话，也不触发首次打招呼。

```bash
# 只读检查：不填写、不发送
python3 bossmaster.py --test-chat-message --chat-name "徐诚君"

# 允许进入真实发送；终端仍要求输入完整姓名确认
python3 bossmaster.py --test-chat-message --chat-name "徐诚君" --send
```

默认是 `DRY-RUN`。真实发送前会依次核对聊天页、当前姓名、页面重复消息和本地 `chat_message_log.json`。日志状态为 `sending`、`sent` 或 `pending_verification` 时会阻止重发；不要删除日志绕过防重。若结果为 `pending_verification`，请人工查看当前聊天，不要重新运行发送命令。

这个流程发送已有会话中的普通消息，与通过 `/wapi/zpjob/chat/start` 发起首次招呼是两条独立路径。

---

## 命令完整说明

下面所有命令，Windows 把前缀换成 `BossResumeFilter.exe`。

### 工具类（互斥，一次只能选一个）

| 命令 | 作用 |
| --- | --- |
| `--browser-only` | 只启动专用浏览器，供人工登录 / 切岗位 |
| `--configure-job` | 粘贴 JD 生成岗位配置，不启浏览器 |
| `--configure-ai` | 配置 AI；Key 进系统凭据管理器 |
| `--open-data-dir` | 打开当前用户的数据目录 |
| `--webui` | 打开真实招聘工作台；读取本机数据并运行单岗位无沟通筛选 |
| `--webui-preview` | 打开无 API 的只读静态工作台预览 |
| `--test-chat-message --chat-name "徐诚君"` | 只读检查当前单人聊天，默认不发送 |
| `--test-chat-message --chat-name "徐诚君" --send` | 经完整姓名确认后发送一条固定消息 |
| `--webui-port 8096` | 工作台端口，默认 8096，配合 `--webui` 或 `--webui-preview` |

### 扫描参数

| 命令 | 作用 | 默认 |
| --- | --- | --- |
| （无额外参数） | 扫描 + 规则筛选，**不打招呼** | — |
| `--job "岗位名"` | 只跑指定岗位 | 全部已配置岗位 |
| `--rounds N` | 最大 DOM 滚动轮次 | 30 |
| `--max-candidates N` | API 结构化补全预算 | 160 |
| `--dom-only` | 只用页面 DOM，不做 listener / API 补全 | 关 |
| `--listener-first` | DOM + listener，不做 API 直调补全 | 关 |
| `--ai-eval` | 对通过筛选的人做 LLM 二次评分 | 关 |
| `--verbose` | 输出详细评分明细 | 关 |
| `--list-candidates` | 只列候选人，不打招呼 | 关 |

注意：`--dom-only` 与 `--listener-first` 互斥。

### 数据清理

| 命令 | 作用 |
| --- | --- |
| `--clear` | 清空 `candidates_all.json` 后重新跑 |
| `--clear --keep-greeted` | 清空时保留已打招呼的人 |

`--clear` 会改真实数据。程序会先验证岗位存在且体检通过，再清理。

**禁止组合：** `--clear` 不能和 `--re-greet` 一起用。

### 打招呼

| 命令 | 作用 |
| --- | --- |
| `--greet` | 扫描后给新匹配候选人发真实招呼 |
| `--re-greet` | 给已匹配但未打招呼的人补发 |
| `--greet-level strong` | 仅补发强烈推荐（仅 `--re-greet`） |
| `--greet-level normal` | 补发强烈推荐 + 推荐（默认） |
| `--greet-names 张三,李四` | 点对点补发（仅 `--re-greet`） |

### 常用组合示例

```bash
# 深度只读扫描
python3 bossmaster.py --rounds 50 --max-candidates 200 --verbose

# 指定岗位 + AI 复核，仍不打招呼
python3 bossmaster.py --job "托教老师" --ai-eval

# 只看 DOM，排查接口/监听问题时用
python3 bossmaster.py --dom-only

# 清空后重跑，但保住已经沟通过的人
python3 bossmaster.py --clear --keep-greeted

# 补发强烈推荐
python3 bossmaster.py --re-greet --greet-level strong
```

---

## 岗位配置怎么写

配置文件是运行环境中的 `job_config.json`。推荐始终用 `--configure-job` 从 JD 生成，不要手写整份 JSON，除非你很清楚字段含义。

### 核心字段

| 字段 | 含义 |
| --- | --- |
| `min_exp` | 最低工作年限 |
| `edu` | 学历要求 |
| `max_age` | 年龄上限 |
| `gender` | 性别要求（如有） |
| `work_location` | 工作地点 |
| `salary_min` / `salary_max` | 薪资范围（单位 K） |
| `tech_conditions` | 技术 / 业务条件 |
| `required_conditions` | 必须满足的条件 |
| `keywords` | 评分关键词，权重 1–3 |
| `preferred_keywords` | 加分关键词，加分 1–10 |
| `original_requirement` | 原始 JD，供 AI 作证据 |
| `job_uuid` | 岗位身份，自动生成 |

### 配置体检

运行前会走 `job_config_diagnostics.py`：

- **错误**：直接阻断，不启浏览器
- **提醒**：需要你确认后才继续

常见问题：必要条件互相打架、地点写了但 JD 又写远程、薪资上下限颠倒、关键词为空等。

### 多岗位

`job_config.json` 可同时放多个岗位。扫描时：

```bash
python3 bossmaster.py                  # 跑全部岗位
python3 bossmaster.py --job "托教老师"  # 只跑一个
```

---

## AI 模型配置

### 什么时候需要

只有加了 `--ai-eval`，或你希望 AI 帮你增强解析岗位时，才需要配置。

纯规则筛选**不依赖** AI，也不需要 Key。

### 配置步骤

```bash
python3 bossmaster.py --configure-ai
```

### 兼容性

程序会探测模型是否支持工具调用 / JSON 结构化输出。不兼容时 AI 评估会失败并**保留规则分**，不会瞎改成 0 分糊弄你。

### 安全提醒

- Key 只进系统凭据库
- `api_config.json` 里不应出现 `api_key` 字段
- 不要把 Key 写进 bat、截图、日志或发布包

---

## 评分怎么算

### 推荐等级阈值

| 分数 | 等级 |
| --- | --- |
| ≥ 75 | 强烈推荐 |
| ≥ 65 | 推荐 |
| ≥ 55 | 待定 |
| < 55 | 已淘汰 |

### 硬筛（不过就直接淘汰）

- 经验年限
- 学历
- 年龄
- 性别（若配置）
- 地点
- 薪资期望是否明显高于岗位上限
- 必要条件是否满足

硬筛不过的人**不会**因为关键词很多而被救回来。

### 软分

- `keywords`：命中加权
- `preferred_keywords`：额外加分
- 学历相关加分（如 985/211、硕士等，按规则）

### AI 二次评估

开启 `--ai-eval` 后：

1. 先走规则分
2. 仅对通过筛选的人调模型
3. 模型给出调整分与理由
4. 按新分数重算推荐等级

AI 挂了会保留规则分，并记失败原因。

---

## 数据放哪、怎么备份

### 主要文件

| 路径 | 内容 | 是否敏感 |
| --- | --- | --- |
| `job_config.json` | 岗位规则 | 中（含招聘策略） |
| `api_config.json` | 模型配置，无 Key | 中 |
| `candidates_all.json` | 候选人全生命周期 | **高** |
| `candidates_all.xlsx` | Excel 导出 | **高** |
| `contact_queue.json` | 联系队列 | **高** |
| `resumes/` | 受管简历副本 | **高** |
| `backups/` | 自动备份包 | **高** |
| `.data_transactions/` | schema 升级事务 | 中 |
| `logs/` | 运行日志 | 中（可能含姓名） |
| 浏览器 profile | 登录态 / Cookie | **极高** |

Windows 上这些都在 `%LOCALAPPDATA%\BossResumeFilter\Data`（profile 在并列的 `BrowserProfile`）。

### 写入保护

- JSON 原子写入（先写临时文件再替换）
- 自动备份轮换
- schema 升级带事务，可回滚

### 打开数据目录

```bash
python3 bossmaster.py --open-data-dir
```

Windows 也可直接双击 `5-打开数据目录.bat`。

---

## 安全与隐私边界

### 浏览器隔离

`browser_runtime.py` 连接前会同时校验：

1. 调试端口是否为本程序监听
2. 监听 PID 是否匹配
3. 命令行是否包含预期的 `--remote-debugging-port`
4. 命令行是否包含专用 `--user-data-dir`
5. DrissionPage 仅以 `existing_only` 连接，不乱起浏览器

任一项对不上，程序直接停，不会“将就连一下”。

### 可选环境变量（一般不用改）

| 变量 | 作用 |
| --- | --- |
| `BOSS_RESUME_FILTER_BROWSER_PATH` | 指定 `msedge.exe` / `chrome.exe` |
| `BOSS_RESUME_FILTER_BROWSER_PORT` | 改专用调试端口 |
| `BOSS_RESUME_FILTER_BROWSER_PROFILE` | 改专用 profile 路径 |
| `BOSS_RESUME_FILTER_DATA_DIR` | 改岗位、候选人、队列和任务状态的数据目录 |

这些变量**不会**放宽浏览器归属校验。

### 风控

- `BossAccessGuard`：遇到 BOSS 风控后进入跨进程冷却，冷却期内禁止继续操作
- 验证码：自动停住，等你在专用浏览器里人工处理
- 沟通次数用尽：停止发送并给出原因

### 发布包禁止带出的东西

以下内容**绝不能**进公开仓库或 Windows 发布包：

- `browser/`、profile、Cookie
- `flows` 抓包
- 候选人、联系队列、简历、Excel
- Cookie 导入导出脚本、网页登录脚本
- 当前机器的岗位配置、模型 Key、非空 `api_config`

`packaging/validate_release.py` 会在打包时递归审计这些项。

---

## 招聘工作台

真实工作台：

```bash
python3 bossmaster.py --webui
python3 bossmaster.py --webui --webui-port 8096
```

默认地址为 `http://127.0.0.1:8096`，只监听本机。它读取真实岗位、候选人、联系队列和统计，可启动项目专用浏览器，并且一次只运行一个岗位的筛选任务。

第一阶段安全边界：

- 扫描参数固定为 `greet=false`、`re_greet=false`、`no_offer_greet=true`、`send=false`
- API 不提供打招呼、普通消息、批次发送、重试、拉黑或跟进写入路由
- 联系清单和候选人操作均为只读
- AI 二次复核默认关闭
- 所有 API 与 SSE 校验当前工作台 `Host`；页面修改请求还必须通过同源与 CSRF 校验
- 启动筛选前要求专用浏览器已运行，且岗位不一致时自动拒绝，不在后台等待终端输入
- 单任务约束使用跨进程文件锁与 owner PID，服务异常退出后不会自动恢复旧任务
- 候选人 DTO 不返回简历路径、原始文本、Cookie 或浏览器 profile 路径；队列消息只返回 80 字摘要

仍可启动无后端静态预览：

```bash
python3 bossmaster.py --webui-preview
```

静态预览使用 `connect-src 'none'`，不能读取数据或运行筛选。真实工作台使用 `connect-src 'self'`，但同样不提供网页发送能力。

---

## 常见问题

### 1. 一运行就退出，提示岗位配置为空

先跑：

```bash
python3 bossmaster.py --configure-job
```

空配置是故意拦的，防止误操作污染数据。

### 2. 提示浏览器端口 / profile 归属失败

常见原因：

- 端口 `19222`（Windows）或 `9222`（源码）被别的程序占了
- 有人手动拿日常 Chrome 去挂了同样的调试端口
- 旧进程没退干净

处理：关掉相关浏览器进程，只用本程序的 `--browser-only` 启动。

### 3. 登录总是掉

确认你登录的是**专用浏览器窗口**，不是自己平时开的 Chrome。  
Windows 登录态在 `%LOCALAPPDATA%\BossResumeFilter\BrowserProfile`。

### 4. 扫描不到人

检查：

1. 是否已切到招聘端「推荐牛人」
2. 当前推荐页是否绑定了正确职位
3. 页面是否弹出验证码 / 风控
4. 是否被 `BossAccessGuard` 冷却

可先用 `--dom-only --verbose` 缩小问题。

### 5. 薪资 / 岗位名解析不对

- 教育经历日期（如 `2020-2024`）不应被当成薪资；当前逻辑要求薪资片段带 `K/万`，或写在 `期望薪资：` 标签后
- 岗位名请在 JD 里写 `职位名称：托教老师` 这种显式标签

### 6. AI 评估失败

- 检查 `--configure-ai` 是否配过
- 检查网络和 Base URL
- 模型不兼容时会保留规则分，这是预期行为

### 7. 想清空重来

```bash
python3 bossmaster.py --clear
# 或保留已沟通的人
python3 bossmaster.py --clear --keep-greeted
```

清之前先看 `backups/` 里有没有需要的备份。

### 8. 中文帮助在某些终端乱码 / 报错

程序入口会强制把控制台输出设为 UTF-8。  
Windows 的 bat 也会先执行 `chcp 65001`。若你自己在奇怪的终端里重定向输出仍有问题，优先用自带 bat。

---

## 开发、测试与打包

### 离线测试

```bash
python3 tests/run_unit_tests.py
python3 tests/test_import.py
node --check webui/app.js
```

测试会：

- 自动发现 `tests/unit/test_*.py`
- **不访问** BOSS 页面
- **不连接**真实浏览器
- **不读写**你当前的候选人数据
- 能力探测缓存写到临时路径，不污染项目 `.storage`

### Windows 打包

必须在 **Windows 10/11 x64 + Python 3.12** 上执行：

```powershell
.\build_windows.ps1
```

脚本流程：

1. 创建 `.venv-build`
2. 安装 `requirements-build.txt`
3. 跑完全部离线单元测试和导入烟测
4. PyInstaller 打 `onedir` 包
5. 生成 bat 启动器和 `使用说明.md`
6. `packaging/validate_release.py` 递归隐私审计
7. 自检 `BossResumeFilter.exe --help`
8. 输出：
   - `dist\BossResumeFilter\`
   - `dist\BossResumeFilter-Windows-x64.zip`

Linux 开发机不能当作正式 Windows 交付构建环境；可用 Wine 做辅助验证，但最终验收仍以真机 Windows + 招聘账号为准。

### 招聘端真实验收清单（人工）

自动化测不到这些，必须真人账号：

1. 专用浏览器登录招聘号，登录态可复用
2. 推荐牛人列表能稳定提取
3. 职位绑定正确
4. 规则分 / AI 分与人工判断大体一致
5. Excel 字段完整
6. 小范围 `--re-greet` 发送成功，且额度 / 风控表现正常

**不要**用求职者账号的结果宣称“招聘端已验证”。

---

## 目录结构

```text
boss直聘/
├── bossmaster.py              # CLI 主入口：扫描 / 打招呼 / 工具命令
├── browser_runtime.py         # 专用浏览器启动与归属校验
├── filtering.py               # 规则硬筛 + 打分
├── constants.py               # 阈值、滚动参数、关键词表
├── doc_parser.py              # JD / 简历文本解析
├── job_ai_parser.py           # AI 增强岗位解析
├── llm_eval.py                # AI 批量评估
├── ai_adapter.py              # 多模型适配
├── candidate_workflow.py      # 候选人状态与每日待办
├── contact_queue.py           # 联系队列
├── storage.py                 # 候选人存储
├── resume_store.py            # 简历文件托管
├── data_recovery.py           # 备份 / 恢复
├── data_schema.py             # schema 升级
├── job_config_store.py        # 岗位配置存取
├── job_config_diagnostics.py  # 岗位体检
├── security.py                # API Key 系统凭据存取
├── education_certificate.py   # 学信网学历核验辅助
├── webui_preview.py           # 静态预览服务器
├── webui_server.py            # 本机工作台 API、SSE 与静态资源服务
├── workbench_data.py          # 岗位、候选人、队列脱敏 DTO
├── workbench_scan.py          # 强制关闭沟通的扫描适配器
├── workbench_tasks.py         # 持久化单任务协调器
├── paths.py                   # 跨平台路径
├── selectors.json             # 页面选择器（DOM 变了改这里）
├── requirements.txt           # 运行依赖
├── requirements-build.txt     # 打包依赖
├── BossResumeFilter.spec      # PyInstaller 规格
├── build_windows.ps1          # Windows 一键打包
├── packaging/
│   ├── defaults/              # 发布用空白默认配置
│   └── validate_release.py    # 发布包隐私 / 完整性审计
├── webui/                     # 真实工作台与静态预览共用的前端资源
├── tests/                     # 离线单元测试
├── browser/                   # 开发机浏览器与 profile（不进发布包）
├── dist/                      # 构建产物
├── 要求.md                    # 招聘业务规则（事实来源）
├── 使用说明.md                # 操作手册（与本文互补）
├── WINDOWS使用说明.md         # Windows 专项说明
└── AGENTS.md                  # 给协作 agent 的项目结构说明
```

---

## 相关文档

| 文档 | 用途 |
| --- | --- |
| [`要求.md`](要求.md) | 招聘业务规则：门槛、关键词、薪资、老师分类 |
| [`使用说明.md`](使用说明.md) | 更偏运维细节的操作手册 |
| [`WINDOWS使用说明.md`](WINDOWS使用说明.md) | Windows 成品包专项说明 |
| [`AGENTS.md`](AGENTS.md) | 代码结构与模块职责（给开发 / agent） |
| [`webui/交接文档.md`](webui/交接文档.md) | 静态 WebUI 交接说明 |

---

## 一句话记住

1. **专用浏览器登录**，别碰日常浏览器  
2. **先配置岗位**，空配置直接停  
3. **先只读扫描**，确认结果后再打招呼  
4. **Key 进系统凭据库**，候选人和 profile 永远不进发布包  
5. **真正发消息需要 `--greet`、`--re-greet`，或单人测试的显式 `--send` 和完整姓名确认**；默认不会沟通
