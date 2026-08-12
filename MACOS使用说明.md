# macOS 使用说明（2.28 跨平台线）

本版本线：`2.28.0-macos-crossplatform`  
与 Windows `2.27-backend` 线**版本脱离**，可独立升级与回退。

## 1. 环境要求

- macOS 12+（建议 13+）
- Python 3.11+（源码运行）
- 已安装 **Google Chrome**（推荐）或 Microsoft Edge
- 能访问 `https://www.zhipin.com`

## 2. 首次准备

```bash
cd /path/to/boss-resume-workbench
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

可选：指定浏览器

```bash
export BOSS_RESUME_FILTER_BROWSER_PATH="/Applications/Google Chrome.app"
# 或可执行文件：
# export BOSS_RESUME_FILTER_BROWSER_PATH="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
```

可选：独立数据目录（推荐把配置/候选人与代码分开）

```bash
export BOSS_RESUME_FILTER_DATA_DIR="$HOME/BossResumeFilterData"
mkdir -p "$BOSS_RESUME_FILTER_DATA_DIR"
```

## 3. 启动工作台

```bash
source .venv/bin/activate
python bossmaster.py --webui --webui-port 8098
```

浏览器打开：

- http://127.0.0.1:8098

## 4. 正确筛选顺序（很重要）

1. 在 WebUI 点「启动专用浏览器」
2. 在弹出的**专用 Chrome** 中登录 BOSS（不要用日常 Chrome）
3. 确认地址类似：  
   `https://www.zhipin.com/web/chat/recommend`
4. 页面上能看到候选人卡片
5. 确认当前岗位与 WebUI 选择的岗位一致
6. 再点「开始筛选」

如果专用浏览器已启动但推荐页还没出来，WebUI 会提示“尚未打开推荐牛人页”，此时不要硬筛。

## 5. 数据与 profile 位置

| 项目 | 默认路径 |
|------|----------|
| 业务数据（源码） | 项目目录，或 `BOSS_RESUME_FILTER_DATA_DIR` |
| 专用浏览器 profile | `~/Library/Application Support/BossResumeFilter/BrowserProfile` |
| 调试端口 | `127.0.0.1:9222` |

## 6. 常见问题

### 6.1 一直 0 人 / 页面没加载

优先检查：

1. 是否在**专用浏览器**里登录（不是日常 Chrome）
2. 是否停在推荐牛人页且卡片可见
3. 岗位是否一致
4. 日志是否提示“尚未打开推荐牛人页”

### 6.2 找不到浏览器

安装 Chrome，或设置：

```bash
export BOSS_RESUME_FILTER_BROWSER_PATH="/Applications/Google Chrome.app"
```

### 6.3 端口被占用

```bash
export BOSS_RESUME_FILTER_BROWSER_PORT=9333
```

### 6.4 权限弹窗

首次 macOS 可能询问网络/自动化相关权限。请允许终端或 Python 访问网络。

## 7. 与 Windows 版本关系

- Windows 既有线：`2.27-backend`
- 本 Mac/跨平台线：`2.28.0-macos-crossplatform`
- 配置文件 `job_config.json` 可互通
- 不要混用两边的浏览器 profile 目录

## 8. 快速自检

```bash
python - <<'PY'
from browser_runtime import find_browser_executable, get_browser_profile_dir, get_debug_port, describe_browser_readiness
print("browser =", find_browser_executable())
print("profile =", get_browser_profile_dir())
print("port =", get_debug_port())
print("status =", describe_browser_readiness())
PY
```
