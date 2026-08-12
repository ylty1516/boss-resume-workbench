"""Quota and greet-candidate pool helpers for the workbench."""
from __future__ import annotations

from datetime import datetime

import workbench_greet as wg
from constants import (
    DAILY_GREET_GLOBAL_LIMIT,
    DEFAULT_GREETING_MESSAGE,
    SCORE_THRESHOLD_PASS,
    SCORE_THRESHOLD_RECOMMEND,
)


def _candidate(**updates):
    value = {
        "geek_id": "g1",
        "name": "甲",
        "job_name": "小学英语老师",
        "match_score": 70,
        "recommend_level": "推荐",
        "qualification_status": "qualified",
        "followup_status": "未沟通",
        "greet_sent": False,
        "blacklisted": False,
    }
    value.update(updates)
    return value


def _jobs():
    return {
        "schema_version": 2,
        "job_requirements": {
            "小学英语老师": {
                "daily_greet_quota": 5,
                "greeting_message": DEFAULT_GREETING_MESSAGE,
            },
            "托教老师": {
                "daily_greet_quota": 10,
                "greeting_message": DEFAULT_GREETING_MESSAGE,
            },
        },
    }


def test_quota_snapshot_takes_strictest_limit():
    today = datetime.now().strftime("%Y%m%d")
    candidates = [
        _candidate(geek_id="a", greet_sent=True, greet_sent_at=f"{today}_100000"),
        _candidate(geek_id="b", greet_sent=True, greet_sent_at=f"{today}_110000"),
        _candidate(
            geek_id="c",
            job_name="托教老师",
            greet_sent=True,
            greet_sent_at=f"{today}_120000",
        ),
    ]
    snapshot = wg.get_quota_snapshot(
        "小学英语老师",
        candidates=candidates,
        job_config=_jobs(),
        boss_remaining=3,
    )
    assert snapshot["job_quota"] == 5
    assert snapshot["job_success_today"] == 2
    assert snapshot["local_success_today"] == 3
    assert snapshot["boss_remaining"] == 3
    # job remaining 3, global remaining 57, boss remaining 3 -> 3
    assert snapshot["job_remaining"] == 3
    assert snapshot["global_remaining"] == DAILY_GREET_GLOBAL_LIMIT - 3
    assert snapshot["effective_remaining"] == 3
    assert snapshot["batch_allowed"] is True


def test_quota_snapshot_blocks_batch_when_boss_remaining_unknown():
    snapshot = wg.get_quota_snapshot(
        "小学英语老师",
        candidates=[],
        job_config=_jobs(),
        boss_remaining=None,
    )
    assert snapshot["batch_allowed"] is False
    assert "剩余次数" in snapshot["block_reason"]
    # 单人发送仍应保留本地有效额度
    assert snapshot["effective_remaining"] > 0


def test_dry_run_single_candidate_allowed_when_boss_remaining_unknown():
    candidates = [
        _candidate(geek_id="a", match_score=80, name="甲"),
    ]
    # public id depends on geek_id + job identity; pull from pool helper
    pools = wg.list_greet_candidates("小学英语老师", candidates=candidates, job_config=_jobs())
    cid = pools["auto"][0]["candidate_id"]
    plan = wg.dry_run_greet(
        "小学英语老师",
        candidates=candidates,
        job_config=_jobs(),
        boss_remaining=None,
        candidate_ids=[cid],
        limit=1,
    )
    assert plan["ok"] is True
    assert plan["count"] == 1
    assert plan["confirmation_phrase"] == "确认发送1人"
    assert plan["items"][0]["name"] == "甲"


def test_list_greet_candidates_splits_auto_and_pending_pools():
    candidates = [
        _candidate(geek_id="auto1", match_score=70, name="自动甲"),
        _candidate(geek_id="auto2", match_score=80, name="自动乙"),
        _candidate(geek_id="pending1", match_score=60, name="待定甲"),
        _candidate(
            geek_id="approved1",
            match_score=60,
            name="已批甲",
            contact_approved_at="2026-08-11T10:00:00",
            feedback_status="合适",
        ),
        _candidate(geek_id="low", match_score=40, name="低分"),
        _candidate(geek_id="done", match_score=90, greet_sent=True, name="已发"),
        _candidate(geek_id="other", match_score=90, job_name="托教老师", name="其他岗"),
    ]
    pools = wg.list_greet_candidates(
        "小学英语老师",
        candidates=candidates,
        job_config=_jobs(),
    )
    assert [item["name"] for item in pools["auto"]] == ["自动乙", "自动甲"]
    assert [item["name"] for item in pools["pending"]] == ["待定甲"]
    assert [item["name"] for item in pools["approved_pending"]] == ["已批甲"]
    assert all(item["score"] >= SCORE_THRESHOLD_RECOMMEND for item in pools["auto"])
    assert all(
        SCORE_THRESHOLD_PASS <= item["score"] < SCORE_THRESHOLD_RECOMMEND
        for item in pools["pending"]
    )


