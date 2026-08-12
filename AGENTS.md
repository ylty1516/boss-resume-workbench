# 项目说明

本项目服务于一家教育培训机构（托教/课程辅导），核心需求是**从 BOSS直聘 平台筛选求职人才、审核简历、建立沟通并邀约面试**的全流程工作。

## 项目背景

机构在 BOSS直聘 上持续招聘两类老师：
- 托教老师（带上课）
- 专业上课老师

招聘是日常重复性工作（"大浪淘沙，日复一日"），需要高效地从大量求职者中筛出符合条件的人选。

## 核心流程

1. **筛选**：在 BOSS直聘 上按活跃度、工作经验等条件初筛，依据优先/警惕关键词快速判断是否值得细看。
2. **简历**：通过平台内置话术索要简历，审核学历、专业、工作年限、教师资格证、简历措辞等硬性指标。
3. **沟通**：审核通过后发送工作地点、邀约到面，确认面试时间；沟通中判断候选人表达与稳定性。

详细规则（筛选关键词、硬性门槛、老师分类、薪资构成）见 `要求.md`。

## 目录约定

- `要求.md` — 招聘流程与薪资规则的业务文档，是本项目的唯一事实来源；改动业务规则时以此为准。
- `AGENTS.md` — 项目说明与后端代码结构总览（本文档）。
- 后端自动化代码平铺在仓库根目录（`.py` 源文件、`*.json` 配置、`requirements.txt`、`selectors.json`）。
- `browser_runtime.py` — 启动并校验项目专用 Edge/Chrome；不连接日常浏览器，不提供 Cookie 迁移。
- `browser/` — Linux 开发用 Chrome for Testing 与独立 profile；profile 仅本机保留，不进入发布包。
- `webui/` — 空白静态预览，不含登录、后端 API 或浏览器控制。
- `packaging/`、`BossResumeFilter.spec`、`build_windows.ps1` — Windows 发布模板、隐私审计和构建入口。
- `tests/` — 离线单元测试（`tests/run_unit_tests.py` 自动发现全部用例）。
- `logs/`、`backups/`、`.data_transactions/` — 运行日志、自动备份与数据事务。
- `flows` — 本机抓包资料，仅限只读分析，已忽略且禁止进入发布包。

## 后端代码结构

保留完整自动化与后端逻辑，并提供 Windows CLI 打包链路；WebUI 仍是只读静态预览，不是后端控制面。

### ① 浏览器运行与自动化核心 — `browser_runtime.py` + `bossmaster.py`（~6500 行）

- 专用浏览器隔离：校验调试端口、PID、`--user-data-dir`，DrissionPage 仅以 `existing_only` 连接
- `BossAccessGuard` 风控访问闸门：BOSS 冷却期间阻止一切浏览器操作
- 提取管线：`extract_candidates_by_comprehensive_analysis`（DOM 滚动 + listener + API 三路提取）、`_ApiCapture` 内部监听器
- 打招呼：`send_greeting_with_context` / `send_greeting_on_list_page` / `verify_greeting_success`
- 工具：`export_to_excel`、`get_iframe`、`redact_boss_sensitive_text`（脱敏）
- CLI 入口 `run_smart_scan`：`--clear/--job/--greet/--re-greet/--ai-eval/--rounds` 等；GUI 回调参数全部可选，无 GUI 时走命令行交互

### ② 筛选评分 — `filtering.py` + `constants.py`

- `filter_candidate` / `evaluate_candidate`：经验、学历、年龄、性别、薪资、地点、必要条件硬筛 + 技能关键词加权评分
- 学历加分逻辑：非全日制风险识别、四年制本科证据、学信网标记
- `constants.py` 全项目阈值（通过线 55 / 推荐 65 / 强烈推荐 75、滚动参数、关键词表）

### ③ AI 评估层

- `llm_eval.py`（~1200 行）：`evaluate_batch` 批量 LLM 评估、`evaluate_with_resume` 简历二次评估、`probe_model_compatibility` 兼容探测、强制函数输出解析、推荐级别重算
- `ai_adapter.py`（~700 行）：OpenAI/Claude/Azure/自定义端点适配、端点自动发现、能力探测缓存
- `job_ai_parser.py`（~800 行）：AI 增强岗位需求解析，把 AI 补全的技能权重/必要条件合并回配置，带证据行校验防幻觉

### ④ 招聘需求 / 简历解析 — `doc_parser.py`（~1500 行）

- `parse_job_requirements`：纯正则解析职位描述 → 技能关键词、硬条件、薪资、地点、性别
- `generate_config_from_text` 一键生成岗位配置
- 简历/文本解析：学历、经验、求职状态、公司提取

### ⑤ 候选人状态机 — `candidate_workflow.py`

- `derive_candidate_decision` 决策推导、`build_daily_candidate_actions` 每日待办（立即处理/逾期/今天/未来）
- 跟进时机：`classify_followup_timing` / `default_next_followup_at` / 跟进状态应用
- 人工复核开关、沟通状态流转、误推/误杀标记

### ⑥ 持久化层

- `storage.py`（~1000 行）：`candidates_all.json` 全生命周期（读取/合并/去重/黑名单/打招呼状态），`CandidateRepository` 仓储类
- `contact_queue.py`：联系清单队列（待联系/已发送/失败重试）
- `resume_store.py`：简历文件托管（拷贝入库/引用审计/孤儿清理/修复）
- `safe_json_store.py`：JSON 快照原子读写；`data_schema.py`：schema 升级迁移
- `data_recovery.py`（~900 行）：备份/恢复/事务回滚，`create_backup_package` 自动备份轮换
- `job_config_store.py` + `job_identity.py`：岗位配置存取与岗位名归一化

### ⑦ 诊断与安全

- `job_config_diagnostics.py`：岗位配置体检（冲突/遗漏/风险打分）
- `candidate_state_diagnostics.py`：候选人状态冲突检测
- `diagnostic_package.py`：脱敏故障包导出（自动剔除简历/API Key/Cookie）
- `security.py`：API Key 系统凭据存储（Windows DPAPI / macOS Keychain / Linux Secret Service）
- `greeting_failure.py`：打招呼失败原因诊断
- `education_certificate.py`：学信网学历核验自动化
- `migrate_keys.py`：旧密钥迁移工具
- `paths.py`、`selectors.json`、`api_config.json`、`job_config.json`：路径/选择器/配置

### 数据文件

- `candidates_all.json` — 候选人全量数据；`contact_queue.json` — 联系队列
- `requirements.txt` — 依赖（DrissionPage、openpyxl、requests、keyring、pdfminer.six 等，已剔除 GUI 依赖）

## 协作约定

- 涉及候选人个人信息（姓名、联系方式、简历内容）的数据属于隐私，只在本仓库内使用，不得外传或写入公开位置。
- 修改 `要求.md` 时保持信息不丢、不臆造，只调整结构或措辞。
- 提交信息用中文，格式：`类型: 简述`（如 `docs: 更新薪资规则`、`feat: 简历筛选脚本`）。
