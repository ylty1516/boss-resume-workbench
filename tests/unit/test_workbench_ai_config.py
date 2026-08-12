"""AI config load/save/probe helpers for the workbench settings page."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path
from unittest.mock import patch

import workbench_ai_config as wac


def test_save_and_load_ai_config_without_persisting_api_key():
    with tempfile.TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / "api_config.local.json"
        saved_keys = {}

        def fake_save(provider, api_key, base_url=None):
            saved_keys[(provider, base_url)] = api_key
            return True

        def fake_get(provider, base_url=None):
            return saved_keys.get((provider, base_url))

        with patch.object(wac, "save_api_key", side_effect=fake_save), patch.object(
            wac, "get_api_key", side_effect=fake_get
        ):
            result = wac.save_ai_config(
                {
                    "api_provider": "openai",
                    "base_url": "https://kekeshop.top/v1",
                    "model": "gpt-5.6-sol",
                    "llm_read_timeout": 60,
                    "auto_ai_eval_after_scan": False,
                    "api_key": "sk-test-key",
                },
                path=path,
                probe=False,
            )
            assert result["ok"] is True
            raw = json.loads(path.read_text(encoding="utf-8"))
            assert "api_key" not in raw
            assert raw["model"] == "gpt-5.6-sol"
            view = wac.load_ai_config_view(path)
            assert view["has_api_key"] is True
            assert view["api_provider"] == "openai"
            assert view["base_url"] == "https://kekeshop.top/v1"


def test_save_ai_config_rejects_invalid_url():
    with tempfile.TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / "api_config.local.json"
        result = wac.save_ai_config(
            {
                "api_provider": "openai",
                "base_url": "not-a-url",
                "model": "gpt-5.6-sol",
            },
            path=path,
        )
        assert result["ok"] is False
        assert "Base URL" in result["error"]


def test_fetch_remote_models_caches_catalog_and_count():
    with tempfile.TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / "api_config.local.json"
        path.write_text(
            json.dumps(
                {
                    "api_provider": "openai",
                    "base_url": "https://yunyun.baby/v1",
                    "model": "gpt-4o-mini",
                    "llm_read_timeout": 60,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        class _Resp:
            status_code = 200
            text = "{}"

            def json(self):
                return {
                    "data": [
                        {"id": "gpt-4o-mini"},
                        {"id": "gpt-5.6-sol"},
                        {"id": "deepseek-v3"},
                    ]
                }

        with patch.object(wac, "get_api_key", return_value="sk-test"), patch.object(
            wac.requests, "get", return_value=_Resp()
        ):
            result = wac.fetch_remote_models(
                provider="openai",
                base_url="https://yunyun.baby/v1",
                api_key="sk-test",
                path=path,
            )
        assert result["ok"] is True
        assert result["count"] == 3
        view = wac.load_ai_config_view(path)
        assert view["available_model_count"] == 3
        assert "deepseek-v3" in view["available_models"]


def test_probe_ai_config_uses_saved_key():
    with tempfile.TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / "api_config.local.json"
        path.write_text(
            json.dumps(
                {
                    "api_provider": "openai",
                    "base_url": "https://kekeshop.top/v1",
                    "model": "gpt-5.6-sol",
                    "llm_read_timeout": 60,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        with patch.object(wac, "get_api_key", return_value="sk-test"), patch(
            "llm_eval.test_model_connectivity",
            return_value={"ok": True, "message": "连通成功", "reply": "连通成功", "elapsed": 0.5, "protocol": "openai_compatible"},
        ):
            result = wac.probe_ai_config(path)
        assert result["ok"] is True
        assert "连通" in result["message"]
