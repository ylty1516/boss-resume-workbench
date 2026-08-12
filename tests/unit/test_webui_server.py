import json
import tempfile
from pathlib import Path

import webui_server


class FakeManager:
    revision = 0

    def __init__(self):
        self.started = []
        self.stopped = False

    def snapshot(self):
        return {"status": "idle", "progress": 0, "logs": [], "data_changed": False}

    def start_scan(self, job_name, ai_eval):
        self.started.append((job_name, ai_eval))
        return {"status": "queued", "job_name": job_name, "ai_eval": ai_eval}

    def stop_current(self):
        self.stopped = True
        return {"status": "stopping"}


def _app(**overrides):
    manager = overrides.pop("manager", FakeManager())
    values = dict(
        manager=manager,
        csrf_token="token-1",
        origin="http://127.0.0.1:8096",
        jobs_provider=lambda: [{"name": "小学英语老师"}],
        candidates_provider=lambda job="": [{"name": "甲", "job_name": job}],
        queue_provider=lambda: [{"queue_id": "q1"}],
        stats_provider=lambda: {"candidate_count": 1},
        browser_status_provider=lambda: {"status": "stopped", "message": ""},
        browser_start_provider=lambda: {"status": "running", "pid": 12, "port": 9222},
        browser_scan_ready_provider=lambda _browser: True,
    )
    values.update(overrides)
    return webui_server.WorkbenchApplication(**values), manager


def _json(response):
    return json.loads(response.body.decode("utf-8"))


def _post(app, target, payload, **headers):
    base = {
        "Host": "127.0.0.1:8096",
        "Content-Type": "application/json",
        "X-Workbench-CSRF": "token-1",
        "Origin": "http://127.0.0.1:8096",
    }
    base.update(headers)
    return app.handle("POST", target, base, json.dumps(payload).encode())


def _put(app, target, payload, **headers):
    base = {
        "Host": "127.0.0.1:8096",
        "Content-Type": "application/json",
        "X-Workbench-CSRF": "token-1",
        "Origin": "http://127.0.0.1:8096",
    }
    base.update(headers)
    return app.handle("PUT", target, base, json.dumps(payload).encode())


def test_bootstrap_enables_single_result_greeting_only():
    app, _ = _app()
    response = app.handle("GET", "/api/bootstrap", {"Host": "127.0.0.1:8096"}, b"")
    data = _json(response)
    assert response.status == 200
    assert data["features"] == {"scan": True, "contact_batch": False, "real_messaging": True}
    assert data["csrf_token"] == "token-1"


def test_read_routes_return_provider_data_and_job_filter():
    app, _ = _app()
    headers = {"Host": "127.0.0.1:8096"}
    assert _json(app.handle("GET", "/api/jobs", headers, b""))["items"][0]["name"] == "小学英语老师"
    candidates = _json(app.handle("GET", "/api/candidates?job=%E5%B0%8F%E5%AD%A6%E8%8B%B1%E8%AF%AD%E8%80%81%E5%B8%88", headers, b""))
    assert candidates["items"][0]["job_name"] == "小学英语老师"
    assert _json(app.handle("GET", "/api/contact-queue", headers, b""))["items"][0]["queue_id"] == "q1"
    assert _json(app.handle("GET", "/api/stats", headers, b""))["candidate_count"] == 1


def test_api_rejects_foreign_host_for_read_and_events():
    app, _ = _app()
    response = app.handle("GET", "/api/candidates", {"Host": "evil.example"}, b"")
    assert response.status == 403
    assert app.allows_host({"Host": "127.0.0.1:8096"}) is True
    assert app.allows_host({"Host": "evil.example"}) is False


def test_scan_requires_json_same_origin_csrf_and_real_job():
    app, manager = _app()
    assert app.handle("POST", "/api/tasks/scan", {}, b"{}").status == 403
    assert app.handle(
        "POST", "/api/tasks/scan", {"Host": "127.0.0.1:8096"}, b"{}"
    ).status == 415
    bad_csrf = _post(app, "/api/tasks/scan", {"job_name": "小学英语老师"}, **{"X-Workbench-CSRF": "bad"})
    assert bad_csrf.status == 403
    bad_origin = _post(app, "/api/tasks/scan", {"job_name": "小学英语老师"}, Origin="https://evil.example")
    assert bad_origin.status == 403
    unknown = _post(app, "/api/tasks/scan", {"job_name": "不存在"})
    assert unknown.status == 400
    stopped = _post(app, "/api/tasks/scan", {"job_name": "小学英语老师", "ai_eval": True})
    assert stopped.status == 409
    assert manager.started == []

    wrong_page_app, wrong_page_manager = _app(
        browser_status_provider=lambda: {"status": "running", "pid": 12, "port": 9222},
        browser_scan_ready_provider=lambda _browser: False,
    )
    wrong_page = _post(
        wrong_page_app, "/api/tasks/scan", {"job_name": "小学英语老师", "ai_eval": True}
    )
    assert wrong_page.status == 409
    assert "推荐牛人" in _json(wrong_page)["error"]
    assert wrong_page_manager.started == []

    running_app, running_manager = _app(
        browser_status_provider=lambda: {"status": "running", "pid": 12, "port": 9222},
        browser_scan_ready_provider=lambda _browser: True,
    )
    good = _post(running_app, "/api/tasks/scan", {"job_name": "小学英语老师", "ai_eval": True})
    assert good.status == 202
    assert running_manager.started == [("小学英语老师", True)]


