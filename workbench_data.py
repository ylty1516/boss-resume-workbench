"""Read-only JSON projections for the WebUI workbench."""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from candidate_workflow import derive_candidate_decision
from contact_queue import load_contact_queue
from data_schema import job_identity_token
from job_config_store import load_job_config_snapshot
from storage import read_candidates_snapshot
from workbench_job_config import load_config_view, normalize_job_payload


def candidate_public_id(candidate: dict[str, Any]) -> str:
    """Return a stable opaque identifier without exposing the internal tuple."""
    geek_id = str(candidate.get("geek_id") or "").strip()
    job_token = job_identity_token(
        candidate.get("job_uuid"),
        candidate.get("job_name"),
    )
    return hashlib.sha256(f"{geek_id}\0{job_token}".encode("utf-8")).hexdigest()


def _job_summary(name: str, rule: dict[str, Any], *, runnable: bool) -> dict[str, Any]:
    return {
        "name": str(name),
        "job_uuid": str(rule.get("job_uuid") or ""),
        "runnable": bool(runnable and str(name).strip()),
        "education": str(rule.get("edu") or "不限"),
        "min_experience": rule.get("min_exp", ""),
        "location": str(rule.get("work_location") or ""),
        "keyword_count": len(rule.get("keywords") or []),
        "required_condition_count": len(rule.get("required_conditions") or []),
        "daily_greet_quota": int(rule.get("daily_greet_quota") or 0),
        "has_greeting_message": bool(str(rule.get("greeting_message") or "").strip()),
    }


