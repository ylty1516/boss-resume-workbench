# macOS / 跨平台适配设计（2.28 线）

## 目标

让另一台 Mac 能稳定完成：

1. 找到本机 Chrome/Edge
2. 启动项目专用浏览器
3. 登录后进入推荐牛人页
4. 正常筛选（不再因“页面没加载/连不上浏览器”误报 0 人）

并与既有 Windows `2.27-backend` **版本脱离**。

## 非目标

- 不在本轮做完整公证签名的 Mac App Store 分发
- 不改招聘业务规则（学历/地点/AI）
- 不自动重发打招呼

## 版本脱离

| 项 | 值 |
|----|----|
| 新版本号 | `2.28.0-macos-crossplatform` |
| 版本线 | `macos-crossplatform` |
| 基线 | `2.27-backend` |
| 分支 | `feature/macos-crossplatform-2.28` |

WebUI `/api/bootstrap` 返回 `app_version` / `app_line`，便于两端对照。

## 设计要点

### 1. 浏览器发现

- Windows：Edge → Chrome（既有）
- macOS：`/Applications` 与 `~/Applications` 下 Chrome/Chromium/Edge `.app` 内可执行文件
- 支持 `BOSS_RESUME_FILTER_BROWSER_PATH` 指向 `.app` 或二进制

### 2. Profile 路径

- Windows：`%LOCALAPPDATA%/BossResumeFilter/BrowserProfile`
- macOS：`~/Library/Application Support/BossResumeFilter/BrowserProfile`
- Linux/源码：`browser/profile`

### 3. 端口归属检测（Mac 关键修复）

`psutil.net_connections` 在 macOS 上常拿不到完整监听表。

顺序：

1. TCP 监听表
2. 进程 cmdline 中的 `--remote-debugging-port`
3. CDP `/json/version` 存活 + profile 匹配

### 4. 页面就绪

- `browser_has_recommend_page` 既有
- 新增 `wait_for_recommend_page` / `describe_browser_readiness`
- 启动浏览器后短轮询推荐页
- 状态接口暴露 `recommend_ready`

### 5. 数据目录

frozen macOS 优先：

`~/Library/Application Support/BossResumeFilter/Data`

避免写到只读 `.app` 旁。

## 验收

1. 单测：Mac profile、Chrome 发现、端口回退、等待推荐页
2. Mac 真机：启动专用浏览器 → 登录 → 推荐页 → 筛选 >0 或明确非“页面未加载”的业务淘汰原因
3. Windows 回归：原 profile/端口行为不变

## 风险

- macOS 权限/首次授权导致启动失败 → 中文错误提示 + 环境变量兜底
- Chrome 多进程导致端口多 PID → 按 profile 过滤
- 与日常 Chrome 共用 profile 的风险 → 继续强制独立 `user-data-dir`
