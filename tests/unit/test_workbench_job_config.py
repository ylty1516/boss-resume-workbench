"""Draft/activate lifecycle for workbench job configuration."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import workbench_job_config as wjc
from constants import DEFAULT_GREETING_MESSAGE


def _keywords(*names: str):
    return [{"name": name, "weight": 2} for name in names]


def _rule(**overrides):
    base = {
        "min_exp": 1,
        "edu": "本科",
        "work_location": "苏州",
        "keywords": _keywords("英语教学", "小学英语", "教师资格证"),
        "preferred_keywords": [{"name": "师范", "bonus": 2}],
        "required_conditions": ["有教师资格证"],
        "tech_conditions": [],
        "ai_selection_prompt": "优先保留有小学英语授课经验的人",
        "greeting_message": DEFAULT_GREETING_MESSAGE,
        "daily_greet_quota": 30,
        "offer_greet_after_scan": False,
        "original_requirement": "手动配置",
    }
    base.update(overrides)
    return base


def test_save_draft_and_activate():
    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        active = root / "job_config.json"
        draft = root / "job_config_draft.json"
        payload = {
            "schema_version": 2,
            "job_requirements": {
                "小学英语老师": _rule(daily_greet_quota=30),
                "托教老师": _rule(
                    daily_greet_quota=30,
                    keywords=_keywords("托管", "带班", "课后辅导"),
                ),
            },
        }

        result = wjc.save_draft(payload, draft_path=draft, active_path=active)
        assert result["ok"] is True
        assert draft.exists()
        assert not active.exists()

        activated = wjc.activate_draft(draft_path=draft, active_path=active)
        assert activated["ok"] is True, activated
        saved = json.loads(active.read_text(encoding="utf-8"))
        assert "小学英语老师" in saved["job_requirements"]
        assert (
            saved["job_requirements"]["小学英语老师"]["greeting_message"]
            == DEFAULT_GREETING_MESSAGE
        )
        assert saved["job_requirements"]["小学英语老师"]["daily_greet_quota"] == 30


def test_activate_rejects_quota_over_60():
    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        active = root / "job_config.json"
        draft = root / "job_config_draft.json"
        payload = {
            "schema_version": 2,
            "job_requirements": {
                "A": _rule(daily_greet_quota=40),
                "B": _rule(daily_greet_quota=30),
            },
        }
        wjc.save_draft(payload, draft_path=draft, active_path=active)
        result = wjc.activate_draft(draft_path=draft, active_path=active)
        assert result["ok"] is False
        assert any("60" in issue["message"] for issue in result["issues"])
        assert not active.exists()


def test_default_greeting_filled_when_blank():
    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        draft = root / "job_config_draft.json"
        active = root / "job_config.json"
        payload = {
            "schema_version": 2,
            "job_requirements": {"托教老师": _rule(greeting_message="")},
        }
        result = wjc.save_draft(payload, draft_path=draft, active_path=active)
        assert result["ok"] is True
        data = json.loads(draft.read_text(encoding="utf-8"))
        assert (
            data["job_requirements"]["托教老师"]["greeting_message"]
            == DEFAULT_GREETING_MESSAGE
        )


def test_activate_requires_confirm_for_warnings_only():
    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        active = root / "job_config.json"
        draft = root / "job_config_draft.json"
        # no keywords/required -> warning "缺少筛选依据"
        payload = {
            "schema_version": 2,
            "job_requirements": {
                "托教老师": _rule(
                    keywords=[],
                    required_conditions=[],
                    daily_greet_quota=10,
                )
            },
        }
        wjc.save_draft(payload, draft_path=draft, active_path=active)
        blocked = wjc.activate_draft(draft_path=draft, active_path=active)
        assert blocked["ok"] is False
        assert blocked.get("needs_warning_confirmation") is True

        confirmed = wjc.activate_draft(
            draft_path=draft,
            active_path=active,
            confirm_warnings=True,
        )
        assert confirmed["ok"] is True
        assert active.exists()


def test_reset_draft_from_active():
    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        active = root / "job_config.json"
        draft = root / "job_config_draft.json"
        active_payload = {
            "schema_version": 2,
            "job_requirements": {"小学英语老师": _rule(daily_greet_quota=20)},
        }
        wjc.save_draft(active_payload, draft_path=draft, active_path=active)
        wjc.activate_draft(
            draft_path=draft,
            active_path=active,
            confirm_warnings=True,
        )
        dirty = {
            "schema_version": 2,
            "job_requirements": {"小学英语老师": _rule(daily_greet_quota=5)},
        }
        wjc.save_draft(dirty, draft_path=draft, active_path=active)
        view_before = wjc.load_config_view(active_path=active, draft_path=draft)
        assert view_before["dirty"] is True

        reset = wjc.reset_draft_from_active(draft_path=draft, active_path=active)
        assert reset["ok"] is True
        view_after = wjc.load_config_view(active_path=active, draft_path=draft)
        assert view_after["dirty"] is False
        assert (
            view_after["draft"]["job_requirements"]["小学英语老师"]["daily_greet_quota"]
            == 20
        )
