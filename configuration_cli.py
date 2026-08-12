"""Interactive configuration commands used by the packaged CLI."""
from __future__ import annotations

import getpass
import json
import os
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from constants import (
    AI_SELECTION_PROMPT_PRESETS,
    DEFAULT_AI_SELECTION_PROMPT,
    OFFER_GREET_AFTER_SCAN_DEFAULT,
    REQUIRED_CONDITION_PRESETS,
    TECH_CONDITION_PRESETS,
)
from data_schema import upgrade_job_config
from job_identity import normalize_job_name
from paths import CONFIG_PATH, get_api_config_path
from security import get_api_key, save_api_key


def _prompt(label: str, current: str = "") -> str:
    suffix = f" [{current}]" if current else ""
    value = input(f"{label}{suffix}: ").strip()
    return value or current


def _prompt_yes_no(label: str, default: bool = False) -> bool:
    hint = "Y/n" if default else "y/N"
    raw = input(f"{label} [{hint}]: ").strip().lower()
    if not raw:
        return default
    return raw in {"y", "yes", "是", "1"}


def condition_to_text(cond: Any) -> str:
    """Serialize one required/tech condition for display and de-dupe."""
    if isinstance(cond, str):
        return cond.strip()
    if isinstance(cond, dict) and cond.get("type") == "or" and isinstance(cond.get("items"), list):
        items = [str(item).strip() for item in cond["items"] if str(item).strip()]
        return "{" + "|".join(items) + "}" if items else ""
    return str(cond or "").strip()


def parse_condition_text(text: str) -> Any:
    """Parse free-form condition text; `{A|B}` becomes OR condition."""
    line = " ".join(str(text or "").strip().split())
    if not line:
        return ""
    if line.startswith("{") and line.endswith("}"):
        items = [part.strip() for part in line[1:-1].split("|") if part.strip()]
        if len(items) > 1:
            return {"type": "or", "items": items, "category": "复合条件"}
        return items[0] if items else ""
    return line


def toggle_condition(existing: list[Any], value: Any) -> list[Any]:
    """Toggle a condition in a list by display text."""
    target = condition_to_text(value)
    if not target:
        return list(existing)
    result: list[Any] = []
    removed = False
    for item in existing:
        if condition_to_text(item) == target:
            removed = True
            continue
        result.append(item)
    if not removed:
        result.append(value if not isinstance(value, str) else target)
    return result


def edit_condition_list(
    title: str,
    current: list[Any],
    presets: list[str],
) -> list[Any]:
    """Interactive editor: numbered presets + free-form custom lines."""
    selected = list(current or [])
    print(f"\n--- {title} ---")
    print("输入序号切换预设；输入自定义文本添加；输入 d 完成；输入 c 清空。")
    print("复合条件写法：{A|B} 表示满足其一即可。")
    while True:
        selected_texts = {condition_to_text(item) for item in selected}
        print("\n当前已选：" + ("、".join(sorted(selected_texts)) if selected_texts else "（无）"))
        for index, preset in enumerate(presets, 1):
            mark = "[x]" if preset in selected_texts else "[ ]"
            print(f"  {index}. {mark} {preset}")
        raw = input("选择/输入 (序号 / 自定义 / d / c): ").strip()
        if not raw:
            continue
        lower = raw.lower()
        if lower in {"d", "done", "完成", "q"}:
            break
        if lower in {"c", "clear", "清空"}:
            selected = []
            continue
        if raw.isdigit():
            index = int(raw)
            if 1 <= index <= len(presets):
                selected = toggle_condition(selected, presets[index - 1])
            else:
                print("序号超出范围。")
            continue
        parsed = parse_condition_text(raw)
        if not parsed:
            print("空条件，已忽略。")
            continue
        selected = toggle_condition(selected, parsed)
    return selected


