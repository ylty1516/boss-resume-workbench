# WebUI 岗位配置恢复与推荐牛人打招呼实现计划

> **面向 AI 代理的工作者：** 必需子技能：使用 superpowers:subagent-driven-development（推荐）或 superpowers:executing-plans 逐任务实现此计划。步骤使用复选框（`- [ ]`）语法来跟踪进度。

**目标：** 恢复可真实保存/启用的岗位配置页，加固推荐牛人筛选，并接入自定义正文打招呼与 60 次额度控制。

**架构：** 岗位配置拆成“草稿 + 启用配置”两层；筛选继续走 `run_smart_scan` 且强制无发送；打招呼作为独立任务，额度由 BOSS 剩余次数、本地成功次数、岗位额度三者取严。

**技术栈：** Python 标准库 HTTP、现有 `job_config_store` / `safe_json_store`、静态 `webui/`、标准库单元测试。

**规格：** `docs/superpowers/specs/2026-08-11-webui-job-config-and-greet-design.md`

---

## 文件结构

- 创建：`workbench_job_config.py` — 草稿加载/保存、体检、启用、额度合计校验、招呼正文默认值
- 创建：`tests/unit/test_workbench_job_config.py`
- 修改：`paths.py` — 草稿路径常量
- 修改：`workbench_data.py` — 返回启用配置摘要与草稿脏标记
- 修改：`webui_server.py` — 岗位草稿/启用 API；恢复推荐页预检；后续打招呼 API
- 修改：`webui/index.html` / `webui/app.js` / `webui/styles.css` — 完整岗位配置页与联系页
- 修改：`workbench_scan.py` — 保持中断失败态；筛选仍强制无发送
- 创建：`workbench_greet.py` — 额度、候选池、dry-run、发送任务编排
- 创建：`tests/unit/test_workbench_greet.py`
- 修改：`constants.py` — 全站日上限 60、默认招呼正文
- 修改：`tests/unit/test_webui_server.py` / `test_workbench_data.py` / `test_workbench_scan.py`

---

### 任务 1：岗位草稿存储与启用逻辑

**文件：**
- 创建：`workbench_job_config.py`
- 创建：`tests/unit/test_workbench_job_config.py`
- 修改：`paths.py`
- 修改：`constants.py`

- [ ] **步骤 1：编写失败的测试**

```python
# tests/unit/test_workbench_job_config.py
from pathlib import Path
import json
import workbench_job_config as wjc

DEFAULT_MSG = "您好，我是园区书味苑培训的，目前在招聘教师，看你的简历蛮符合的，方便发份详细的简历过来吗？"

def _rule(**overrides):
    base = {
        "min_exp": 1,
        "edu": "本科",
        "work_location": "苏州",
        "keywords": [],
        "preferred_keywords": [],
        "required_conditions": [],
        "tech_conditions": [],
        "ai_selection_prompt": "",
        "greeting_message": DEFAULT_MSG,
        "daily_greet_quota": 30,
        "offer_greet_after_scan": False,
    }
    base.update(overrides)
    return base


def test_save_draft_and_activate(tmp_path: Path):
    active = tmp_path / "job_config.json"
    draft = tmp_path / "job_config_draft.json"
    payload = {
        "schema_version": 2,
        "job_requirements": {
            "小学英语老师": _rule(daily_greet_quota=30),
            "托教老师": _rule(daily_greet_quota=30),
        },
    }
    result = wjc.save_draft(payload, draft_path=draft, active_path=active)
    assert result["ok"] is True
    assert draft.exists()
    assert not active.exists()

    activated = wjc.activate_draft(draft_path=draft, active_path=active)
    assert activated["ok"] is True
    saved = json.loads(active.read_text(encoding="utf-8"))
    assert "小学英语老师" in saved["job_requirements"]
    assert saved["job_requirements"]["小学英语老师"]["greeting_message"] == DEFAULT_MSG


def test_activate_rejects_quota_over_60(tmp_path: Path):
    active = tmp_path / "job_config.json"
    draft = tmp_path / "job_config_draft.json"
    payload = {
        "schema_version": 2,
        "job_requirements": {
            "A": _rule(daily_greet_quota=40),
            "B": _rule(daily_greet_quota=30),
        },
    }
    wjc.save_draft(payload, draft_path=draft, active_path=active)
    result = wjc.activate_draft(draft_path=draft, active_path=active)
    assert result["ok"] is False
    assert any("60" in issue["message"] for issue in result["issues"])


def test_default_greeting_filled_when_blank(tmp_path: Path):
    draft = tmp_path / "job_config_draft.json"
    active = tmp_path / "job_config.json"
    payload = {
        "schema_version": 2,
        "job_requirements": {"托教老师": _rule(greeting_message="")},
    }
    wjc.save_draft(payload, draft_path=draft, active_path=active)
    data = json.loads(draft.read_text(encoding="utf-8"))
    assert data["job_requirements"]["托教老师"]["greeting_message"] == DEFAULT_MSG
```

- [ ] **步骤 2：运行测试验证失败**

```bash
py tests/run_unit_tests.py tests/unit/test_workbench_job_config.py
```

预期：导入或函数不存在而失败。

- [ ] **步骤 3：实现最少代码**

在 `paths.py` 增加：

```python
JOB_CONFIG_DRAFT_PATH = BASE_DIR / "job_config_draft.json"
```

在 `constants.py` 增加：

```python
DAILY_GREET_GLOBAL_LIMIT = 60
DEFAULT_GREETING_MESSAGE = (
    "您好，我是园区书味苑培训的，目前在招聘教师，看你的简历蛮符合的，"
    "方便发份详细的简历过来吗？"
)
```

实现 `workbench_job_config.py`：