def test_browser_start_and_stop_routes_are_real_but_do_not_leak_profile():
    app, manager = _app(browser_start_provider=lambda: {
        "status": "running", "pid": 12, "port": 9222, "profile_dir": "private"
    })
    started = _json(_post(app, "/api/browser/start", {}))
    assert "profile_dir" not in started
    stopped = _json(_post(app, "/api/tasks/current/stop", {}))
    assert stopped["status"] == "stopping"
    assert manager.stopped


def test_unknown_route_and_provider_exception_return_json_errors():
    app, _ = _app(stats_provider=lambda: (_ for _ in ()).throw(ValueError("broken data")))
    assert app.handle("GET", "/api/unknown", {"Host": "127.0.0.1:8096"}, b"").status == 404
    response = app.handle("GET", "/api/stats", {"Host": "127.0.0.1:8096"}, b"")
    assert response.status == 500
    assert _json(response)["error"] == "服务器内部错误"
    assert b"broken data" not in response.body
    assert b"Traceback" not in response.body


def test_safe_static_path_blocks_traversal():
    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)
        (root / "index.html").write_text("ok", encoding="utf-8")
        assert webui_server.safe_static_path(root, "/") == root / "index.html"
        assert webui_server.safe_static_path(root, "/../secret") is None
        assert webui_server.safe_static_path(root, "/%2e%2e/secret") is None


def test_sse_event_format_contains_json_payload():
    event = webui_server.format_sse("task", {"status": "idle"})
    assert event.startswith("event: task\n")
    assert 'data: {"status": "idle"}' in event
    assert event.endswith("\n\n")


def test_build_sse_events_distinguishes_heartbeat_and_data_change():
    assert webui_server.build_sse_events(4, 4, {"status": "running"}) == [
        ("heartbeat", {"revision": 4})
    ]
    assert webui_server.build_sse_events(
        4, 5, {"status": "completed", "data_changed": True}
    ) == [
        ("task", {"status": "completed", "data_changed": True}),
        ("data_changed", {"revision": 5}),
    ]


def test_real_csp_allows_only_same_origin_connections():
    assert "connect-src 'self'" in webui_server.CSP_POLICY
    assert "frame-ancestors 'none'" in webui_server.CSP_POLICY


