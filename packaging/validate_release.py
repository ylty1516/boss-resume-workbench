"""Validate that a Windows release contains no local data or browser state."""
from __future__ import annotations

import json
import sys
from pathlib import Path


FORBIDDEN_DIR_NAMES = {"browser", "flows", "profile"}
FORBIDDEN_FILE_NAMES = {
    "boss_login_export.json",
    "candidates_all.json",
    "candidates_all.xlsx",
    "contact_queue.json",
    "export_cookies.py",
    "import_cookies.py",
    "boss_login.py",
}
REQUIRED_FILES = {
    "BossResumeFilter.exe",
    "1-打开专用浏览器.bat",
    "2-配置岗位.bat",
    "3-配置AI模型.bat",
    "4-开始筛选.bat",
    "5-打开数据目录.bat",
    "6-静态工作台预览.bat",
    "7-开始筛选-强制AI二次选择.bat",
    "8-补打招呼-选择人选.bat",
    "使用说明.md",
}
REQUIRED_WEBUI_FILES = {
    "index.html",
    "styles.css",
    "app.js",
    "wave.js",
    "three.core.min.js",
    "three.module.min.js",
}


def _relative(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def _validate_default_job_config(path: Path) -> list[str]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"默认岗位配置不可读：{_relative(path, path.parents[1])} ({exc})"]
    jobs = payload.get("job_requirements", {}) if isinstance(payload, dict) else None
    if jobs != {} or payload.get("requirement_template", "") != "":
        return [f"默认岗位配置不是空白模板：{path.name}"]
    return []


def _validate_default_api_config(path: Path) -> list[str]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"默认 AI 配置不可读：{path.name} ({exc})"]
    if not isinstance(payload, dict):
        return [f"默认 AI 配置格式错误：{path.name}"]
    if "api_key" in payload:
        return [f"默认 AI 配置包含明文 API Key：{path.name}"]
    for key in ("api_provider", "base_url", "model"):
        if str(payload.get(key, "")).strip():
            return [f"默认 AI 配置字段 {key} 不是空白：{path.name}"]
    return []


def validate_release(root: Path) -> list[str]:
    """Return validation errors for one extracted PyInstaller release."""
    release = root.resolve()
    if not release.is_dir():
        return [f"发布目录不存在：{release}"]

    errors: list[str] = []
    top_level = {path.name for path in release.iterdir() if path.is_file()}
    for name in sorted(REQUIRED_FILES - top_level):
        errors.append(f"缺少发布文件：{name}")

    for path in release.rglob("*"):
        if path.is_dir() and path.name.casefold() in FORBIDDEN_DIR_NAMES:
            errors.append(f"包含禁止目录：{_relative(path, release)}")
        elif path.is_file() and path.name.casefold() in FORBIDDEN_FILE_NAMES:
            errors.append(f"包含禁止文件：{_relative(path, release)}")

    webui_dirs = [path for path in release.rglob("webui") if path.is_dir()]
    if len(webui_dirs) != 1:
        errors.append(f"静态工作台目录数量错误：{len(webui_dirs)}")
    else:
        webui_files = {path.name for path in webui_dirs[0].iterdir() if path.is_file()}
        for name in sorted(REQUIRED_WEBUI_FILES - webui_files):
            errors.append(f"静态工作台缺少资源：{name}")

    job_configs = list(release.rglob("job_config.json"))
    api_configs = list(release.rglob("api_config.json"))
    if len(job_configs) != 1:
        errors.append(f"默认岗位配置数量错误：{len(job_configs)}")
    else:
        errors.extend(_validate_default_job_config(job_configs[0]))
    if len(api_configs) != 1:
        errors.append(f"默认 AI 配置数量错误：{len(api_configs)}")
    else:
        errors.extend(_validate_default_api_config(api_configs[0]))

    return errors


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if len(args) != 1:
        print("用法：python packaging/validate_release.py <发布目录>")
        return 2
    errors = validate_release(Path(args[0]))
    if errors:
        for error in errors:
            print(f"FAIL {error}")
        return 1
    print("PASS 发布包不含浏览器、登录态、抓包、候选人数据或非空配置")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
