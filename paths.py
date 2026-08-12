import shutil
import os
import sys
from pathlib import Path


APP_DIR_NAME = "BossResumeFilter"


def get_windows_app_root() -> Path:
    """Return the per-user writable root used by the Windows build."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    root = (
        Path(local_app_data)
        if local_app_data
        else Path.home() / "AppData" / "Local"
    )
    return root / APP_DIR_NAME


def get_macos_app_root() -> Path:
    """Return the per-user writable root used by the macOS build."""
    return Path.home() / "Library" / "Application Support" / APP_DIR_NAME


def get_base_dir() -> Path:
    """
    获取程序基础目录（处理 PyInstaller 打包后的路径）。

    - 源码运行：返回脚本所在目录
    - Windows EXE：返回 %LOCALAPPDATA%/BossResumeFilter/Data
    - macOS frozen：返回 ~/Library/Application Support/BossResumeFilter/Data
    - 旧 macOS .app 旁路：若 .app 父目录可写则沿用，否则落到用户目录
    """
    if getattr(sys, 'frozen', False):
        if sys.platform == 'win32':
            base = get_windows_app_root() / "Data"
            base.mkdir(parents=True, exist_ok=True)
            return base
        if sys.platform == 'darwin':
            # Prefer a stable per-user data dir so login/profile/config survive
            # app relocation and permission restrictions.
            base = get_macos_app_root() / "Data"
            try:
                base.mkdir(parents=True, exist_ok=True)
                return base
            except OSError:
                fallback = Path.home() / ".boss-resume-filter"
                fallback.mkdir(parents=True, exist_ok=True)
                return fallback
        exe_dir = Path(sys.executable).parent.resolve()
        return exe_dir
    return Path(__file__).parent.resolve()


def get_runtime_data_dir() -> Path:
    """Return the writable business-data directory for this installation."""
    override = os.environ.get("BOSS_RESUME_FILTER_DATA_DIR", "").strip()
    if override:
        return Path(override).expanduser().resolve(strict=False)
    return get_base_dir()


def get_workbench_task_state_path(base_dir: Path | None = None) -> Path:
    """Return the persisted WebUI task-state snapshot path."""
    return (base_dir or BASE_DIR) / "workbench_task.json"


def ensure_config_files(base_dir: Path) -> None:
    """
    确保配置文件存在。首次运行时（如 macOS DMG 安装后），
    从 PyInstaller 嵌入的 _MEIPASS 复制默认配置到可写位置。

    Args:
        base_dir: 程序基础目录
    """
    if not getattr(sys, 'frozen', False):
        return

    if not hasattr(sys, '_MEIPASS'):
        return

    meipass = Path(sys._MEIPASS)
    config_files = ["job_config.json", "selectors.json", "api_config.json", "ui_config.json"]

    for fname in config_files:
        target = base_dir / fname
        if not target.exists():
            src = meipass / fname
            if src.exists():
                try:
                    shutil.copy2(str(src), str(target))
                except OSError as e:
                    print(f"无法初始化配置文件 {fname}：{e}")


def get_api_config_path(base_dir: Path | None = None, *, for_write: bool = False) -> Path:
    """Return the runtime API config path.

    In source mode, user edits go to ignored api_config.local.json so the
    tracked api_config.json can stay a release/default template. Frozen builds
    keep using api_config.json in the per-user data directory.
    """
    root = base_dir or BASE_DIR
    default_path = root / "api_config.json"
    local_path = root / "api_config.local.json"
    if getattr(sys, 'frozen', False):
        return default_path
    if for_write or local_path.exists():
        return local_path
    return default_path


# 便捷常量
BASE_DIR = get_runtime_data_dir()
BASE_DIR.mkdir(parents=True, exist_ok=True)
ensure_config_files(BASE_DIR)
SELECTORS_PATH = BASE_DIR / "selectors.json"
CONFIG_PATH = BASE_DIR / "job_config.json"
JOB_CONFIG_DRAFT_PATH = BASE_DIR / "job_config_draft.json"
CANDIDATES_PATH = BASE_DIR / "candidates_all.json"
CANDIDATES_XLSX_PATH = BASE_DIR / "candidates_all.xlsx"
CONTACT_QUEUE_PATH = BASE_DIR / "contact_queue.json"
CHAT_MESSAGE_LOG_PATH = BASE_DIR / "chat_message_log.json"