- `normalize_job_payload(payload) -> dict`
- `validate_for_activate(payload) -> list[issue]`
- `save_draft(...)`
- `activate_draft(..., confirm_warnings=False)`
- `reset_draft_from_active(...)`
- `load_config_view(active_path, draft_path)`
- 复用 `job_config_store.save_job_config_snapshot/load_job_config_snapshot`
- 复用 `job_config_diagnostics.diagnose_job_config`（若接口不合适则包一层）
- 额度合计 > 60 记为 fatal
- 空 `greeting_message` 填默认正文

- [ ] **步骤 4：运行测试验证通过**

```bash
py tests/run_unit_tests.py tests/unit/test_workbench_job_config.py
```

- [ ] **步骤 5：Commit**

```bash
git add paths.py constants.py workbench_job_config.py tests/unit/test_workbench_job_config.py
git commit -m "feat: 支持岗位配置草稿与启用"
```

---

### 任务 2：岗位配置 API

**文件：**
- 修改：`webui_server.py`
- 修改：`workbench_data.py`
- 修改：`tests/unit/test_webui_server.py`
- 修改：`tests/unit/test_workbench_data.py`

- [ ] **步骤 1：写失败测试**

覆盖：

- `GET /api/jobs/config` 返回 active + draft + dirty + issues
- `PUT /api/jobs/draft` 需要 CSRF，成功写草稿
- `POST /api/jobs/activate` 致命错误 400/409，成功后 `/api/jobs` 可见
- 未启用草稿岗位不出现在 runnable jobs

- [ ] **步骤 2：实现 API**

```text
GET  /api/jobs/config
PUT  /api/jobs/draft
POST /api/jobs/draft/validate
POST /api/jobs/activate
POST /api/jobs/draft/reset
```

`list_jobs` 只读启用配置；额外字段 `has_draft_changes`。

- [ ] **步骤 3：测试通过并 commit**

```bash
git commit -m "feat: 提供岗位草稿与启用 API"
```

---

### 任务 3：恢复完整岗位配置前端

**文件：**
- 修改：`webui/index.html`
- 修改：`webui/app.js`
- 修改：`webui/styles.css`
- 修改：相关前端检查测试（若有）

- [ ] **步骤 1：恢复旧版岗位表单结构**
  - 基本条件、必要/技术条件 chips、AI 提示词
  - 招呼正文、岗位额度
  - 保存草稿 / 启用配置 / 放弃草稿
  - 配置预览与体检

- [ ] **步骤 2：接真实 API，删除假保存文案**

- [ ] **步骤 3：`node --check webui/app.js` 通过后 commit**

```bash
git commit -m "feat: 恢复可保存的岗位配置界面"
```

---

### 任务 4：推荐牛人筛选加固

**文件：**
- 修改：`workbench_scan.py`（保持中断失败）
- 修改：`webui_server.py`（恢复推荐页预检）
- 修改：`webui/index.html` / `webui/app.js` 文案
- 修改：`tests/unit/test_workbench_scan.py`
- 修改：`tests/unit/test_webui_server.py`

- [ ] 推荐牛人页才允许 `POST /api/tasks/scan`
- [ ] 扫描中断不得显示 completed
- [ ] 结果页支持标记合适（`POST /api/candidates/{id}/mark-suitable`）
- [ ] commit：`fix: 加固推荐牛人筛选与中断状态`

---

### 任务 5：额度与打招呼候选池

**文件：**
- 创建：`workbench_greet.py`
- 创建：`tests/unit/test_workbench_greet.py`

- [ ] 实现 `get_quota_snapshot(job_name)`
- [ ] 实现 `list_greet_candidates(job_name)`：`>=65` 自动池，`55-64` 待确认池
- [ ] 本地成功次数、岗位额度、BOSS 剩余次数取严
- [ ] BOSS 次数不可读时 `batch_allowed=false`
- [ ] commit：`feat: 增加打招呼额度与候选池`

---

### 任务 6：打招呼 dry-run 与真实发送任务

**文件：**
- 修改：`workbench_tasks.py`
- 修改：`workbench_greet.py`
- 修改：`webui_server.py`
- 修改：`bossmaster.py`（仅在必要时注入自定义 `greet`）
- 测试：`tests/unit/test_workbench_greet.py` / `test_webui_server.py` / `test_workbench_tasks.py`

- [ ] `POST /api/tasks/greet/dry-run`
- [ ] `POST /api/tasks/greet` + 精确确认短语
- [ ] 自定义正文写入 `chat_start.greet`
- [ ] 成功/失败/待核实状态机；待核实停止整批
- [ ] `features.real_messaging` 完成前保持 false，任务完成后再切 true
- [ ] commit：`feat: 支持自定义正文打招呼任务`

---

### 任务 7：联系页与运行页收尾

**文件：**
- 修改：`webui/index.html` / `webui/app.js` / `webui/styles.css`
- 修改：`README.md` / `webui/交接文档.md`

- [ ] 联系页展示额度、候选池、dry-run、确认发送
- [ ] 首发 UI 限制“先发 1 人验证”
- [ ] 运行页文案改回推荐牛人筛选
- [ ] 文档同步
- [ ] 全量测试：

```bash
py tests/run_unit_tests.py
py -m compileall -q bossmaster.py paths.py workbench_*.py webui_server.py tests/unit
node --check webui/app.js
git diff --check
```

- [ ] commit：`feat: 接通岗位配置与打招呼工作台`

---

## 执行顺序约束

1. 先做任务 1–3，用户立刻可用岗位配置页。
2. 再做任务 4，筛选可用。
3. 最后做任务 5–7；未完成前不打开真实发送开关。
4. 真实 BOSS 发送必须人工授权；自动测试不得批量发送。
