
from pathlib import Path

import pytest

from plugins.douyin_lead.domain.scoring import configure_runtime_analysis_adapter
from plugins.douyin_lead.domain.service import DouyinLeadService, DouyinLeadServiceError
from plugins.douyin_lead.storage.database import DouyinLeadDatabase
from plugins.douyin_lead.storage.repositories import (
    AnalysisRunRepository,
    CollectionJobRepository,
    CommentInsightRepository,
    EvidenceRepository,
    InsightReviewRepository,
)


@pytest.fixture
def service(tmp_path: Path) -> DouyinLeadService:
    database = DouyinLeadDatabase(tmp_path / "douyin_lead.db")
    database.initialize()
    return DouyinLeadService(database=database)


def _seed_completed_job(service: DouyinLeadService, *, research_mode: str = "collect_and_analyze") -> str:
    job = service.create_job(
        "local-default",
        kind="keyword_search",
        query={
            "comments_per_work": 20,
            "excluded_keywords": [],
            "keywords": ["木门 装修"],
            "language": "zh-CN",
            "poc": True,
            "reply_tone": "helpful",
            "research_mode": research_mode,
            "target_audience": "装修用户",
            "works_limit": 3,
        },
    )
    jobs = CollectionJobRepository(service.database)
    jobs.transition(job.id, expected="draft", target="queued")
    jobs.transition(job.id, expected="queued", target="running")
    evidence = EvidenceRepository(service.database)
    content, _ = evidence.put_content_item(
        workspace_id="local-default",
        platform="douyin",
        platform_item_id="work-analysis-1",
        url="https://www.douyin.com/video/work-analysis-1",
        author_id="creator-1",
        author_label="作者",
        title="木门怎么选",
    )
    comment, _ = evidence.put_comment(
        workspace_id="local-default",
        content_item_id=content.id,
        platform="douyin",
        platform_comment_id="comment-analysis-1",
        author_id="viewer-1",
        author_label="求购用户",
        text="预算三万元，想买一个，求推荐什么款合适？",
        canonical_hash="hash-analysis-1",
    )
    with service.database.transaction() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO collection_job_content_items(
                collection_job_id, workspace_id, content_item_id, created_at
            ) VALUES (?, ?, ?, ?)
            """,
            (job.id, "local-default", content.id, content.created_at),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO collection_job_comments(
                collection_job_id, workspace_id, comment_id, created_at
            ) VALUES (?, ?, ?, ?)
            """,
            (job.id, "local-default", comment.id, comment.created_at),
        )
    jobs.transition(job.id, expected="running", target="completed")
    return job.id


def test_analysis_run_keeps_independent_results_for_same_comment(service: DouyinLeadService) -> None:
    job_id = _seed_completed_job(service)

    first = service.create_analysis_run("local-default", job_id, trigger_kind="manual")
    first = service.execute_analysis_run("local-default", first.id)
    second = service.create_analysis_run(
        "local-default",
        job_id,
        trigger_kind="reanalysis",
        model_ref="deterministic/v2",
    )
    second = service.execute_analysis_run("local-default", second.id)

    insights = CommentInsightRepository(service.database)
    first_items, _ = insights.list("local-default", analysis_run_id=first.id, limit=20)
    second_items, _ = insights.list("local-default", analysis_run_id=second.id, limit=20)

    assert first.status == "completed"
    assert second.status == "completed"
    assert len(first_items) == 1
    assert len(second_items) == 1
    assert first_items[0].comment_id == second_items[0].comment_id
    assert first_items[0].id != second_items[0].id
    assert first.model_ref != second.model_ref or first.id != second.id


def test_insight_reviews_are_append_only_and_preserve_ai_original(service: DouyinLeadService) -> None:
    job_id = _seed_completed_job(service)
    run = service.create_analysis_run("local-default", job_id, trigger_kind="manual")
    run = service.execute_analysis_run("local-default", run.id)
    insights, _ = service.list_comment_insights(
        "local-default", analysis_run_id=run.id, limit=10
    )
    insight_id = insights[0]["id"]

    detail = service.append_insight_review(
        "local-default",
        insight_id,
        demand_type="budget_inquiry",
        is_real_demand=True,
        note="人工确认是预算询价",
    )
    reviews = InsightReviewRepository(service.database).list_for_insight(
        "local-default", insight_id
    )

    assert detail["aiInsight"]["demandType"]
    assert detail["effectiveInsight"]["demandType"] == "budget_inquiry"
    assert detail["effectiveInsight"]["reviewNote"] == "人工确认是预算询价"
    assert len(reviews) == 1
    with pytest.raises(Exception):
        with service.database.transaction() as conn:
            conn.execute(
                "UPDATE insight_reviews SET note = 'mutated' WHERE id = ?",
                (reviews[0].id,),
            )