def build_manual_job_rule(
    *,
    min_exp: int | None = 0,
    edu: str = "不限",
    max_age: int | None = None,
    gender: str = "",
    work_location: str = "",
    salary_min: int | None = None,
    salary_max: int | None = None,
    keywords: list[dict[str, Any]] | None = None,
    required_conditions: list[Any] | None = None,
    tech_conditions: list[str] | None = None,
    ai_selection_prompt: str = "",
    offer_greet_after_scan: bool = OFFER_GREET_AFTER_SCAN_DEFAULT,
    original_requirement: str = "",
) -> dict[str, Any]:
    """Build one job rule dict used by filtering / scan.

    硬筛字段：edu / min_exp / max_age / gender / work_location / salary_*。
    软标准写入 ai_selection_prompt，供硬筛后的模型二轮选择使用。
    """
    rule: dict[str, Any] = {
        "min_exp": 0 if min_exp is None else min_exp,
        "edu": edu or "不限",
        "gender": gender or "",
        "work_location": work_location or "",
        "keywords": list(keywords or []),
        "preferred_keywords": [],
        "required_conditions": list(required_conditions or []),
        "tech_conditions": list(tech_conditions or []),
        "ai_selection_prompt": str(ai_selection_prompt or "").strip(),
        "offer_greet_after_scan": bool(offer_greet_after_scan),
        "original_requirement": original_requirement or "",
    }
    if max_age is not None:
        rule["max_age"] = max_age
    if salary_min is not None:
        rule["salary_min"] = salary_min
    if salary_max is not None:
        rule["salary_max"] = salary_max
    return rule


def _parse_optional_int(raw: str, label: str) -> int | None:
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError as exc:
        raise ValueError(f"{label}必须是整数") from exc


def _parse_keywords_csv(raw: str) -> list[dict[str, Any]]:
    names = [part.strip() for part in str(raw or "").replace("，", ",").split(",") if part.strip()]
    return [{"name": name, "weight": 2} for name in names]


def _load_job_config() -> dict[str, Any]:
    payload = _load_existing(CONFIG_PATH)
    if not payload:
        return {"schema_version": 2, "requirement_template": "", "job_requirements": {}}
    upgraded, _ = upgrade_job_config(payload)
    if "job_requirements" not in upgraded or not isinstance(upgraded["job_requirements"], dict):
        upgraded["job_requirements"] = {}
    return upgraded


def _save_job_config(config: dict[str, Any]) -> None:
    upgraded, _ = upgrade_job_config(config)
    _atomic_write_json(CONFIG_PATH, upgraded)
    print(f"岗位配置已保存到：{CONFIG_PATH}")


def _print_job_summary(job_name: str, rule: dict[str, Any]) -> None:
    print(f"\n岗位：{job_name}")
    age = rule.get("max_age")
    sal = ""
    if rule.get("salary_min") is not None or rule.get("salary_max") is not None:
        sal = f" 薪资={rule.get('salary_min') or '?'}~{rule.get('salary_max') or '?'}K"
    print(
        f"  硬条件：学历={rule.get('edu', '不限')} 经验≥{rule.get('min_exp', 0)} "
        f"年龄≤{age if age is not None else '不限'} "
        f"地点={rule.get('work_location') or '不限'} 性别={rule.get('gender') or '不限'}{sal}"
    )
    prompt = str(rule.get("ai_selection_prompt") or "").strip()
    if prompt:
        preview = prompt if len(prompt) <= 120 else prompt[:120] + "..."
        print(f"  AI 二轮提示词：已设置（{len(prompt)} 字） {preview}")
    else:
        print("  AI 二轮提示词：未设置（将用内置托教默认提示词）")
    print(f"  筛完后询问打招呼：{'是' if rule.get('offer_greet_after_scan', OFFER_GREET_AFTER_SCAN_DEFAULT) else '否'}")


def _prompt_ai_selection_prompt(current: str = "") -> str:
    """Let user pick a preset or edit free-form AI second-round prompt."""
    print("\n--- AI 二次选择提示词（硬筛通过后，模型通读完整信息用）---")
    print("0) 使用内置默认（托教/教育精选）")
    for index, item in enumerate(AI_SELECTION_PROMPT_PRESETS, 1):
        print(f"{index}) 预制：{item['name']}")
    print(f"{len(AI_SELECTION_PROMPT_PRESETS) + 1}) 自定义 / 编辑当前")
    default_choice = "1" if not current else str(len(AI_SELECTION_PROMPT_PRESETS) + 1)
    choice = _prompt("请选择", default_choice).strip() or default_choice
    if choice == "0":
        return DEFAULT_AI_SELECTION_PROMPT
    if choice.isdigit() and 1 <= int(choice) <= len(AI_SELECTION_PROMPT_PRESETS):
        return str(AI_SELECTION_PROMPT_PRESETS[int(choice) - 1]["prompt"]).strip()
    seed = current or DEFAULT_AI_SELECTION_PROMPT
    print("可在默认/当前内容上改；多行，单独一行 END 结束。")
    return _prompt_multiline("AI 二次选择提示词", seed) or seed


