"""Offline tests for the Windows release privacy boundary."""
import importlib.util
import json
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "release_validator", ROOT / "packaging" / "validate_release.py"
)
release_validator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(release_validator)


def _make_release(root: Path) -> None:
    for name in release_validator.REQUIRED_FILES:
        (root / name).write_text("placeholder", encoding="utf-8")
    internal = root / "_internal"
    webui = internal / "webui"
    webui.mkdir(parents=True)
    for name in release_validator.REQUIRED_WEBUI_FILES:
        (webui / name).write_text("placeholder", encoding="utf-8")
    (internal / "job_config.json").write_text(
        json.dumps({
            "schema_version": 2,
            "requirement_template": "",
            "job_requirements": {},
        }),
        encoding="utf-8",
    )
    (internal / "api_config.json").write_text(
        json.dumps({
            "api_provider": "",
            "base_url": "",
            "model": "",
        }),
        encoding="utf-8",
    )


def test_clean_release_passes_recursive_validation():
    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)
        _make_release(root)
        assert release_validator.validate_release(root) == []


def test_nested_candidate_data_is_rejected():
    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)
        _make_release(root)
        (root / "_internal" / "candidates_all.json").write_text("[]", encoding="utf-8")
        errors = release_validator.validate_release(root)
        assert any("candidates_all.json" in error for error in errors)


def test_nested_browser_profile_is_rejected():
    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)
        _make_release(root)
        (root / "_internal" / "browser" / "profile").mkdir(parents=True)
        errors = release_validator.validate_release(root)
        assert any("禁止目录" in error and "browser" in error for error in errors)


def test_nonempty_default_configs_are_rejected():
    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)
        _make_release(root)
        internal = root / "_internal"
        (internal / "job_config.json").write_text(
            json.dumps({
                "requirement_template": "真实职位",
                "job_requirements": {"真实岗位": {}},
            }),
            encoding="utf-8",
        )
        (internal / "api_config.json").write_text(
            json.dumps({"api_provider": "private", "api_key": "secret"}),
            encoding="utf-8",
        )
        errors = release_validator.validate_release(root)
        assert any("空白模板" in error for error in errors)
        assert any("明文 API Key" in error for error in errors)