def list_jobs(
    config_path: str | Path,
    draft_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return enabled jobs as runnable summaries.

    Draft-only jobs never appear here; callers that need draft state should use
    ``get_job_config_view``.
    """
    path = Path(config_path)
    if not path.exists():
        return []
    payload = normalize_job_payload(
        load_job_config_snapshot(path, backup_path=Path(str(path) + ".bak"))
    )
    rules = payload.get("job_requirements") or payload.get("jobs") or {}
    dirty = False
    if draft_path is not None:
        view = load_config_view(active_path=path, draft_path=draft_path)
        dirty = bool(view.get("dirty"))
    jobs: list[dict[str, Any]] = []
    for name, rule in rules.items():
        if name == "default" or not isinstance(rule, dict):
            continue
        summary = _job_summary(str(name), rule, runnable=True)
        summary["has_draft_changes"] = dirty
        jobs.append(summary)
    return jobs


def get_job_config_view(
    active_path: str | Path,
    draft_path: str | Path,
) -> dict[str, Any]:
    """Return active/draft job config payloads for the workbench editor."""
    return load_config_view(active_path=active_path, draft_path=draft_path)


def _candidate_timestamp(candidate: dict[str, Any]) -> str:
    return str(
        candidate.get("last_evaluated_at")
        or candidate.get("first_seen_at")
        or candidate.get("batch_timestamp")
        or ""
    ).strip()


def _latest_batch_prefix(candidates: list[dict[str, Any]]) -> str:
    """Return YYYYMMDD_HH of the newest evaluated batch, if any."""
    latest = ""
    for candidate in candidates:
        stamp = _candidate_timestamp(candidate)
        if stamp and stamp > latest:
            latest = stamp
    # Group by day+hour so one scan window stays together even if seconds differ.
    return latest[:11] if len(latest) >= 11 else latest


def _candidate_dto(candidate: dict[str, Any]) -> dict[str, Any]:
    decision = derive_candidate_decision(candidate)
    stamp = _candidate_timestamp(candidate)
    return {
        "candidate_id": candidate_public_id(candidate),
        "name": str(candidate.get("name") or "未命名候选人"),
        "job_name": str(candidate.get("job_name") or ""),
        "score": _safe_int(candidate.get("match_score")),
        "recommend_level": str(candidate.get("recommend_level") or ""),
        "education": str(
            candidate.get("education")
            or candidate.get("edu")
            or candidate.get("degree")
            or ""
        ),
        "experience": candidate.get(
            "experience_years", candidate.get("work_years", "")
        ),
        "salary": str(
            candidate.get("expected_salary")
            or candidate.get("salary")
            or ""
        ),
        "qualification_status": str(
            candidate.get("qualification_status") or "qualified"
        ),
        "review_status": decision.review_status,
        "communication_status": decision.communication_status,
        "greeted": bool(candidate.get("greet_sent")),
        "blacklisted": bool(candidate.get("blacklisted")),
        "has_resume": bool(candidate.get("resume_file")),
        "last_evaluated_at": stamp,
        "first_seen_at": str(
            candidate.get("first_seen_at")
            or candidate.get("batch_timestamp")
            or ""
        ),
    }


def list_candidates(
    candidate_path: str | Path,
    job_name: str = "",
    *,
    scope: str = "latest",
) -> list[dict[str, Any]]:
    """Return sanitized candidates.

    scope:
      - latest: only the newest scan batch (default; avoids mixing old people)
      - all: full historical candidate library
    """
    candidates = read_candidates_snapshot(str(candidate_path))
    clean_job = str(job_name or "").strip()
    if clean_job:
        candidates = [
            candidate
            for candidate in candidates
            if str(candidate.get("job_name") or "").strip() == clean_job
        ]

    clean_scope = str(scope or "latest").strip().lower()
    if clean_scope not in {"latest", "all"}:
        clean_scope = "latest"
    if clean_scope == "latest" and candidates:
        prefix = _latest_batch_prefix(candidates)
        if prefix:
            candidates = [
                candidate
                for candidate in candidates
                if _candidate_timestamp(candidate).startswith(prefix)
            ]
        # Latest batch should emphasize actionable people; keep greeted/history
        # only when they belong to this same newest batch.
        candidates = [
            candidate
            for candidate in candidates
            if _safe_int(candidate.get("match_score")) > 0
            or bool(candidate.get("greet_sent"))
            or bool(candidate.get("greet_confirmation_pending"))
        ]

    return sorted(
        (_candidate_dto(candidate) for candidate in candidates),
        key=lambda item: (-item["score"], item["name"], item["candidate_id"]),
    )


def list_contact_queue(
    candidate_path: str | Path,
    queue_path: str | Path,
) -> list[dict[str, Any]]:
    """Return active queue items bound to the latest candidate records."""
    candidates = read_candidates_snapshot(str(candidate_path))
    items = load_contact_queue(candidates, queue_path)
    result: list[dict[str, Any]] = []
    for item in items:
        candidate = item.get("candidate") or {}
        result.append({
            "queue_id": str(item.get("queue_id") or ""),
            "candidate_id": candidate_public_id(candidate),
            "name": str(candidate.get("name") or "未命名候选人"),
            "job_name": str(candidate.get("job_name") or ""),
            "status": str(item.get("status") or "待发送"),
            "message_summary": str(item.get("message") or "")[:80],
            "attempts": _safe_int(item.get("attempts")),
            "updated_at": str(item.get("updated_at") or ""),
        })
    return result


def build_stats(candidates: list[dict[str, Any]]) -> dict[str, int]:
    """Build the four first-page counters from candidate records."""
    return {
        "candidate_count": len(candidates),
        "passed_count": sum(
            1 for candidate in candidates
            if _safe_int(candidate.get("match_score")) >= 55
        ),
        "greeted_count": sum(
            1 for candidate in candidates if candidate.get("greet_sent")
        ),
        "resume_count": sum(
            1 for candidate in candidates if candidate.get("resume_file")
        ),
    }


def read_stats(candidate_path: str | Path) -> dict[str, int]:
    """Read candidates and return the home-page counters."""
    return build_stats(read_candidates_snapshot(str(candidate_path)))


def _safe_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0