def _configure_job_from_paste() -> int:
    from doc_parser import generate_config_from_text

    print("\n粘贴职位描述，单独一行输入 END 结束：")
    lines: list[str] = []
    while True:
        try:
            line = input()
        except (EOFError, KeyboardInterrupt):
            print("\n已取消。")
            return 1
        if line.strip().upper() == "END":
            break
        lines.append(line)
    text = "\n".join(lines).strip()
    if not text:
        print("未输入内容。")
        return 2

    config = generate_config_from_text(text)
    jobs = config.get("job_requirements") or {}
    if not jobs:
        print("未能解析出岗位。")
        return 2
    job_name, rule = next(iter(jobs.items()))
    print(f"\n解析得到岗位：{job_name}")
    print("硬筛只保留：学历/经验/年龄/性别/地点/薪资；软标准请写进 AI 提示词。")
    # 清空旧式关键词硬门槛，避免粘贴 JD 又塞回 required/tech 当硬杀
    rule["required_conditions"] = []
    rule["tech_conditions"] = []
    rule["keywords"] = []
    rule["preferred_keywords"] = []
    rule["ai_selection_prompt"] = _prompt_ai_selection_prompt(
        str(rule.get("ai_selection_prompt") or "")
    )
    rule["offer_greet_after_scan"] = _prompt_yes_no(
        "筛完后询问是否直接打招呼？",
        default=bool(rule.get("offer_greet_after_scan", OFFER_GREET_AFTER_SCAN_DEFAULT)),
    )
    jobs[job_name] = rule
    config["job_requirements"] = jobs
    _save_job_config(config)
    _print_job_summary(job_name, rule)
    return 0


def _configure_job_manual() -> int:
    print("\n手动填写岗位 — 硬条件仅以下字段（留空=不限）")
    print("学历 / 最低经验 / 最大年龄 / 性别 / 工作地点 / 薪资上下限")
    job_name = _prompt("岗位名称").strip()
    if not job_name:
        print("岗位名称不能为空。")
        return 2
    try:
        min_exp = _parse_optional_int(_prompt("最低经验（年）", "0"), "最低经验")
        max_age = _parse_optional_int(_prompt("最大年龄（留空不限）", ""), "最大年龄")
        salary_min = _parse_optional_int(_prompt("薪资下限 K（留空不限）", ""), "薪资下限")
        salary_max = _parse_optional_int(_prompt("薪资上限 K（留空不限）", ""), "薪资上限")
    except ValueError as exc:
        print(exc)
        return 2
    edu = _prompt("最低学历（高中/中专/大专/本科/硕士/博士/不限）", "大专") or "大专"
    gender = _prompt("性别（男/女/留空不限）", "")
    work_location = _prompt("工作地点（留空不限）", "苏州")
    ai_prompt = _prompt_ai_selection_prompt("")
    offer = _prompt_yes_no("筛完后询问是否直接打招呼？", default=OFFER_GREET_AFTER_SCAN_DEFAULT)
    rule = build_manual_job_rule(
        min_exp=0 if min_exp is None else min_exp,
        edu=edu,
        max_age=max_age,
        gender=gender,
        work_location=work_location,
        salary_min=salary_min,
        salary_max=salary_max,
        keywords=[],
        required_conditions=[],
        tech_conditions=[],
        ai_selection_prompt=ai_prompt,
        offer_greet_after_scan=offer,
        original_requirement=f"手动配置：{job_name}",
    )
    config = _load_job_config()
    existing = config.get("job_requirements") or {}
    target_key = job_name
    for key in list(existing.keys()):
        if normalize_job_name(key) == normalize_job_name(job_name):
            target_key = key
            break
    existing[target_key] = rule
    config["job_requirements"] = existing
    _save_job_config(config)
    _print_job_summary(target_key, rule)
    return 0