def test_job_config_routes_require_csrf_and_support_draft_activate_flow():
    state = {
        "active_names": [],
        "draft": {"schema_version": 2, "job_requirements": {}},
        "dirty": False,
    }

    def jobs_provider():
        return [{"name": name, "runnable": True} for name in state["active_names"]]

    def job_config_provider():
        return {
            "active": {"job_requirements": {name: {} for name in state["active_names"]}},
            "draft": state["draft"],
            "dirty": state["dirty"],
            "issues": [],
            "has_active": bool(state["active_names"]),
        }

    def job_draft_saver(payload):
        state["draft"] = payload
        state["dirty"] = True
        return {"ok": True, "draft": payload, "issues": []}

    def job_draft_validator(payload):
        return {"ok": True, "issues": [], "draft": payload}

    def job_activator(confirm_warnings):
        del confirm_warnings
        names = list((state["draft"].get("job_requirements") or {}).keys())
        if not names:
            return {"ok": False, "error": "没有岗位", "issues": []}
        state["active_names"] = names
        state["dirty"] = False
        return {"ok": True, "active": state["draft"], "issues": []}

    def job_draft_resetter():
        state["draft"] = {"schema_version": 2, "job_requirements": {}}
        state["dirty"] = False
        return {"ok": True, "draft": state["draft"]}

    app, _ = _app(
        jobs_provider=jobs_provider,
        job_config_provider=job_config_provider,
        job_draft_saver=job_draft_saver,
        job_draft_validator=job_draft_validator,
        job_activator=job_activator,
        job_draft_resetter=job_draft_resetter,
    )

    headers = {"Host": "127.0.0.1:8096"}
    view = _json(app.handle("GET", "/api/jobs/config", headers, b""))
    assert view["dirty"] is False
    assert view["has_active"] is False

    bad_csrf = _put(
        app,
        "/api/jobs/draft",
        {"schema_version": 2, "job_requirements": {"托教老师": {"edu": "本科"}}},
        **{"X-Workbench-CSRF": "bad"},
    )
    assert bad_csrf.status == 403

    saved = _put(
        app,
        "/api/jobs/draft",
        {"schema_version": 2, "job_requirements": {"托教老师": {"edu": "本科"}}},
    )
    assert saved.status == 200
    assert _json(saved)["ok"] is True

    # draft-only job must not appear in runnable jobs yet
    jobs_before = _json(app.handle("GET", "/api/jobs", headers, b""))["items"]
    assert jobs_before == []

    activated = _post(app, "/api/jobs/activate", {"confirm_warnings": True})
    assert activated.status == 200
    assert _json(activated)["ok"] is True

    jobs_after = _json(app.handle("GET", "/api/jobs", headers, b""))["items"]
    assert [item["name"] for item in jobs_after] == ["托教老师"]

    validated = _post(
        app,
        "/api/jobs/draft/validate",
        {"schema_version": 2, "job_requirements": {"托教老师": {"edu": "本科"}}},
    )
    assert validated.status == 200
    reset = _post(app, "/api/jobs/draft/reset", {})
    assert reset.status == 200
    assert _json(reset)["ok"] is True


def test_activate_route_surfaces_warning_confirmation():
    app, _ = _app(
        job_activator=lambda confirm: {
            "ok": False,
            "error": "草稿存在警告，需确认后才能启用",
            "issues": [{"severity": "warning", "message": "缺少筛选依据"}],
            "needs_warning_confirmation": True,
        } if not confirm else {"ok": True, "issues": []}
    )
    blocked = _post(app, "/api/jobs/activate", {})
    assert blocked.status == 409
    assert _json(blocked)["needs_warning_confirmation"] is True
    confirmed = _post(app, "/api/jobs/activate", {"confirm_warnings": True})
    assert confirmed.status == 200


def test_greet_quota_and_candidates_routes():
    app, _ = _app(
        greet_quota_provider=lambda job: {
            "job_name": job,
            "batch_allowed": False,
            "block_reason": "无法可靠读取 BOSS 当日剩余次数，禁止批量发送",
            "effective_remaining": 0,
        },
        greet_candidates_provider=lambda job: {
            "auto": [{"name": "甲", "job_name": job, "score": 70}],
            "pending": [{"name": "乙", "job_name": job, "score": 60}],
            "approved_pending": [],
        },
    )
    headers = {"Host": "127.0.0.1:8096"}
    missing = app.handle("GET", "/api/greet/quota", headers, b"")
    assert missing.status == 400
    quota = _json(app.handle("GET", "/api/greet/quota?job_name=%E5%B0%8F%E5%AD%A6%E8%8B%B1%E8%AF%AD%E8%80%81%E5%B8%88", headers, b""))
    assert quota["batch_allowed"] is False
    pools = _json(app.handle("GET", "/api/greet/candidates?job_name=%E5%B0%8F%E5%AD%A6%E8%8B%B1%E8%AF%AD%E8%80%81%E5%B8%88", headers, b""))
    assert pools["auto"][0]["name"] == "甲"
    assert pools["pending"][0]["score"] == 60