def test_mark_candidate_suitable_only_for_pending_scores():
    candidates = [
        _candidate(geek_id="p1", match_score=60, name="待定"),
        _candidate(geek_id="a1", match_score=70, name="已推荐"),
    ]
    ok = wg.mark_candidate_suitable(
        candidates,
        geek_id="p1",
        job_name="小学英语老师",
    )
    assert ok["ok"] is True
    assert candidates[0]["feedback_status"] == "合适"
    assert candidates[0].get("contact_approved_at")

    blocked = wg.mark_candidate_suitable(
        candidates,
        geek_id="a1",
        job_name="小学英语老师",
    )
    assert blocked["ok"] is False
    assert "待确认" in blocked["error"] or "55" in blocked["error"] or "人工" in blocked["error"]


def test_select_sendable_respects_effective_remaining_and_prefers_higher_score():
    candidates = [
        _candidate(geek_id="a", match_score=66, name="低"),
        _candidate(geek_id="b", match_score=88, name="高"),
        _candidate(
            geek_id="c",
            match_score=60,
            name="已批",
            contact_approved_at="2026-08-11T10:00:00",
            feedback_status="合适",
        ),
        _candidate(geek_id="d", match_score=60, name="未批"),
    ]
    selected = wg.select_sendable_candidates(
        "小学英语老师",
        candidates=candidates,
        job_config=_jobs(),
        boss_remaining=2,
        limit=10,
    )
    assert [item["name"] for item in selected] == ["高", "低"]


def test_dry_run_greet_returns_plan_without_side_effects():
    candidates = [
        _candidate(geek_id="a", match_score=70, name="甲"),
        _candidate(geek_id="b", match_score=80, name="乙"),
    ]
    plan = wg.dry_run_greet(
        "小学英语老师",
        candidates=candidates,
        job_config=_jobs(),
        boss_remaining=5,
        limit=1,
    )
    assert plan["ok"] is True
    assert plan["count"] == 1
    assert plan["items"][0]["name"] == "乙"
    assert plan["confirmation_phrase"] == "确认发送1人"
    assert plan["greeting_message"] == DEFAULT_GREETING_MESSAGE
    assert candidates[0].get("greet_sent") is False


def test_dry_run_greet_blocked_when_batch_not_allowed():
    plan = wg.dry_run_greet(
        "小学英语老师",
        candidates=[_candidate(match_score=80)],
        job_config=_jobs(),
        boss_remaining=None,
    )
    assert plan["ok"] is False
    assert plan["count"] == 0
    assert "剩余次数" in plan["error"]


def test_run_workbench_greet_stops_on_uncertain_result():
    candidates = [
        _candidate(geek_id="a", match_score=90, name="甲"),
        _candidate(geek_id="b", match_score=80, name="乙"),
    ]
    calls = []

    def sender(candidate, message):
        calls.append(candidate["geek_id"])
        if candidate["geek_id"] == "a":
            return None, "结果待核实"
        return True, "成功"

    result = wg.run_workbench_greet(
        "小学英语老师",
        candidates=candidates,
        job_config=_jobs(),
        boss_remaining=5,
        confirm_phrase="确认发送2人",
        sender=sender,
        limit=2,
    )
    assert result["ok"] is False
    assert result["stopped_reason"] == "pending_verification"
    assert calls == ["a"]
    assert candidates[0].get("greet_confirmation_pending") is True
    assert candidates[1].get("greet_sent") is False


def test_run_workbench_greet_requires_exact_confirmation_phrase():
    candidates = [_candidate(geek_id="a", match_score=90, name="甲")]
    result = wg.run_workbench_greet(
        "小学英语老师",
        candidates=candidates,
        job_config=_jobs(),
        boss_remaining=5,
        confirm_phrase="确认发送",
        sender=lambda *_args: (True, "成功"),
        limit=1,
    )
    assert result["ok"] is False
    assert "确认发送1人" in result["error"]