def _edit_existing_job_conditions() -> int:
    config = _load_job_config()
    jobs = {
        name: rule
        for name, rule in (config.get("job_requirements") or {}).items()
        if name != "default" and isinstance(rule, dict)
    }
    if not jobs:
        print("当前没有可编辑的岗位，请先新增。")
        return 2
    names = list(jobs.keys())
    print("\n已有岗位：")
    for index, name in enumerate(names, 1):
        print(f"  {index}. {name}")
    choice = _prompt("选择岗位序号或名称").strip()
    if choice.isdigit() and 1 <= int(choice) <= len(names):
        job_name = names[int(choice) - 1]
    else:
        job_name = next(
            (name for name in names if normalize_job_name(name) == normalize_job_name(choice)),
            "",
        )
    if not job_name:
        print("未找到岗位。")
        return 2
    rule = dict(jobs[job_name])
    print(f"\n编辑岗位硬条件与 AI 提示词：{job_name}")
    try:
        min_exp = _parse_optional_int(
            _prompt("最低经验（年）", str(rule.get("min_exp", 0))), "最低经验"
        )
        max_age = _parse_optional_int(
            _prompt("最大年龄（留空不限）", str(rule.get("max_age") or "")), "最大年龄"
        )
        salary_min = _parse_optional_int(
            _prompt("薪资下限 K（留空不限）", str(rule.get("salary_min") or "")), "薪资下限"
        )
        salary_max = _parse_optional_int(
            _prompt("薪资上限 K（留空不限）", str(rule.get("salary_max") or "")), "薪资上限"
        )
    except ValueError as exc:
        print(exc)
        return 2
    rule["min_exp"] = 0 if min_exp is None else min_exp
    rule["edu"] = _prompt("最低学历", str(rule.get("edu") or "不限")) or "不限"
    rule["gender"] = _prompt("性别（男/女/留空不限）", str(rule.get("gender") or ""))
    rule["work_location"] = _prompt("工作地点", str(rule.get("work_location") or ""))
    if max_age is None:
        rule.pop("max_age", None)
    else:
        rule["max_age"] = max_age
    if salary_min is None:
        rule.pop("salary_min", None)
    else:
        rule["salary_min"] = salary_min
    if salary_max is None:
        rule.pop("salary_max", None)
    else:
        rule["salary_max"] = salary_max
    rule["ai_selection_prompt"] = _prompt_ai_selection_prompt(
        str(rule.get("ai_selection_prompt") or "")
    )
    rule["offer_greet_after_scan"] = _prompt_yes_no(
        "筛完后询问是否直接打招呼？",
        default=bool(rule.get("offer_greet_after_scan", OFFER_GREET_AFTER_SCAN_DEFAULT)),
    )
    jobs[job_name] = rule
    config["job_requirements"] = jobs
    _save_job_config(config)
    _print_job_summary(job_name, rule)
    return 0


def configure_job() -> int:
    """Interactive job configuration: hard filters + AI second-round prompt."""
    print("岗位配置")
    print("硬条件仅：学历 / 经验 / 年龄 / 性别 / 地点 / 薪资")
    print("教师证、专业、稳定性等请写进「AI 二次选择提示词」。")
    print("1) 粘贴职位描述自动解析（再设 AI 提示词）")
    print("2) 手动填写硬条件 + AI 提示词")
    print("3) 编辑已有岗位（硬条件 / AI 提示词 / 打招呼）")
    print("0) 退出")
    choice = _prompt("请选择", "2").strip() or "2"
    if choice in {"0", "q", "exit"}:
        return 0
    if choice == "1":
        return _configure_job_from_paste()
    if choice == "2":
        return _configure_job_manual()
    if choice == "3":
        return _edit_existing_job_conditions()
    print("无效选项。")
    return 2


