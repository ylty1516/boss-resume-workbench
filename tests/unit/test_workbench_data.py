import json
import tempfile
from pathlib import Path

from data_schema import CANDIDATE_SCHEMA_VERSION
from job_config_store import save_job_config_snapshot

import workbench_data


def _candidate(**updates):
    value = {
        "schema_version": CANDIDATE_SCHEMA_VERSION,
        "geek_id": "geek-1",
        "job_uuid": "11111111-1111-4111-8111-111111111111",
        "job_name": "小学英语老师",
        "name": "候选人甲",
        "match_score": 72,
        "recommend_level": "推荐",
        "education": "本科",
        "experience_years": 2,
        "expected_salary": "6-8K",
        "qualification_status": "qualified",
        "followup_status": "未沟通",
        "greet_sent": False,
        "resume_file": "C:/private/resume.pdf",
        "raw_text": "private resume text",
        "cookie": "secret",
    }
    value.update(updates)
    return value


def _write_candidates(path: Path, candidates: list[dict]):
    path.write_text(json.dumps(candidates, ensure_ascii=False), encoding="utf-8")


def test_list_jobs_returns_stable_read_only_summaries():
    with tempfile.TemporaryDirectory() as tmpdir:
        path = Path(tmpdir) / "job_config.json"
        save_job_config_snapshot(
            {
                "schema_version": 2,
                "job_requirements": {
                    "小学英语老师": {
                        "job_uuid": "11111111-1111-4111-8111-111111111111",
                        "edu": "本科",
                        "min_exp": 1,
                        "work_location": "苏州",
                        "keywords": [{"name": "英语", "weight": 2}],
                        "required_conditions": ["有教师资格证"],
                    }
                },
            },
            path,
        )

        jobs = workbench_data.list_jobs(path)

    assert jobs == [{
        "name": "小学英语老师",
        "job_uuid": "11111111-1111-4111-8111-111111111111",
        "runnable": True,
        "education": "本科",
        "min_experience": 1,
        "location": "苏州",
        "keyword_count": 1,
        "required_condition_count": 1,
        "daily_greet_quota": 0,
        "has_greeting_message": True,
        "has_draft_changes": False,
    }]


def test_list_candidates_exposes_frontend_fields_without_sensitive_values():
    with tempfile.TemporaryDirectory() as tmpdir:
        path = Path(tmpdir) / "candidates_all.json"
        _write_candidates(path, [_candidate()])

        candidates = workbench_data.list_candidates(path)

    assert len(candidates) == 1
    item = candidates[0]
    assert len(item["candidate_id"]) == 64
    assert item["name"] == "候选人甲"
    assert item["job_name"] == "小学英语老师"
    assert item["score"] == 72
    assert item["review_status"] == "not_required"
    assert item["communication_status"] == "未沟通"
    serialized = json.dumps(item, ensure_ascii=False)
    assert "resume.pdf" not in serialized
    assert "private resume text" not in serialized
    assert "secret" not in serialized
    assert "resume_file" not in item


def test_list_candidates_filters_one_job_and_preserves_business_states():
    with tempfile.TemporaryDirectory() as tmpdir:
        path = Path(tmpdir) / "candidates_all.json"
        _write_candidates(path, [
            _candidate(geek_id="a", match_score=60, recommend_level="待定", last_evaluated_at="20260812_120000"),
            _candidate(geek_id="b", match_score=80, blacklisted=True, last_evaluated_at="20260812_120000"),
            _candidate(
                geek_id="c",
                match_score=80,
                manual_review_required=True,
                qualification_status="manual_review",
                last_evaluated_at="20260812_120000",
            ),
            _candidate(geek_id="d", job_name="其他岗位", last_evaluated_at="20260812_120000"),
        ])

        items = workbench_data.list_candidates(path, "小学英语老师", scope="latest")

    assert [item["score"] for item in items] == [80, 80, 60]
    assert any(item["blacklisted"] for item in items)
    assert any(item["review_status"] == "pending" for item in items)
    assert any(item["score"] == 60 for item in items)


def test_list_candidates_latest_scope_excludes_old_batch_people():
    with tempfile.TemporaryDirectory() as tmpdir:
        path = Path(tmpdir) / "candidates_all.json"
        _write_candidates(path, [
            _candidate(
                geek_id="old",
                name="刘鸽",
                match_score=93,
                last_evaluated_at="20260812_001605",
                first_seen_at="20260812_001605",
            ),
            _candidate(
                geek_id="new1",
                name="新候选人甲",
                match_score=0,
                last_evaluated_at="20260812_123158",
                first_seen_at="20260812_123158",
            ),
            _candidate(
                geek_id="new2",
                name="新候选人乙",
                match_score=70,
                last_evaluated_at="20260812_123158",
                first_seen_at="20260812_123158",
            ),
        ])

        latest = workbench_data.list_candidates(path, scope="latest")
        all_items = workbench_data.list_candidates(path, scope="all")

    assert [item["name"] for item in latest] == ["新候选人乙"]
    assert any(item["name"] == "刘鸽" for item in all_items)
    assert not any(item["name"] == "刘鸽" for item in latest)


def test_contact_queue_binds_latest_candidate_and_hides_nested_candidate():
    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)
        candidate_path = root / "candidates_all.json"
        queue_path = root / "contact_queue.json"
        _write_candidates(candidate_path, [_candidate()])
        queue_path.write_text(json.dumps({
            "version": 2,
            "items": [{
                "queue_id": "q1",
                "geek_id": "geek-1",
                "job_uuid": "11111111-1111-4111-8111-111111111111",
                "job_name": "小学英语老师",
                "status": "待发送",
                "message": "敏感联系正文" * 30,
                "source": "manual",
                "attempts": 0,
                "created_at": "20260811_100000",
                "updated_at": "20260811_100000",
            }],
        }, ensure_ascii=False), encoding="utf-8")

        items = workbench_data.list_contact_queue(candidate_path, queue_path)

    assert items == [{
        "queue_id": "q1",
        "candidate_id": workbench_data.candidate_public_id(_candidate()),
        "name": "候选人甲",
        "job_name": "小学英语老师",
        "status": "待发送",
        "message_summary": ("敏感联系正文" * 30)[:80],
        "attempts": 0,
        "updated_at": "20260811_100000",
    }]


def test_build_stats_counts_real_candidate_states():
    stats = workbench_data.build_stats([
        _candidate(geek_id="a", match_score=80, greet_sent=True, resume_file=""),
        _candidate(geek_id="b", match_score=60, resume_file="resume.pdf"),
        _candidate(geek_id="c", match_score=40, resume_file=""),
    ])
    assert stats == {
        "candidate_count": 3,
        "passed_count": 2,
        "greeted_count": 1,
        "resume_count": 1,
    }


def test_corrupt_candidate_snapshot_raises_instead_of_returning_empty():
    with tempfile.TemporaryDirectory() as tmpdir:
        path = Path(tmpdir) / "candidates_all.json"
        path.write_text("{broken", encoding="utf-8")
        try:
            workbench_data.list_candidates(path)
        except (json.JSONDecodeError, ValueError):
            pass
        else:
            raise AssertionError("损坏候选人数据不能伪装成空列表")
