"""Offline tests for the dedicated browser isolation boundary."""
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import browser_runtime


def test_argument_value_accepts_equals_and_split_forms():
    assert browser_runtime._argument_value(
        ["--user-data-dir=C:/Project/Profile"], "--user-data-dir"
    ) == "C:/Project/Profile"
    assert browser_runtime._argument_value(
        ["--remote-debugging-port", "19222"], "--remote-debugging-port"
    ) == "19222"


def test_windows_profile_is_under_local_app_data():
    with patch.object(browser_runtime.sys, "platform", "win32"), \
            patch.dict(browser_runtime.os.environ, {"LOCALAPPDATA": "C:/Local"}, clear=False):
        profile = browser_runtime.get_browser_profile_dir()
    assert profile.parts[-2:] == ("BossResumeFilter", "BrowserProfile")


def test_macos_profile_is_under_application_support():
    with patch.object(browser_runtime.sys, "platform", "darwin"), \
            patch.object(browser_runtime.Path, "home", return_value=Path("/Users/demo")):
        profile = browser_runtime.get_browser_profile_dir()
    assert profile.parts[-4:] == (
        "Library",
        "Application Support",
        "BossResumeFilter",
        "BrowserProfile",
    )


def test_inspect_project_browser_returns_none_when_port_is_free():
    with patch.object(browser_runtime, "_listener_pids", return_value=set()):
        assert browser_runtime.inspect_project_browser(Path("/tmp/profile"), 19222) is None


def test_inspect_project_browser_rejects_foreign_port_owner():
    process = SimpleNamespace(
        cmdline=lambda: ["chrome.exe", "--remote-debugging-port=19222"]
    )
    with patch.object(browser_runtime, "_listener_pids", return_value={41}), \
            patch.object(browser_runtime.psutil, "Process", return_value=process):
        try:
            browser_runtime.inspect_project_browser(Path("/tmp/project-profile"), 19222)
        except browser_runtime.BrowserRuntimeError as exc:
            assert "其他程序占用" in str(exc)
        else:
            raise AssertionError("foreign browser must never be attached")


def test_inspect_project_browser_accepts_matching_profile_and_port():
    profile = Path("/tmp/project-profile").resolve(strict=False)
    process = SimpleNamespace(
        cmdline=lambda: [
            "chrome.exe",
            "--remote-debugging-port=19222",
            f"--user-data-dir={profile}",
        ]
    )
    with patch.object(browser_runtime, "_listener_pids", return_value={42}), \
            patch.object(browser_runtime.psutil, "Process", return_value=process):
        instance = browser_runtime.inspect_project_browser(profile, 19222)
    assert instance == browser_runtime.BrowserInstance(42, 19222, profile)


def test_ensure_project_browser_reuses_verified_instance_without_launching():
    instance = browser_runtime.BrowserInstance(42, 19222, Path("/tmp/profile"))
    with patch.object(browser_runtime, "get_browser_profile_dir", return_value=instance.profile_dir), \
            patch.object(browser_runtime, "get_debug_port", return_value=instance.port), \
            patch.object(browser_runtime, "inspect_project_browser", return_value=instance), \
            patch.object(browser_runtime, "_launch_process") as launch:
        result = browser_runtime.ensure_project_browser()
    assert result == instance
    launch.assert_not_called()


def test_ensure_project_browser_rejects_profile_used_without_expected_port():
    profile = Path("/tmp/profile")
    with patch.object(browser_runtime, "get_browser_profile_dir", return_value=profile), \
            patch.object(browser_runtime, "get_debug_port", return_value=19222), \
            patch.object(browser_runtime, "inspect_project_browser", return_value=None), \
            patch.object(browser_runtime, "_profile_processes", return_value=[99]), \
            patch.object(browser_runtime, "find_browser_executable") as find_browser:
        try:
            browser_runtime.ensure_project_browser()
        except browser_runtime.BrowserRuntimeError as exc:
            assert "profile 正被另一个浏览器进程使用" in str(exc)
        else:
            raise AssertionError("locked project profile must fail closed")
    find_browser.assert_not_called()