def _load_existing(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        with open(path, "r", encoding="utf-8") as file_obj:
            payload = json.load(file_obj)
    except (OSError, json.JSONDecodeError):
        return {}
    return dict(payload) if isinstance(payload, dict) else {}


def _atomic_write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = Path(str(path) + ".tmp")
    try:
        with open(temp, "w", encoding="utf-8") as file_obj:
            json.dump(payload, file_obj, ensure_ascii=False, indent=4)
            file_obj.flush()
            os.fsync(file_obj.fileno())
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def _prompt_multiline(label: str, current: str = "") -> str:
    """Read multi-line text until a lone END; empty keeps current."""
    print(f"\n{label}")
    print("多行输入，单独一行 END 结束；直接 END 保留原值；输入 CLEAR 清空。")
    if current:
        preview = current if len(current) <= 240 else current[:240] + "..."
        print("--- 当前内容预览 ---")
        print(preview)
        print("--------------------")
    lines: list[str] = []
    while True:
        try:
            line = input()
        except (EOFError, KeyboardInterrupt):
            print("\n已取消，保留原值。")
            return current
        stripped = line.strip()
        if stripped.upper() == "END":
            break
        if stripped.upper() == "CLEAR" and not lines:
            return ""
        lines.append(line)
    text = "\n".join(lines).strip()
    return text if text else current


def configure_ai() -> int:
    """Configure one model without writing the API key to JSON."""
    path = get_api_config_path(for_write=True)
    config = _load_existing(path)

    print("AI 模型配置")
    print("API Key 不会写入配置文件，只保存到系统凭据管理器。")
    print("业务二次选择提示词请在「配置岗位」里写；这里只配模型与自动开关。")
    provider = _prompt("提供商名称", str(config.get("api_provider") or ""))
    base_url = _prompt("Base URL", str(config.get("base_url") or ""))
    model = _prompt("模型名称", str(config.get("model") or ""))
    timeout_raw = _prompt(
        "读取超时（秒）", str(config.get("llm_read_timeout") or 60)
    )

    if not provider or not base_url or not model:
        print("提供商、Base URL 和模型名称都不能为空。")
        return 2
    parsed = urlparse(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        print("Base URL 必须是完整的 http/https 地址。")
        return 2
    try:
        timeout = int(timeout_raw)
    except ValueError:
        print("读取超时必须是整数。")
        return 2
    if not 5 <= timeout <= 3600:
        print("读取超时必须在 5 到 3600 秒之间。")
        return 2

    api_key = getpass.getpass("API Key（留空则保留已保存的 Key）: ").strip()
    if api_key and not save_api_key(provider, api_key, base_url):
        print("API Key 保存失败，配置未修改。")
        return 1

    auto_ai = _prompt_yes_no(
        "硬筛通过并保存后，自动跑模型二次选择？",
        default=bool(config.get("auto_ai_eval_after_scan", True)),
    )

    config.update({
        "api_provider": provider,
        "base_url": base_url.rstrip("/"),
        "model": model,
        "llm_read_timeout": timeout,
        "auto_ai_eval_after_scan": auto_ai,
    })
    # 全局 eval_system_prompt 仅作岗位未写提示词时的兜底，配置 AI 时不再改它
    config.pop("api_key", None)
    saved_models = config.get("saved_models")
    if not isinstance(saved_models, list):
        saved_models = []
    current_ref = {
        "api_provider": provider,
        "base_url": base_url.rstrip("/"),
        "model": model,
    }
    saved_models = [
        item for item in saved_models
        if not (
            isinstance(item, dict)
            and item.get("api_provider") == provider
            and str(item.get("base_url") or "").rstrip("/") == base_url.rstrip("/")
            and item.get("model") == model
        )
    ]
    config["saved_models"] = [current_ref, *saved_models]
    _atomic_write_json(path, config)
    print(f"AI 配置已保存到：{path}")
    print(f"筛后自动二次选择：{'开' if auto_ai else '关（仍可用 --ai-eval / 7号 bat 强制开）'}")

    # 自动连通性测试：发一条极短测试消息
    resolved_key = api_key or get_api_key(provider, base_url)
    if not resolved_key:
        print("未找到 API Key，跳过连通性测试。")
        return 0
    print("\n正在测试模型连通性（发送测试消息）...")
    try:
        from llm_eval import test_model_connectivity

        result = test_model_connectivity(config, resolved_key)
    except Exception as exc:  # noqa: BLE001 - 配置流程不能因探测崩掉
        print(f"连通性测试异常：{exc}")
        return 0
    if result.get("ok"):
        print(
            f"连通成功（{result.get('elapsed', 0):.1f}s，协议 {result.get('protocol', '?')}）"
        )
        if result.get("reply"):
            print(f"模型回复：{result['reply']}")
    else:
        print(f"连通失败：{result.get('message') or '未知原因'}")
        print("配置已保存，修好 Key/网络后可再跑一次 3-配置AI模型.bat 复测。")
    return 0
