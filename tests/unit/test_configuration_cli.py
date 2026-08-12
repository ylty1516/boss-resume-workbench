"""Tests for interactive packaged configuration commands."""
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

import configuration_cli
from constants import DEFAULT_AI_SELECTION_PROMPT


def test_configure_ai_saves_config_without_plaintext_key():
    with tempfile.TemporaryDirectory() as tmpdir:
        target = Path(tmpdir) / "api_config.json"
        # provider/url/model/timeout + 自动二次选择 y；连通性 mock
        answers = iter([
            "openai",
            "https://api.example.com/v1/",
            "model-x",
            "90",
            "y",
        ])
        with patch.object(configuration_cli, "get_api_config_path", return_value=target), \
                patch("builtins.input", side_effect=lambda _prompt="": next(answers)), \
                patch.object(configuration_cli.getpass, "getpass", return_value="secret-key"), \
                patch.object(configuration_cli, "save_api_key", return_value=True) as save_key, \
                patch("llm_eval.test_model_connectivity", return_value={
                    "ok": True, "message": "连通成功", "reply": "连通成功",
                    "elapsed": 0.2, "protocol": "openai",
                }):
            result = configuration_cli.configure_ai()

        payload = json.loads(target.read_text(encoding="utf-8"))
        assert result == 0
        assert payload["api_provider"] == "openai"
        assert payload["base_url"] == "https://api.example.com/v1"
        assert payload["model"] == "model-x"
        assert payload["llm_read_timeout"] == 90
        assert payload["auto_ai_eval_after_scan"] is True
        assert "api_key" not in payload
        assert "secret-key" not in target.read_text(encoding="utf-8")
        save_key.assert_called_once_with(
            "openai", "secret-key", "https://api.example.com/v1/"
        )


def test_configure_ai_rejects_invalid_url_before_reading_key():
    answers = iter(["custom", "not-a-url", "model-x", "60"])
    with patch("builtins.input", side_effect=lambda _prompt: next(answers)), \
            patch.object(configuration_cli.getpass, "getpass") as get_key:
        result = configuration_cli.configure_ai()
    assert result == 2
    get_key.assert_not_called()


def test_parse_condition_text_supports_or_and_plain():
    assert configuration_cli.parse_condition_text("有教师资格证") == "有教师资格证"
    assert configuration_cli.parse_condition_text("{数学|英语}") == {
        "type": "or",
        "items": ["数学", "英语"],
        "category": "复合条件",
    }


def test_toggle_condition_adds_and_removes_by_display_text():
    current = ["有教师资格证"]
    current = configuration_cli.toggle_condition(current, "统招本科")
    assert current == ["有教师资格证", "统招本科"]
    current = configuration_cli.toggle_condition(current, "有教师资格证")
    assert current == ["统招本科"]


def test_build_manual_job_rule_includes_offer_greet_and_ai_prompt():
    rule = configuration_cli.build_manual_job_rule(
        ai_selection_prompt="看重教师证",
        offer_greet_after_scan=True,
    )
    assert rule["required_conditions"] == []
    assert rule["tech_conditions"] == []
    assert rule["ai_selection_prompt"] == "看重教师证"
    assert rule["offer_greet_after_scan"] is True


def test_configure_job_manual_hard_fields_and_ai_prompt():
    with tempfile.TemporaryDirectory() as tmpdir:
        target = Path(tmpdir) / "job_config.json"
        # 2 手动；岗位；经验/年龄/薪资；学历性别地点；AI 提示词选 1 预制；打招呼 y
        answers = iter([
            "2",
            "托教老师",
            "1", "", "", "",
            "大专", "", "苏州",
            "1",
            "y",
        ])
        with patch.object(configuration_cli, "CONFIG_PATH", target), \
                patch("builtins.input", side_effect=lambda _prompt="": next(answers)):
            code = configuration_cli.configure_job()

        assert code == 0
        payload = json.loads(target.read_text(encoding="utf-8"))
        rule = payload["job_requirements"]["托教老师"]
        assert rule["edu"] == "大专"
        assert rule["min_exp"] == 1
        assert rule["work_location"] == "苏州"
        assert rule["required_conditions"] == []
        assert rule["tech_conditions"] == []
        assert rule["keywords"] == []
        assert "教师资格证" in rule["ai_selection_prompt"] or "托教" in rule["ai_selection_prompt"]
        assert rule["offer_greet_after_scan"] is True
        assert len(rule["ai_selection_prompt"]) >= len(DEFAULT_AI_SELECTION_PROMPT) // 2


def test_configure_ai_keeps_existing_key_when_input_is_blank():
    with tempfile.TemporaryDirectory() as tmpdir:
        target = Path(tmpdir) / "api_config.json"
        target.write_text(
            json.dumps({
                "api_provider": "qwen",
                "base_url": "https://api.example.com/v1",
                "model": "old-model",
                "llm_read_timeout": 60,
                "auto_ai_eval_after_scan": False,
            }),
            encoding="utf-8",
        )
        answers = iter(["", "", "new-model", "", "n"])
        with patch.object(configuration_cli, "get_api_config_path", return_value=target), \
                patch("builtins.input", side_effect=lambda _prompt="": next(answers)), \
                patch.object(configuration_cli.getpass, "getpass", return_value=""), \
                patch.object(configuration_cli, "save_api_key") as save_key, \
                patch.object(configuration_cli, "get_api_key", return_value="kept-key"), \
                patch("llm_eval.test_model_connectivity", return_value={
                    "ok": True, "message": "连通成功", "reply": "连通成功",
                    "elapsed": 0.1, "protocol": "openai",
                }):
            result = configuration_cli.configure_ai()

        assert result == 0
        payload = json.loads(target.read_text(encoding="utf-8"))
        assert payload["model"] == "new-model"
        assert payload["auto_ai_eval_after_scan"] is False
        save_key.assert_not_called()