def test_linux_launch_uses_no_sandbox_for_bundled_browser():
    profile = Path("/tmp/profile")
    instance = browser_runtime.BrowserInstance(42, 9222, profile)
    process = SimpleNamespace(poll=lambda: None)
    with patch.object(browser_runtime.sys, "platform", "linux"), \
            patch.object(browser_runtime, "get_browser_profile_dir", return_value=profile), \
            patch.object(browser_runtime, "get_debug_port", return_value=9222), \
            patch.object(browser_runtime, "inspect_project_browser", side_effect=[None, instance]), \
            patch.object(browser_runtime, "_profile_processes", return_value=[]), \
            patch.object(browser_runtime, "find_browser_executable", return_value=Path("/tmp/chrome")), \
            patch.object(browser_runtime, "_launch_process", return_value=process) as launch:
        result = browser_runtime.ensure_project_browser()

    assert result == instance
    assert "--no-sandbox" in launch.call_args.args[0]


def test_macos_find_browser_prefers_chrome_app_bundle():
    chrome = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")

    def fake_is_file(self):
        return str(self) == str(chrome)

    with patch.object(browser_runtime.sys, "platform", "darwin"), \
            patch.object(browser_runtime.Path, "is_file", fake_is_file), \
            patch.dict(browser_runtime.os.environ, {}, clear=False):
        browser_runtime.os.environ.pop("BOSS_RESUME_FILTER_BROWSER_PATH", None)
        found = browser_runtime.find_browser_executable()
    assert found == chrome.resolve()


def test_listener_pids_falls_back_to_cmdline_when_net_connections_empty():
    with patch.object(browser_runtime, "_listener_pids_from_connections", return_value=set()), \
            patch.object(browser_runtime, "_listener_pids_from_cmdline", return_value={88}) as cmdline:
        assert browser_runtime._listener_pids(9222) == {88}
        cmdline.assert_called_once_with(9222)


def test_wait_for_recommend_page_times_out_false():
    with patch.object(browser_runtime, "browser_has_recommend_page", return_value=False), \
            patch.object(browser_runtime.time, "sleep", return_value=None):
        assert browser_runtime.wait_for_recommend_page(timeout=0.2, poll_interval=0.05) is False


def test_validate_project_browser_page_accepts_verified_address():
    instance = browser_runtime.BrowserInstance(42, 19222, Path("/tmp/profile"))
    page = SimpleNamespace(address="127.0.0.1:19222")
    with patch.object(browser_runtime, "inspect_project_browser", return_value=instance):
        assert browser_runtime.validate_project_browser_page(page) == instance


def test_validate_project_browser_page_rejects_foreign_address():
    instance = browser_runtime.BrowserInstance(42, 19222, Path("/tmp/profile"))
    page = SimpleNamespace(address="127.0.0.1:9222")
    with patch.object(browser_runtime, "inspect_project_browser", return_value=instance):
        try:
            browser_runtime.validate_project_browser_page(page)
        except browser_runtime.BrowserRuntimeError as exc:
            assert "不属于项目专用浏览器" in str(exc)
        else:
            raise AssertionError("foreign page must never be accepted")


def test_browser_has_recommend_page_reads_cdp_target_list():
    payload = json.dumps([
        {"url": "https://www.zhipin.com/web/chat/index", "title": "沟通"},
        {"url": "https://www.zhipin.com/web/chat/recommend?x=1", "title": "推荐牛人"},
    ]).encode("utf-8")

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return payload

    with patch.object(browser_runtime.urllib.request, "urlopen", return_value=FakeResponse()) as opener:
        assert browser_runtime.browser_has_recommend_page({"port": 19222}) is True
        opener.assert_called_once()
        assert "19222" in opener.call_args.args[0]


def test_browser_has_recommend_page_false_when_only_chat_index():
    payload = json.dumps([
        {"url": "https://www.zhipin.com/web/chat/index", "title": "沟通"},
    ]).encode("utf-8")

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return payload

    with patch.object(browser_runtime.urllib.request, "urlopen", return_value=FakeResponse()):
        assert browser_runtime.browser_has_recommend_page({"port": 19222}) is False


def test_connect_project_browser_uses_existing_only_after_verification():
    instance = browser_runtime.BrowserInstance(42, 19222, Path("/tmp/profile"))
    page = object()
    captured = {}

    def fake_page(options):
        captured["options"] = options
        return page

    with patch.object(browser_runtime, "ensure_project_browser", return_value=instance), \
            patch.object(browser_runtime, "inspect_project_browser", return_value=instance) as inspect, \
            patch.object(browser_runtime, "ChromiumPage", side_effect=fake_page):
        result = browser_runtime.connect_project_browser()

    assert result is page
    assert captured["options"].address == "127.0.0.1:19222"
    assert captured["options"].is_existing_only is True
    inspect.assert_called_once_with(instance.profile_dir, instance.port)