def test_collect_only_skips_automatic_after_collection_analysis(service: DouyinLeadService) -> None:
    job_id = _seed_completed_job(service, research_mode="collect_only")
    job = service.get_job("local-default", job_id)

    created = service.analyze_collection_job(job, trigger_kind="after_collection")
    runs = AnalysisRunRepository(service.database).list(
        "local-default", collection_job_id=job_id, limit=10
    )

    assert created == 0
    assert runs == []


def test_manual_analysis_can_start_after_collect_only(service: DouyinLeadService) -> None:
    job_id = _seed_completed_job(service, research_mode="collect_only")
    job = service.get_job("local-default", job_id)

    created = service.analyze_collection_job(job, trigger_kind="manual")
    runs = service.list_analysis_runs("local-default", collection_job_id=job_id)

    assert created == 1
    assert len(runs) == 1
    assert runs[0].status == "completed"


def test_analysis_truncates_oversized_public_context_instead_of_stranding_run(
    service: DouyinLeadService,
) -> None:
    job_id = _seed_completed_job(service)
    with service.database.transaction() as conn:
        conn.execute(
            "UPDATE content_items SET title = ? WHERE platform_item_id = ?",
            ("超长公开作品标题" * 100, "work-analysis-1"),
        )

    run = service.create_analysis_run("local-default", job_id, trigger_kind="manual")
    finished = service.execute_analysis_run("local-default", run.id)

    assert finished.status == "completed"
    assert finished.analyzed_count == 1
    assert finished.failed_count == 0


def test_configured_llm_failure_does_not_persist_rule_score_as_ai(
    service: DouyinLeadService,
) -> None:
    class FailingAnalysisAdapter:
        model_ref = "fake/llm"

        def analyze(self, _evidence):
            raise RuntimeError("model unavailable")

    job_id = _seed_completed_job(service)
    baseline = service.create_analysis_run(
        "local-default", job_id, trigger_kind="manual"
    )
    baseline = service.execute_analysis_run("local-default", baseline.id)
    configure_runtime_analysis_adapter(FailingAnalysisAdapter())
    try:
        run = service.create_analysis_run(
            "local-default", job_id, trigger_kind="manual"
        )
        finished = service.execute_analysis_run("local-default", run.id)
    finally:
        configure_runtime_analysis_adapter(None)

    insights, _ = service.list_comment_insights(
        "local-default", analysis_run_id=run.id, limit=10
    )
    leads, _ = service.list_job_results(
        "local-default", job_id, kind="leads", cursor=None, limit=10
    )

    assert baseline.model_ref == "deterministic/v1"
    assert finished.model_ref == "fake/llm"
    assert finished.status == "failed"
    assert finished.analyzed_count == 0
    assert finished.failed_count == 1
    assert insights == []
    assert leads[0]["analysisModelRef"] == "deterministic/v1"


def test_unhandled_analysis_error_finishes_run_as_failed(
    service: DouyinLeadService, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_id = _seed_completed_job(service)
    run = service.create_analysis_run("local-default", job_id, trigger_kind="manual")

    def fail_listing(*_args, **_kwargs):
        raise RuntimeError("database read failed")

    monkeypatch.setattr(service.evidence, "list_job_comments", fail_listing)

    with pytest.raises(DouyinLeadServiceError) as captured:
        service.execute_analysis_run("local-default", run.id)

    failed = service.get_analysis_run("local-default", run.id)
    assert captured.value.code == "ANALYSIS_FAILED"
    assert failed.status == "failed"
    assert failed.error_code == "ANALYSIS_FAILED"


def test_after_collection_reuses_existing_active_run(service: DouyinLeadService) -> None:
    job_id = _seed_completed_job(service)

    first = service.create_analysis_run(
        "local-default", job_id, trigger_kind="after_collection"
    )
    second = service.create_analysis_run(
        "local-default", job_id, trigger_kind="after_collection"
    )

    assert second.id == first.id
    runs = service.list_analysis_runs("local-default", collection_job_id=job_id)
    assert len(runs) == 1
