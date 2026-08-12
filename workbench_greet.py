"""Quota accounting and greet-candidate pools for the workbench."""
from __future__ import annotations

import copy
import re
from datetime import datetime
from typing import Any, Callable

from candidate_workflow import (
    candidate_can_manual_approve_contact,
    candidate_greet_skip_reason,
    candidate_has_manual_contact_approval,
)
from constants import (
    DAILY_GREET_GLOBAL_LIMIT,
    DEFAULT_GREETING_MESSAGE,
    SCORE_THRESHOLD_PASS,
    SCORE_THRESHOLD_RECOMMEND,
)
from storage import mark_candidate_greeted, mark_candidate_greeting_pending
from workbench_data import candidate_public_id
from workbench_job_config import normalize_job_payload

_REMAINING_PATTERNS = (
    re.compile(r"今日剩余\s*(\d+)\s*次"),
    re.compile(r"今日免费[^\d]{0,8}剩余\s*(\d+)\s*次"),
    re.compile(r"免费沟通剩余\s*(\d+)\s*次"),
    re.compile(r"剩余\s*(\d+)\s*次(?:免费)?沟通"),
)
_EXHAUSTED_MARKERS = (
    "次数已用完",
    "沟通次数已达上限",
    "联系次数已达上限",
    "今日沟通次数已达上限",
    "免费次数已用完",
    "次数不足",
)


def _today_prefix(now: datetime | None = None) -> str:
    current = now or datetime.now()
    return current.strftime("%Y%m%d")


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _rules_map(job_config: dict[str, Any] | None) -> dict[str, Any]:
    payload = normalize_job_payload(job_config or {})
    rules = payload.get("job_requirements") or payload.get("jobs") or {}
    return rules if isinstance(rules, dict) else {}


def _job_rule(job_config: dict[str, Any] | None, job_name: str) -> dict[str, Any]:
    rules = _rules_map(job_config)
    rule = rules.get(str(job_name or "").strip())
    return rule if isinstance(rule, dict) else {}


def _is_success_today(candidate: dict[str, Any], today: str) -> bool:
    if not candidate.get("greet_sent"):
        return False
    stamp = str(
        candidate.get("greet_sent_at")
        or candidate.get("updated_at")
        or candidate.get("last_evaluated")
        or ""
    )
    compact = (
        stamp.replace("-", "")
        .replace(":", "")
        .replace("T", "")
        .replace(" ", "")
    )
    return compact.startswith(today)


def count_local_success_today(
    candidates: list[dict[str, Any]],
    *,
    job_name: str = "",
    now: datetime | None = None,
) -> int:
    """Count candidates with confirmed greet success for the local calendar day."""
    today = _today_prefix(now)
    clean_job = str(job_name or "").strip()
    total = 0
    for candidate in candidates:
        if clean_job and str(candidate.get("job_name") or "").strip() != clean_job:
            continue
        if _is_success_today(candidate, today):
            total += 1
    return total


