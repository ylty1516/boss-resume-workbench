"""Offline tests for the read-only static WebUI preview."""
import tempfile
from pathlib import Path
from unittest.mock import patch

import webui_preview


def test_source_webui_directory_contains_required_assets():
    directory = webui_preview.get_webui_dir()
    webui_preview._validate_webui_dir(directory)
    assert directory.name == "webui"


def test_preview_csp_blocks_all_network_connections():
    assert "connect-src 'none'" in webui_preview.CSP_POLICY
    assert "object-src 'none'" in webui_preview.CSP_POLICY
    assert "frame-ancestors 'none'" in webui_preview.CSP_POLICY


def test_preview_and_real_workbench_are_separate_cli_modes():
    bossmaster = Path("bossmaster.py").read_text(encoding="utf-8")
    assert "--webui-preview" in bossmaster
    assert "--webui" in bossmaster
    assert "serve_webui_preview" in bossmaster
    assert "serve_workbench" in bossmaster


def test_real_frontend_uses_api_and_contains_no_fake_messaging_actions():
    app = Path("webui/app.js").read_text(encoding="utf-8")
    html = Path("webui/index.html").read_text(encoding="utf-8")

    assert "fetch('/api/bootstrap')" in app
    assert "'/api/tasks/scan'" in app
    assert "new EventSource('/api/events')" in app
    assert "c.greeted = true" not in app
    assert "已向 ${c.name} 发送" not in app
    assert "data-black" not in app
    assert "data-follow" not in app
    assert "静态预览 · 未接后端" not in html
    assert 'id="run-greet"' not in html
    assert 'id="run-regreet"' not in html
    assert 'id="run-offer-greet"' not in html
    assert 'id="btn-browser-start"' in html
    assert 'id="run-job"' in html
    assert 'id="run-aieval"' in html
    assert 'id="run-progress"' in html
    assert 'id="btn-contact-batch"' in html
    assert "第二阶段" in html


def test_mobile_layout_contains_overflow_guards():
    css = Path("webui/styles.css").read_text(encoding="utf-8")
    assert "body {" in css and "overflow-x: hidden" in css
    assert ".main {" in css and "max-width: 100%" in css
    assert "#result-filters" in css
    assert "grid-template-columns: repeat(3, minmax(0, 1fr))" in css


def test_invalid_preview_port_fails_before_server_start():
    with patch.object(webui_preview, "_PreviewServer") as server:
        result = webui_preview.serve_webui_preview(port=80, open_browser=False)
    assert result == 2
    server.assert_not_called()


def test_missing_preview_asset_fails_before_server_start():
    with tempfile.TemporaryDirectory() as tmpdir, \
            patch.object(webui_preview, "get_webui_dir", return_value=Path(tmpdir)), \
            patch.object(webui_preview, "_PreviewServer") as server:
        result = webui_preview.serve_webui_preview(open_browser=False)
    assert result == 1
    server.assert_not_called()