def test_parse_boss_remaining_text():
    assert wg.parse_boss_remaining_text("今日剩余 12 次免费沟通") == 12
    assert wg.parse_boss_remaining_text("今日免费沟通剩余3次") == 3
    assert wg.parse_boss_remaining_text("沟通次数已达上限") == 0
    assert wg.parse_boss_remaining_text("普通页面文案") is None


def test_dry_run_includes_two_editable_messages():
    candidates = [_candidate(geek_id="a", match_score=90, name="甲")]
    jobs = _jobs()
    jobs["job_requirements"]["小学英语老师"]["greeting_message"] = "第一条招呼"
    jobs["job_requirements"]["小学英语老师"]["greeting_message_2"] = "第二条补充"
    plan = wg.dry_run_greet(
        "小学英语老师",
        candidates=candidates,
        job_config=jobs,
        boss_remaining=5,
        limit=1,
    )
    assert plan["ok"] is True
    assert plan["greeting_message"] == "第一条招呼"
    assert plan["greeting_message_2"] == "第二条补充"
    assert plan["greeting_messages"] == ["第一条招呼", "第二条补充"]


def test_run_workbench_greet_sends_two_messages_in_order():
    candidates = [_candidate(geek_id="a", match_score=90, name="甲")]
    jobs = _jobs()
    jobs["job_requirements"]["小学英语老师"]["greeting_message"] = "第一条招呼"
    jobs["job_requirements"]["小学英语老师"]["greeting_message_2"] = "第二条补充"
    sent = []

    def sender(candidate, message):
        sent.append((candidate["geek_id"], message))
        return True, "成功"

    result = wg.run_workbench_greet(
        "小学英语老师",
        candidates=candidates,
        job_config=jobs,
        boss_remaining=5,
        confirm_phrase="确认发送1人",
        sender=sender,
        limit=1,
    )
    assert result["ok"] is True
    assert sent == [("a", "第一条招呼"), ("a", "第二条补充")]
    assert candidates[0].get("greet_sent") is True
    assert candidates[0].get("last_greeting_messages") == ["第一条招呼", "第二条补充"]


def test_build_greeting_sender_routes_second_message_to_followup():
    calls = []

    def dispatcher(page, candidate, **kwargs):
        calls.append(("first", candidate.get("geek_id"), (candidate.get("greet_context") or {}).get("chat_start", {}).get("greet")))
        return True, "首条成功", "workbench_context"

    def followup(page, candidate, message):
        calls.append(("second", candidate.get("geek_id"), message))
        return True, "二条成功"

    sender = wg.build_greeting_sender(
        page=object(),
        dispatcher=dispatcher,
        followup_sender=followup,
    )
    candidate = _candidate(
        geek_id="a",
        greet_context={"chat_start": {"jid": "j", "lid": "l", "securityId": "s", "greet": "旧"}},
    )
    ok1, _ = sender(candidate, "第一条招呼")
    ok2, _ = sender(candidate, "第二条补充")
    assert ok1 is True and ok2 is True
    assert calls == [("first", "a", "第一条招呼"), ("second", "a", "第二条补充")]


def test_run_workbench_greet_stops_if_second_message_uncertain():
    candidates = [_candidate(geek_id="a", match_score=90, name="甲")]
    jobs = _jobs()
    jobs["job_requirements"]["小学英语老师"]["greeting_message"] = "第一条招呼"
    jobs["job_requirements"]["小学英语老师"]["greeting_message_2"] = "第二条补充"
    sent = []

    def sender(candidate, message):
        sent.append(message)
        if message == "第二条补充":
            return None, "第2条待核实"
        return True, "成功"

    result = wg.run_workbench_greet(
        "小学英语老师",
        candidates=candidates,
        job_config=jobs,
        boss_remaining=5,
        confirm_phrase="确认发送1人",
        sender=sender,
        limit=1,
    )
    assert result["ok"] is False
    assert result["stopped_reason"] == "pending_verification"
    assert sent == ["第一条招呼", "第二条补充"]
    assert candidates[0].get("greet_confirmation_pending") is True


def test_prepare_greet_context_injects_custom_message():
    candidate = _candidate(
        greet_context={
            "chat_start": {
                "jid": "j1",
                "lid": "l1",
                "securityId": "s1",
                "greet": "默认招呼",
            }
        }
    )
    context = wg.prepare_greet_context(candidate, "自定义正文")
    assert context["chat_start"]["greet"] == "自定义正文"
    assert candidate["greet_context"]["chat_start"]["greet"] == "默认招呼"