def get_quota_snapshot(
    job_name: str,
    *,
    candidates: list[dict[str, Any]],
    job_config: dict[str, Any] | None = None,
    boss_remaining: int | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Return the strictest remaining quota for one job."""
    clean_job = str(job_name or "").strip()
    rule = _job_rule(job_config, clean_job)
    # None / missing means "not configured" → fall back to global daily limit.
    # Explicit 0 still means this job is disabled for greeting.
    if "daily_greet_quota" not in rule or rule.get("daily_greet_quota") in (None, ""):
        job_quota = DAILY_GREET_GLOBAL_LIMIT
        job_quota_configured = False
    else:
        job_quota = max(0, _as_int(rule.get("daily_greet_quota"), 0))
        job_quota_configured = True
    job_success_today = count_local_success_today(
        candidates, job_name=clean_job, now=now
    )
    local_success_today = count_local_success_today(candidates, now=now)
    job_remaining = max(0, job_quota - job_success_today)
    global_remaining = max(0, DAILY_GREET_GLOBAL_LIMIT - local_success_today)

    boss_value: int | None
    if boss_remaining is None:
        boss_value = None
    else:
        boss_value = max(0, _as_int(boss_remaining, 0))

    if boss_value is None:
        # Batch remains blocked without BOSS remaining; single-person flow can
        # still proceed via local/global remaining.
        effective = min(job_remaining, global_remaining)
        batch_allowed = False
        block_reason = "无法可靠读取 BOSS 当日剩余次数，禁止批量发送"
        if job_quota_configured and job_quota <= 0:
            effective = 0
            block_reason = "当前岗位当日额度为 0"
        elif job_remaining <= 0:
            effective = 0
            block_reason = "当前岗位当日额度已用完"
        elif global_remaining <= 0:
            effective = 0
            block_reason = f"全站当日上限 {DAILY_GREET_GLOBAL_LIMIT} 次已用完"
    else:
        effective = min(job_remaining, global_remaining, boss_value)
        batch_allowed = effective > 0
        block_reason = ""
        if job_quota_configured and job_quota <= 0:
            batch_allowed = False
            block_reason = "当前岗位当日额度为 0"
            effective = 0
        elif job_remaining <= 0:
            batch_allowed = False
            block_reason = "当前岗位当日额度已用完"
        elif global_remaining <= 0:
            batch_allowed = False
            block_reason = f"全站当日上限 {DAILY_GREET_GLOBAL_LIMIT} 次已用完"
        elif boss_value <= 0:
            batch_allowed = False
            block_reason = "BOSS 当日沟通次数已用完"

    return {
        "job_name": clean_job,
        "job_quota": job_quota,
        "job_quota_configured": job_quota_configured,
        "job_success_today": job_success_today,
        "job_remaining": job_remaining,
        "local_success_today": local_success_today,
        "global_limit": DAILY_GREET_GLOBAL_LIMIT,
        "global_remaining": global_remaining,
        "boss_remaining": boss_value,
        "effective_remaining": effective,
        "batch_allowed": batch_allowed,
        "block_reason": block_reason,
        "greeting_message": str(
            rule.get("greeting_message") or DEFAULT_GREETING_MESSAGE
        ).strip()
        or DEFAULT_GREETING_MESSAGE,
        "greeting_message_2": str(rule.get("greeting_message_2") or "").strip(),
    }


def _candidate_pool_item(candidate: dict[str, Any]) -> dict[str, Any]:
    score = _as_int(candidate.get("match_score"), 0)
    return {
        "candidate_id": candidate_public_id(candidate),
        "geek_id": str(candidate.get("geek_id") or ""),
        "name": str(candidate.get("name") or "未命名候选人"),
        "job_name": str(candidate.get("job_name") or ""),
        "score": score,
        "recommend_level": str(candidate.get("recommend_level") or ""),
        "skip_reason": candidate_greet_skip_reason(candidate),
        "approved": candidate_has_manual_contact_approval(candidate),
        "can_mark_suitable": candidate_can_manual_approve_contact(candidate),
    }


def list_greet_candidates(
    job_name: str,
    *,
    candidates: list[dict[str, Any]],
    job_config: dict[str, Any] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Split one job's candidates into auto / pending / approved-pending pools."""
    del job_config  # reserved for future job-specific filters
    clean_job = str(job_name or "").strip()
    auto: list[dict[str, Any]] = []
    pending: list[dict[str, Any]] = []
    approved_pending: list[dict[str, Any]] = []

    for candidate in candidates:
        if clean_job and str(candidate.get("job_name") or "").strip() != clean_job:
            continue
        if not candidate.get("geek_id"):
            continue
        if candidate.get("greet_sent") or candidate.get("blacklisted"):
            continue
        if candidate.get("greet_confirmation_pending"):
            continue
        if str(candidate.get("qualification_status") or "qualified") == "rejected":
            continue

        score = _as_int(candidate.get("match_score"), -1)
        if score < SCORE_THRESHOLD_PASS:
            continue

        item = _candidate_pool_item(candidate)
        if score >= SCORE_THRESHOLD_RECOMMEND:
            if not item["skip_reason"]:
                auto.append(item)
            continue

        # 55-64
        if candidate_has_manual_contact_approval(candidate):
            # approved pending should be sendable; skip_reason should be empty after approval
            if not candidate_greet_skip_reason(candidate):
                approved_pending.append(item)
            else:
                # still show under pending if residual blockers remain
                pending.append(item)
        else:
            pending.append(item)

    auto.sort(key=lambda item: (-item["score"], item["name"], item["candidate_id"]))
    pending.sort(key=lambda item: (-item["score"], item["name"], item["candidate_id"]))
    approved_pending.sort(
        key=lambda item: (-item["score"], item["name"], item["candidate_id"])
    )
    return {
        "auto": auto,
        "pending": pending,
        "approved_pending": approved_pending,
    }


def mark_candidate_suitable(
    candidates: list[dict[str, Any]],
    *,
    geek_id: str = "",
    candidate_id: str = "",
    job_name: str = "",
    now: datetime | None = None,
) -> dict[str, Any]:
    """Mark one 55-64 candidate as suitable for first contact."""
    clean_job = str(job_name or "").strip()
    clean_geek = str(geek_id or "").strip()
    clean_id = str(candidate_id or "").strip()
    target: dict[str, Any] | None = None
    for candidate in candidates:
        if clean_job and str(candidate.get("job_name") or "").strip() != clean_job:
            continue
        if clean_geek and str(candidate.get("geek_id") or "").strip() != clean_geek:
            continue
        if clean_id and candidate_public_id(candidate) != clean_id:
            continue
        if clean_geek or clean_id:
            target = candidate
            break
    if target is None:
        return {"ok": False, "error": "未找到候选人"}

    score = _as_int(target.get("match_score"), -1)
    if score < SCORE_THRESHOLD_PASS or score >= SCORE_THRESHOLD_RECOMMEND:
        return {
            "ok": False,
            "error": "只有 55–64 分的待确认候选人才需要人工标记合适",
        }
    if not candidate_can_manual_approve_contact(target):
        reason = candidate_greet_skip_reason(target) or "当前状态不允许标记合适"
        return {"ok": False, "error": reason}

    stamp = (now or datetime.now()).isoformat(timespec="seconds")
    target["contact_approved_at"] = stamp
    target["contact_approval_reason"] = "webui_mark_suitable"
    if not str(target.get("feedback_status") or "").strip():
        target["feedback_status"] = "合适"
    return {
        "ok": True,
        "candidate_id": candidate_public_id(target),
        "geek_id": str(target.get("geek_id") or ""),
        "name": str(target.get("name") or ""),
    }


def select_sendable_candidates(
    job_name: str,
    *,
    candidates: list[dict[str, Any]],
    job_config: dict[str, Any] | None = None,
    boss_remaining: int | None = None,
    limit: int | None = None,
    candidate_ids: list[str] | None = None,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Select auto + approved pending candidates under the effective remaining quota."""
    quota = get_quota_snapshot(
        job_name,
        candidates=candidates,
        job_config=job_config,
        boss_remaining=boss_remaining,
        now=now,
    )
    remaining = int(quota.get("effective_remaining") or 0)
    if limit is not None:
        remaining = min(remaining, max(0, int(limit)))
    if remaining <= 0:
        return []

    wanted = {
        str(item).strip()
        for item in (candidate_ids or [])
        if str(item).strip()
    }
    if wanted:
        # Explicit single/multi selection from results page: allow any non-blocked
        # candidate of this job, not only auto/approved pools.
        selected: list[dict[str, Any]] = []
        for candidate in candidates:
            if clean_job_mismatch(job_name, candidate):
                continue
            public_id = candidate_public_id(candidate)
            if public_id not in wanted:
                continue
            if candidate.get("greet_sent") or candidate.get("blacklisted"):
                continue
            if candidate.get("greet_confirmation_pending"):
                continue
            reason = candidate_greet_skip_reason(candidate)
            # 55-64 without approval still blocked unless already approved.
            score = _as_int(candidate.get("match_score"), -1)
            if score < SCORE_THRESHOLD_PASS:
                continue
            if SCORE_THRESHOLD_PASS <= score < SCORE_THRESHOLD_RECOMMEND:
                if not candidate_has_manual_contact_approval(candidate):
                    continue
            elif reason:
                # For >=65, skip only hard blockers already expressed by skip reason.
                continue
            selected.append(_candidate_pool_item(candidate))
        selected.sort(
            key=lambda item: (-item["score"], item["name"], item["candidate_id"])
        )
        return selected[:remaining]

    pools = list_greet_candidates(
        job_name,
        candidates=candidates,
        job_config=job_config,
    )
    ordered = list(pools["auto"]) + list(pools["approved_pending"])
    # re-sort overall by score desc to prefer higher score across pools
    ordered.sort(key=lambda item: (-item["score"], item["name"], item["candidate_id"]))
    return ordered[:remaining]


def clean_job_mismatch(job_name: str, candidate: dict[str, Any]) -> bool:
    clean_job = str(job_name or "").strip()
    if not clean_job:
        return False
    return str(candidate.get("job_name") or "").strip() != clean_job


def _find_candidate(
    candidates: list[dict[str, Any]],
    *,
    geek_id: str = "",
    candidate_id: str = "",
    job_name: str = "",
) -> dict[str, Any] | None:
    clean_job = str(job_name or "").strip()
    clean_geek = str(geek_id or "").strip()
    clean_id = str(candidate_id or "").strip()
    for candidate in candidates:
        if clean_job and str(candidate.get("job_name") or "").strip() != clean_job:
            continue
        if clean_geek and str(candidate.get("geek_id") or "").strip() != clean_geek:
            continue
        if clean_id and candidate_public_id(candidate) != clean_id:
            continue
        if clean_geek or clean_id:
            return candidate
    return None


def parse_boss_remaining_text(text: str) -> int | None:
    """Parse BOSS remaining daily chat quota from visible page text."""
    raw = str(text or "")
    if not raw.strip():
        return None
    if any(marker in raw for marker in _EXHAUSTED_MARKERS):
        return 0
    for pattern in _REMAINING_PATTERNS:
        match = pattern.search(raw)
        if match:
            try:
                return max(0, int(match.group(1)))
            except (TypeError, ValueError):
                return None
    return None


def read_boss_remaining_from_page(page: Any) -> int | None:
    """Best-effort read of BOSS remaining quota from the current browser page."""
    if page is None:
        return None
    script = r"""
        return (function(){
          function vis(el){
            if(!el) return false;
            var n=el;
            while(n && n.nodeType===1){
              var s=getComputedStyle(n);
              if(s.display==="none"||s.visibility==="hidden"||s.opacity==="0") return false;
              n=n.parentElement;
            }
            var r=el.getBoundingClientRect();
            return r.width>=4 && r.height>=4;
          }
          var text="", tw=document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, null), nd;
          while(nd=tw.nextNode()){
            if(nd.parentElement && vis(nd.parentElement)){
              text += "\n" + (nd.textContent || "");
            }
          }
          return text;
        })();
    """
    texts: list[str] = []
    try:
        from bossmaster import get_iframe

        iframe = get_iframe(page)
    except Exception:
        iframe = None
    targets = [item for item in (iframe, page) if item is not None]
    for target in targets:
        try:
            raw = target.run_js(script)
        except Exception:
            continue
        text = str(raw or "")
        parsed = parse_boss_remaining_text(text)
        if parsed is not None:
            return parsed
        if text.strip():
            texts.append(text)
    for text in texts:
        parsed = parse_boss_remaining_text(text)
        if parsed is not None:
            return parsed
    return None


def prepare_greet_context(candidate: dict[str, Any], message: str) -> dict[str, Any]:
    """Return a deep-copied greet_context with custom greeting text injected."""
    context = copy.deepcopy(candidate.get("greet_context") or {})
    chat_start = context.get("chat_start")
    if not isinstance(chat_start, dict):
        chat_start = {}
        context["chat_start"] = chat_start
    chat_start["greet"] = str(message or "").strip()
    if "customGreetingGuide" not in chat_start:
        chat_start["customGreetingGuide"] = "-1"
    return context


def build_greeting_sender(
    page: Any,
    *,
    stop_event: Any | None = None,
    dispatcher: Callable[..., tuple[bool | None, str, str]] | None = None,
    followup_sender: Callable[..., tuple[bool | None, str]] | None = None,
) -> Callable[[dict[str, Any], str], tuple[bool | None, str]]:
    """Build a sender for first greet + optional second chat message."""

    def _default_dispatcher(active_page, candidate, **kwargs):
        from bossmaster import _dispatch_greeting

        return _dispatch_greeting(active_page, candidate, **kwargs)

    def _default_followup(active_page, candidate, message: str) -> tuple[bool | None, str]:
        """Send the second message in an already-open chat session."""
        from bossmaster import load_selectors
        from chat_message_sender import ChatPageError, send_current_chat_message

        expected_name = str(candidate.get("name") or "").strip()
        if not expected_name:
            return False, "缺少候选人姓名，无法发送第 2 条消息"
        selector_config = load_selectors()
        selectors = dict(selector_config.get("chat_message") or {})
        captcha_config = selector_config.get("captcha_detection") or {}
        selectors["risk_css_selectors"] = list(captcha_config.get("css_selectors") or [])
        selectors["risk_keywords"] = list(captcha_config.get("keywords") or [])
        try:
            result = send_current_chat_message(
                active_page,
                expected_name,
                message,
                selectors,
                poll_attempts=8,
                poll_interval=0.5,
            )
        except ChatPageError as exc:
            return False, f"第 2 条发送前检查失败：{exc}"
        status = str(getattr(result, "status", "") or "")
        verification = str(getattr(result, "verification", "") or "")
        error = str(getattr(result, "error", "") or "")
        if status == "sent":
            return True, verification or "第 2 条发送成功"
        if status == "pending_verification":
            return None, error or verification or "第 2 条发送结果待核实"
        return False, error or verification or "第 2 条发送失败"

    active_dispatcher = dispatcher or _default_dispatcher
    active_followup = followup_sender or _default_followup
    state = {"first_done_for": ""}

    def sender(candidate: dict[str, Any], message: str) -> tuple[bool | None, str]:
        if page is None:
            return False, "专用浏览器未连接"
        geek_id = str(candidate.get("geek_id") or "").strip()
        # First message for this person: open contact / first greet.
        # Subsequent message for same person: chat follow-up text.
        if state["first_done_for"] and state["first_done_for"] == geek_id:
            return active_followup(page, candidate, message)

        working = dict(candidate)
        context = prepare_greet_context(working, message)
        chat_start = (context or {}).get("chat_start") or {}
        if chat_start.get("jid") and chat_start.get("securityId"):
            working["greet_context"] = context
        success, detail, _method = active_dispatcher(
            page,
            working,
            stop_event=stop_event,
            method_prefix="workbench",
        )
        if success is True and geek_id:
            state["first_done_for"] = geek_id
        return success, detail

    return sender


def dry_run_greet(
    job_name: str,
    *,
    candidates: list[dict[str, Any]],
    job_config: dict[str, Any] | None = None,
    boss_remaining: int | None = None,
    limit: int | None = None,
    candidate_ids: list[str] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Build a send plan without mutating candidates or contacting BOSS."""
    quota = get_quota_snapshot(
        job_name,
        candidates=candidates,
        job_config=job_config,
        boss_remaining=boss_remaining,
        now=now,
    )
    # Single-person greet from results page: allow even when boss remaining is
    # unknown, but still require local/job quota room.
    selected_ids = [str(x).strip() for x in (candidate_ids or []) if str(x).strip()]
    single_mode = len(selected_ids) == 1
    effective = int(quota.get("effective_remaining") or 0)
    if not single_mode and not quota.get("batch_allowed"):
        return {
            "ok": False,
            "error": quota.get("block_reason") or "当前不允许批量发送",
            "count": 0,
            "items": [],
            "quota": quota,
            "greeting_message": quota.get("greeting_message") or DEFAULT_GREETING_MESSAGE,
            "greeting_message_2": quota.get("greeting_message_2") or "",
            "greeting_messages": [
                quota.get("greeting_message") or DEFAULT_GREETING_MESSAGE,
                *( [quota.get("greeting_message_2")] if quota.get("greeting_message_2") else [] ),
            ],
            "confirmation_phrase": "",
        }
    if single_mode and effective <= 0:
        return {
            "ok": False,
            "error": quota.get("block_reason") or "当前没有可用打招呼额度",
            "count": 0,
            "items": [],
            "quota": quota,
            "greeting_message": quota.get("greeting_message") or DEFAULT_GREETING_MESSAGE,
            "greeting_message_2": quota.get("greeting_message_2") or "",
            "greeting_messages": [
                quota.get("greeting_message") or DEFAULT_GREETING_MESSAGE,
                *( [quota.get("greeting_message_2")] if quota.get("greeting_message_2") else [] ),
            ],
            "confirmation_phrase": "",
        }
    # For single-person dry-run when BOSS remaining is unknown, reuse the local
    # effective remaining so selection is not hard-blocked by batch policy.
    selection_boss_remaining = boss_remaining
    if single_mode and boss_remaining is None:
        selection_boss_remaining = max(1, effective)
    items = select_sendable_candidates(
        job_name,
        candidates=candidates,
        job_config=job_config,
        boss_remaining=selection_boss_remaining,
        limit=1 if single_mode else limit,
        candidate_ids=selected_ids or None,
        now=now,
    )
    count = len(items)
    message_1 = str(quota.get("greeting_message") or DEFAULT_GREETING_MESSAGE).strip() or DEFAULT_GREETING_MESSAGE
    message_2 = str(quota.get("greeting_message_2") or "").strip()
    messages = [message_1] + ([message_2] if message_2 else [])
    return {
        "ok": count > 0,
        "error": "" if count > 0 else "没有可发送的达标候选人",
        "count": count,
        "items": items,
        "quota": quota,
        "greeting_message": message_1,
        "greeting_message_2": message_2,
        "greeting_messages": messages,
        "confirmation_phrase": f"确认发送{count}人" if count else "",
    }


def run_workbench_greet(
    job_name: str,
    *,
    candidates: list[dict[str, Any]],
    job_config: dict[str, Any] | None = None,
    boss_remaining: int | None = None,
    confirm_phrase: str = "",
    sender: Any | None = None,
    limit: int | None = None,
    candidate_ids: list[str] | None = None,
    progress_callback: Any | None = None,
    stop_event: Any | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Send greetings for one planned batch under strict fail-closed rules."""
    plan = dry_run_greet(
        job_name,
        candidates=candidates,
        job_config=job_config,
        boss_remaining=boss_remaining,
        limit=limit,
        candidate_ids=candidate_ids,
        now=now,
    )
    if not plan.get("ok"):
        return {
            "ok": False,
            "error": plan.get("error") or "dry-run 未通过",
            "sent": 0,
            "failed": 0,
            "pending": 0,
            "stopped_reason": "blocked",
            "plan": plan,
        }

    expected = str(plan.get("confirmation_phrase") or "")
    if str(confirm_phrase or "").strip() != expected:
        return {
            "ok": False,
            "error": f"确认短语不正确，请输入：{expected}",
            "sent": 0,
            "failed": 0,
            "pending": 0,
            "stopped_reason": "confirmation_mismatch",
            "plan": plan,
        }
    if sender is None:
        return {
            "ok": False,
            "error": "未配置发送器，拒绝真实发送",
            "sent": 0,
            "failed": 0,
            "pending": 0,
            "stopped_reason": "missing_sender",
            "plan": plan,
        }

    messages = [
        str(item).strip()
        for item in (plan.get("greeting_messages") or [])
        if str(item).strip()
    ]
    if not messages:
        messages = [str(plan.get("greeting_message") or DEFAULT_GREETING_MESSAGE).strip() or DEFAULT_GREETING_MESSAGE]
    sent = 0
    failed = 0
    pending = 0
    total = int(plan.get("count") or 0)
    for index, item in enumerate(plan.get("items") or [], start=1):
        if stop_event is not None and getattr(stop_event, "is_set", lambda: False)():
            return {
                "ok": False,
                "error": "任务已停止",
                "sent": sent,
                "failed": failed,
                "pending": pending,
                "stopped_reason": "stopped",
                "plan": plan,
            }
        candidate = _find_candidate(
            candidates,
            geek_id=str(item.get("geek_id") or ""),
            candidate_id=str(item.get("candidate_id") or ""),
            job_name=job_name,
        )
        if candidate is None:
            failed += 1
            continue
        if progress_callback is not None:
            progress_callback(
                int((index - 1) * 100 / max(1, total)),
                f"准备发送 {candidate.get('name') or candidate.get('geek_id')}",
            )

        person_ok = True
        sent_messages: list[str] = []
        for msg_index, message in enumerate(messages, start=1):
            if progress_callback is not None:
                progress_callback(
                    int((index - 1) * 100 / max(1, total)),
                    f"发送 {candidate.get('name') or candidate.get('geek_id')} 第{msg_index}/{len(messages)}条",
                )
            success, detail = sender(candidate, message)
            if success is True:
                sent_messages.append(message)
                candidate["last_greeting_message"] = message
                candidate["last_greeting_messages"] = list(sent_messages)
                continue
            if success is None:
                mark_candidate_greeting_pending(
                    candidate,
                    str(detail or f"第{msg_index}条发送结果待核实"),
                )
                pending += 1
                person_ok = False
                if progress_callback is not None:
                    progress_callback(
                        int(index * 100 / max(1, total)),
                        f"发送结果待核实：{candidate.get('name') or candidate.get('geek_id')}（第{msg_index}条）",
                    )
                return {
                    "ok": False,
                    "error": str(detail or f"第{msg_index}条发送结果待核实"),
                    "sent": sent,
                    "failed": failed,
                    "pending": pending,
                    "stopped_reason": "pending_verification",
                    "plan": plan,
                }
            # explicit failure
            person_ok = False
            failed += 1
            if "上限" in str(detail or "") or "次数" in str(detail or ""):
                return {
                    "ok": False,
                    "error": str(detail or "沟通次数已达上限"),
                    "sent": sent,
                    "failed": failed,
                    "pending": pending,
                    "stopped_reason": "quota_exhausted",
                    "plan": plan,
                }
            if progress_callback is not None:
                progress_callback(
                    int(index * 100 / max(1, total)),
                    f"发送失败：{candidate.get('name') or candidate.get('geek_id')}（第{msg_index}条）",
                )
            break

        if person_ok and sent_messages:
            mark_candidate_greeted(candidate, method="workbench_custom_greet")
            candidate["last_greeting_message"] = sent_messages[-1]
            candidate["last_greeting_messages"] = list(sent_messages)
            sent += 1
            if progress_callback is not None:
                progress_callback(
                    int(index * 100 / max(1, total)),
                    f"已发送 {candidate.get('name') or candidate.get('geek_id')}（{len(sent_messages)}条）",
                )

    ok = failed == 0 and pending == 0 and sent == total and total > 0
    if progress_callback is not None:
        progress_callback(100, f"打招呼完成：成功 {sent}，失败 {failed}，待核实 {pending}")
    return {
        "ok": ok,
        "error": "" if ok else f"打招呼未全部成功：成功 {sent}，失败 {failed}，待核实 {pending}",
        "sent": sent,
        "failed": failed,
        "pending": pending,
        "stopped_reason": "" if ok else "partial_failure",
        "plan": plan,
    }
