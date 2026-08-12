# Windows 使用说明

Windows 成品包专项说明。**完整用法、命令参数、评分规则见 [`README.md`](README.md)。** 解压包内的 `使用说明.md` 与本文内容对应。

## 系统要求

- Windows 10/11 x64
- Microsoft Edge（系统默认自带）或 Google Chrome
- BOSS直聘招聘者账号

求职者账号只能验证通用登录和浏览器持久化，不能替代招聘端页面、推荐列表、职位绑定、沟通额度和真实发送验收。

## 隔离路径

程序不会连接日常浏览器，也不导入或导出 Cookie。

- 专用 profile：`%LOCALAPPDATA%\BossResumeFilter\BrowserProfile`
- 配置与数据：`%LOCALAPPDATA%\BossResumeFilter\Data`
- 专用调试端口：`127.0.0.1:19222`

程序连接前会校验端口、监听 PID、`--remote-debugging-port` 和 `--user-data-dir`。端口被其他程序占用、profile 被错误进程使用或归属无法确认时，程序直接停止。

关闭专用浏览器不会删除 profile。下次打开会继续使用已有登录状态。

## 首次使用

1. 双击 `1-打开专用浏览器.bat`。
2. 在弹出的专用浏览器中人工登录 BOSS直聘，并切到招聘端推荐牛人页面。
3. 关闭后重新双击一次，确认登录状态仍在。
4. 双击 `3-配置AI模型.bat`：填提供商/URL/模型/Key；保存后**自动发测试消息测连通**；可选「硬筛后自动二次选择」（默认开）。API Key 只进凭据管理器。
5. 双击 `2-配置岗位.bat`：硬条件只留 **学历/经验/年龄/性别/地点/薪资**；再选预制或自定义 **AI 二次选择提示词**（教师证、专业、稳定性等写这里）。
6. 双击 `4-开始筛选.bat`：第一轮硬筛并保存 → 模型通读完整信息做第二轮精选；筛完列出已打分名单，按序号选择要打招呼的人（回车跳过）。
7. 强制本轮开 AI：`7-开始筛选-强制AI二次选择.bat`（`--ai-eval`）。关掉：`--no-ai-eval`。
8. 双击 `8-补打招呼-选择人选.bat`：从已打分名单里按序号选人再发（`--re-greet`）。
9. 双击 `5-打开数据目录.bat` 看结果。

`6-静态工作台预览.bat` 只看空白静态页。打招呼相关：`--no-offer-greet` / `--greet`。

## 常用命令

```bat
BossResumeFilter.exe --help
BossResumeFilter.exe --browser-only
BossResumeFilter.exe --configure-job
BossResumeFilter.exe --configure-ai
BossResumeFilter.exe --open-data-dir
BossResumeFilter.exe --webui-preview
BossResumeFilter.exe --job "岗位名称"
BossResumeFilter.exe --dom-only
BossResumeFilter.exe --listener-first
BossResumeFilter.exe --ai-eval
BossResumeFilter.exe --no-ai-eval
```

危险或外部动作参数：

- `--clear`：修改候选人运行数据
- `--greet`：扫描后直接发送真实招呼（不再二次询问）
- `--no-offer-greet`：筛完后不弹出「现在打招呼？」
- `--re-greet`：对已有候选人发送真实招呼

空岗位或岗位体检失败时，程序会在启动浏览器、数据迁移和候选人清理前停止。`--clear` 与 `--re-greet` 不能同时使用。

首次招聘端验收不要加 `--greet`。先确认候选人提取、评分和 Excel 正确，再选少量候选人做受控发送测试。

## 自定义浏览器

仅在确有需要时设置：

- `BOSS_RESUME_FILTER_BROWSER_PATH`：指定 `msedge.exe` 或 `chrome.exe`
- `BOSS_RESUME_FILTER_BROWSER_PORT`：修改专用调试端口
- `BOSS_RESUME_FILTER_BROWSER_PROFILE`：修改专用 profile 路径

这些变量不会放宽归属校验。

## 构建发布包

必须在 Windows x64、Python 3.12 环境运行：

```powershell
.\build_windows.ps1
```

构建脚本会安装依赖、运行离线测试、构建 PyInstaller `onedir` 包，并递归检查发布目录。以下内容一律禁止进入发布包：

- `browser/`、profile、Cookie
- `flows` 抓包
- 候选人、联系队列、简历和 Excel
- Cookie 导入/导出或网页登录脚本
- 当前机器的岗位、模型和 API Key 配置

输出：

- 目录：`dist\BossResumeFilter`
- 压缩包：`dist\BossResumeFilter-Windows-x64.zip`

## 验收边界

自动化验证覆盖离线逻辑、Windows 数据路径、专用浏览器归属、空配置保护、静态预览 CSP 和发布包隐私审计。

由于当前开发机不是 Windows 且没有真实招聘账号，最终 EXE 运行、BOSS 招聘端 DOM/API 选择器、职位绑定、沟通额度和真实发送仍需在 Windows 招聘账号上做 smoke test。不能把求职者账号的结果表述为招聘端已验证。


## 打招呼怎么选人

筛完或运行 `8-补打招呼-选择人选.bat` 后，会列出**已打分且可招呼**的人（含待定；已打过/淘汰不显示）。

| 输入 | 含义 |
| --- | --- |
| 回车 / `n` | 不发 |
| `a` / `y` / `all` | 列表全部 |
| `d` / `default` | 只选默认档（推荐+强烈推荐） |
| `1,3,5-8` | 按序号（可区间） |
| `张三,李四` | 按姓名 |

`--greet` 仍是按档位整批自动发（不弹选人）。点对点：`--re-greet --greet-names 张三,李四`。

