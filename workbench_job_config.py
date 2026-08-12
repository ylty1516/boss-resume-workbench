"""Draft/activate lifecycle for workbench job configuration."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

from constants import (
    DAILY_GREET_GLOBAL_LIMIT,
    DEFAULT_GREETING_MESSAGE,
    DEFAULT_GREETING_MESSAGE_2,
)
from data_schema import JOB_CONFIG_SCHEMA_VERSION, upgrade_job_config
from job_config_diagnostics import diagnose_job_config
from job_config_store import load_job_config_snapshot, save_job_config_snapshot


def _issue_dict(
    *,
    severity: str,
    code: str,
    message: str,
    job_name: str = "",
    suggestion: str = "",
) -> dict[str, str]:
    return {
        "severity": severity,
        "code": code,
        "message": message,
        "job_name": job_name,
        "suggestion": suggestion,
    }


def _rules_map(payload: dict[str, Any]) -> dict[str, Any]:
    rules = payload.get("job_requirements")
    if rules is None:
        rules = payload.get("jobs")
    if not isinstance(rules, dict):
        return {}
    return rules


def _canonical_digest(payload: dict[str, Any]) -> str:
    normalized = normalize_job_payload(payload)
    encoded = json.dumps(
        normalized,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def normalize_job_payload(payload: dict[str, Any] | None) -> dict[str, Any]:
    """Return a deep-copied, schema-upgraded payload with draft defaults filled."""
    if not isinstance(payload, dict):
        payload = {}
    upgraded, _ = upgrade_job_config(copy.deepcopy(payload))
    rules = _rules_map(upgraded)
    if "job_requirements" not in upgraded:
        upgraded["job_requirements"] = rules
    upgraded["schema_version"] = int(
        upgraded.get("schema_version") or JOB_CONFIG_SCHEMA_VERSION
    )
    for name, rule in list(rules.items()):
        if name == "default" or not isinstance(rule, dict):
            continue
        message = str(rule.get("greeting_message") or "").strip()
        rule["greeting_message"] = message or DEFAULT_GREETING_MESSAGE
        # 第二条第二条；保留用户清空后的空字符串语义（表示不发第二条）
        if "greeting_message_2" not in rule:
            # 兼容旧配置：没有该字段时用默认空串
            rule["greeting_message_2"] = str(DEFAULT_GREETING_MESSAGE_2 or "")
        else:
            rule["greeting_message_2"] = str(rule.get("greeting_message_2") or "").strip()
        quota_raw = rule.get("daily_greet_quota", 0)
        try:
            quota = int(quota_raw or 0)
        except (TypeError, ValueError):
            quota = 0
        rule["daily_greet_quota"] = max(0, quota)
        if "offer_greet_after_scan" not in rule:
            rule["offer_greet_after_scan"] = False
        if not isinstance(rule.get("keywords"), list):
            rule["keywords"] = []
        if not isinstance(rule.get("preferred_keywords"), list):
            rule["preferred_keywords"] = []
        if not isinstance(rule.get("required_conditions"), list):
            rule["required_conditions"] = []
        if not isinstance(rule.get("tech_conditions"), list):
            rule["tech_conditions"] = []
        rule["ai_selection_prompt"] = str(rule.get("ai_selection_prompt") or "")
        rule["original_requirement"] = str(rule.get("original_requirement") or "")
    return upgraded


def validate_for_activate(payload: dict[str, Any]) -> list[dict[str, str]]:
    """Return activation issues. severity=error blocks activation."""
    normalized = normalize_job_payload(payload)
    rules = _rules_map(normalized)
    issues: list[dict[str, str]] = []

    named_rules = {
        str(name): rule
        for name, rule in rules.items()
        if name != "default" and isinstance(rule, dict) and str(name).strip()
    }
    if not named_rules:
        issues.append(
            _issue_dict(
                severity="error",
                code="no_jobs",
                message="草稿中没有任何可启用的岗位",
                suggestion="至少新建一个岗位并填写基本条件。",
            )
        )

    total_quota = 0
    for name, rule in named_rules.items():
        try:
            quota = int(rule.get("daily_greet_quota") or 0)
        except (TypeError, ValueError):
            quota = -1
        if quota < 0:
            issues.append(
                _issue_dict(
                    severity="error",
                    code="quota_invalid",
                    message=f"岗位「{name}」的当日额度无效",
                    job_name=name,
                    suggestion="请填写 0 或正整数。",
                )
            )
        else:
            total_quota += quota
        greeting = str(rule.get("greeting_message") or "").strip()
        greeting_2 = str(rule.get("greeting_message_2") or "").strip()
        if not greeting:
            issues.append(
                _issue_dict(
                    severity="error",
                    code="greeting_empty",
                    message=f"岗位「{name}」缺少第 1 条招呼正文",
                    job_name=name,
                    suggestion="填写首次打招呼正文。",
                )
            )
        if greeting_2 and greeting_2 == greeting:
            issues.append(
                _issue_dict(
                    severity="warning",
                    code="greeting_duplicate",
                    message=f"岗位「{name}」两条招呼正文完全相同",
                    job_name=name,
                    suggestion="如需连发两条，建议内容有区分；否则可清空第 2 条。",
                )
            )
        for item in diagnose_job_config(name, rule):
            issues.append(
                _issue_dict(
                    severity=str(item.severity),
                    code=str(item.title),
                    message=f"{item.title}：{item.detail}",
                    job_name=name,
                    suggestion=str(item.suggestion or ""),
                )
            )

    if total_quota > DAILY_GREET_GLOBAL_LIMIT:
        issues.append(
            _issue_dict(
                severity="error",
                code="quota_over_global",
                message=(
                    f"各岗位当日额度合计 {total_quota}，"
                    f"超过全站上限 {DAILY_GREET_GLOBAL_LIMIT}"
                ),
                suggestion="下调一个或多个岗位的 daily_greet_quota。",
            )
        )
    return issues


def _has_errors(issues: list[dict[str, str]]) -> bool:
    return any(str(item.get("severity") or "") == "error" for item in issues)


def _has_warnings(issues: list[dict[str, str]]) -> bool:
    return any(str(item.get("severity") or "") == "warning" for item in issues)


def save_draft(
    payload: dict[str, Any],
    *,
    draft_path: str | Path,
    active_path: str | Path | None = None,
) -> dict[str, Any]:
    """Normalize and persist the editable draft. Does not touch active config."""
    del active_path  # reserved for future conflict checks
    draft = Path(draft_path)
    try:
        normalized = normalize_job_payload(payload)
        save_job_config_snapshot(
            normalized,
            draft,
            backup_path=Path(str(draft) + ".bak"),
        )
    except (TypeError, ValueError, OSError) as exc:
        return {"ok": False, "error": str(exc), "issues": []}
    issues = validate_for_activate(normalized)
    return {
        "ok": True,
        "draft": normalized,
        "issues": issues,
        "digest": _canonical_digest(normalized),
    }


def activate_draft(
    *,
    draft_path: str | Path,
    active_path: str | Path,
    confirm_warnings: bool = False,
) -> dict[str, Any]:
    """Promote the draft to the active job config after validation."""
    draft = Path(draft_path)
    active = Path(active_path)
    if not draft.exists():
        return {
            "ok": False,
            "error": "没有可启用的草稿",
            "issues": [],
            "needs_warning_confirmation": False,
        }
    try:
        payload = load_job_config_snapshot(draft, backup_path=Path(str(draft) + ".bak"))
        normalized = normalize_job_payload(payload)
        issues = validate_for_activate(normalized)
        if _has_errors(issues):
            return {
                "ok": False,
                "error": "草稿存在致命配置错误，无法启用",
                "issues": issues,
                "needs_warning_confirmation": False,
            }
        if _has_warnings(issues) and not confirm_warnings:
            return {
                "ok": False,
                "error": "草稿存在警告，需确认后才能启用",
                "issues": issues,
                "needs_warning_confirmation": True,
            }
        save_job_config_snapshot(
            normalized,
            active,
            backup_path=Path(str(active) + ".bak"),
        )
        # Keep draft aligned with what was activated.
        save_job_config_snapshot(
            normalized,
            draft,
            backup_path=Path(str(draft) + ".bak"),
        )
    except (TypeError, ValueError, OSError) as exc:
        return {
            "ok": False,
            "error": str(exc),
            "issues": [],
            "needs_warning_confirmation": False,
        }
    return {
        "ok": True,
        "active": normalized,
        "issues": issues,
        "needs_warning_confirmation": False,
        "digest": _canonical_digest(normalized),
    }


def reset_draft_from_active(
    *,
    draft_path: str | Path,
    active_path: str | Path,
) -> dict[str, Any]:
    """Overwrite draft with the currently active configuration."""
    active = Path(active_path)
    draft = Path(draft_path)
    if not active.exists():
        return {"ok": False, "error": "当前没有已启用配置可恢复"}
    try:
        payload = load_job_config_snapshot(
            active,
            backup_path=Path(str(active) + ".bak"),
        )
        normalized = normalize_job_payload(payload)
        save_job_config_snapshot(
            normalized,
            draft,
            backup_path=Path(str(draft) + ".bak"),
        )
    except (TypeError, ValueError, OSError) as exc:
        return {"ok": False, "error": str(exc)}
    return {
        "ok": True,
        "draft": normalized,
        "digest": _canonical_digest(normalized),
        "issues": validate_for_activate(normalized),
    }


def load_config_view(
    *,
    active_path: str | Path,
    draft_path: str | Path,
) -> dict[str, Any]:
    """Return active config, draft config, dirty flag and activation issues."""
    active = Path(active_path)
    draft = Path(draft_path)
    active_payload: dict[str, Any] = {}
    if active.exists():
        active_payload = normalize_job_payload(
            load_job_config_snapshot(active, backup_path=Path(str(active) + ".bak"))
        )
    if draft.exists():
        draft_payload = normalize_job_payload(
            load_job_config_snapshot(draft, backup_path=Path(str(draft) + ".bak"))
        )
    elif active_payload:
        draft_payload = copy.deepcopy(active_payload)
    else:
        draft_payload = normalize_job_payload(
            {"schema_version": JOB_CONFIG_SCHEMA_VERSION, "job_requirements": {}}
        )
    active_digest = _canonical_digest(active_payload) if active_payload else ""
    draft_digest = _canonical_digest(draft_payload)
    dirty = bool(active_payload) and active_digest != draft_digest
    if not active_payload and _rules_map(draft_payload):
        dirty = True
    issues = validate_for_activate(draft_payload)
    return {
        "active": active_payload,
        "draft": draft_payload,
        "dirty": dirty,
        "issues": issues,
        "active_digest": active_digest,
        "draft_digest": draft_digest,
        "has_active": bool(active_payload and _rules_map(active_payload)),
        "global_quota_limit": DAILY_GREET_GLOBAL_LIMIT,
        "default_greeting_message": DEFAULT_GREETING_MESSAGE,
        "default_greeting_message_2": DEFAULT_GREETING_MESSAGE_2,
    }