def test_ai_config_routes_support_get_put_probe_and_models():
    state = {
        "config": {
            "api_provider": "openai",
            "base_url": "https://yunyun.baby/v1",
            "model": "gpt-4o-mini",
            "llm_read_timeout": 60,
            "auto_ai_eval_after_scan": False,
            "has_api_key": True,
            "available_models": [],
            "available_model_count": 0,
        }
    }

    def saver(payload):
        state["config"] = {
            **state["config"],
            "api_provider": payload.get("api_provider"),
            "base_url": payload.get("base_url"),
            "model": payload.get("model"),
            "llm_read_timeout": payload.get("llm_read_timeout", 60),
            "auto_ai_eval_after_scan": bool(payload.get("auto_ai_eval_after_scan")),
            "has_api_key": True,
        }
        return {"ok": True, "config": state["config"], "message": "AI 配置已保存"}

    def models_provider(payload):
        models = ["gpt-4o-mini", "gpt-5.6-sol", "deepseek-v3"]
        state["config"]["available_models"] = models
        state["config"]["available_model_count"] = len(models)
        return {
            "ok": True,
            "models": models,
            "count": len(models),
            "message": f"已获取 {len(models)} 个模型",
            "provider": payload.get("api_provider"),
            "base_url": payload.get("base_url"),
        }

    app, _ = _app(
        ai_config_provider=lambda: state["config"],
        ai_config_saver=saver,
        ai_probe_provider=lambda: {"ok": True, "message": "连通成功", "reply": "连通成功"},
        ai_models_provider=models_provider,
    )
    headers = {"Host": "127.0.0.1:8096"}
    got = _json(app.handle("GET", "/api/ai/config", headers, b""))
    assert got["model"] == "gpt-4o-mini"
    assert "api_key" not in got

    saved = _put(
        app,
        "/api/ai/config",
        {
            "api_provider": "openai",
            "base_url": "https://yunyun.baby/v1",
            "model": "gpt-4o-mini",
            "llm_read_timeout": 90,
            "auto_ai_eval_after_scan": True,
            "api_key": "sk-demo",
        },
    )
    assert saved.status == 200
    assert _json(saved)["config"]["llm_read_timeout"] == 90

    probe = _post(app, "/api/ai/probe", {})
    assert probe.status == 200
    assert _json(probe)["ok"] is True

    models = _post(
        app,
        "/api/ai/models",
        {
            "api_provider": "openai",
            "base_url": "https://yunyun.baby/v1",
            "api_key": "sk-demo",
        },
    )
    assert models.status == 200
    body = _json(models)
    assert body["count"] == 3
    assert "gpt-5.6-sol" in body["models"]


def test_greet_routes_accept_single_candidate_from_results_page():
    calls = {}

    def dry_run(job, limit=None, candidate_ids=None):
        calls["dry"] = (job, limit, candidate_ids)
        return {
            "ok": True,
            "count": 1,
            "confirmation_phrase": "确认发送1人",
            "greeting_message": "你好",
            "items": [{"candidate_id": (candidate_ids or ["c1"])[0], "name": "甲"}],
        }

    def start(job, phrase, limit=None, candidate_ids=None):
        calls["start"] = (job, phrase, limit, candidate_ids)
        return {"status": "queued", "job_name": job, "kind": "greet"}

    app, _ = _app(
        browser_status_provider=lambda: {"status": "running", "pid": 1, "port": 9222},
        greet_dry_run_provider=dry_run,
        greet_start_provider=start,
    )
    dry = _post(
        app,
        "/api/tasks/greet/dry-run",
        {
            "job_name": "小学英语老师",
            "limit": 1,
            "candidate_ids": ["cid-1"],
        },
    )
    assert dry.status == 200
    assert _json(dry)["confirmation_phrase"] == "确认发送1人"
    assert calls["dry"][2] == ["cid-1"]

    real = _post(
        app,
        "/api/tasks/greet",
        {
            "job_name": "小学英语老师",
            "confirm_phrase": "确认发送1人",
            "limit": 1,
            "candidate_ids": ["cid-1"],
        },
    )
    assert real.status == 202
    assert calls["start"][3] == ["cid-1"]

    multi = _post(
        app,
        "/api/tasks/greet",
        {
            "job_name": "小学英语老师",
            "confirm_phrase": "确认发送2人",
            "candidate_ids": ["a", "b"],
        },
    )
    assert multi.status == 400
    assert "1 人" in _json(multi)["error"]


def test_mark_suitable_route_requires_csrf_and_returns_provider_result():
    calls = []

    def mark_provider(candidate_id, job_name):
        calls.append((candidate_id, job_name))
        if candidate_id == "bad":
            return {"ok": False, "error": "只有 55–64 分的待确认候选人才需要人工标记合适"}
        return {"ok": True, "candidate_id": candidate_id, "job_name": job_name}

    app, _ = _app(mark_suitable_provider=mark_provider)
    bad_csrf = _post(
        app,
        "/api/candidates/abc/mark-suitable",
        {"job_name": "小学英语老师"},
        **{"X-Workbench-CSRF": "bad"},
    )
    assert bad_csrf.status == 403

    failed = _post(app, "/api/candidates/bad/mark-suitable", {"job_name": "小学英语老师"})
    assert failed.status == 400

    ok = _post(app, "/api/candidates/good/mark-suitable", {"job_name": "小学英语老师"})
    assert ok.status == 200
    assert _json(ok)["ok"] is True
    assert calls[-1] == ("good", "小学英语老师")
