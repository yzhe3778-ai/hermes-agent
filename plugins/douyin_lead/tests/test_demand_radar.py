from pathlib import Path

from plugins.douyin_lead.domain.service import DouyinLeadService, DouyinLeadServiceError
from plugins.douyin_lead.storage.database import DouyinLeadDatabase
from plugins.douyin_lead.storage.repositories import CollectionJobRepository, EvidenceRepository


WORKSPACE_ID = "local-default"


def _service(tmp_path: Path) -> DouyinLeadService:
    database = DouyinLeadDatabase(tmp_path / "douyin_lead.db")
    database.initialize()
    return DouyinLeadService(database=database)


def _completed_job(
    service: DouyinLeadService,
    *,
    suffix: str,
    comments: list[str],
) -> str:
    job = service.create_job(
        WORKSPACE_ID,
        kind="keyword_search",
        query={
            "comments_per_work": 20,
            "excluded_keywords": [],
            "keywords": ["木门 装修"],
            "language": "zh-CN",
            "poc": True,
            "reply_tone": "helpful",
            "research_mode": "collect_and_analyze",
            "target_audience": "装修用户",
            "works_limit": 3,
        },
    )
    jobs = CollectionJobRepository(service.database)
    jobs.transition(job.id, expected="draft", target="queued")
    jobs.transition(job.id, expected="queued", target="running")
    evidence = EvidenceRepository(service.database)
    content, _ = evidence.put_content_item(
        workspace_id=WORKSPACE_ID,
        platform="douyin",
        platform_item_id=f"radar-work-{suffix}",
        url=f"https://www.douyin.com/video/radar-work-{suffix}",
        author_id=f"creator-{suffix}",
        author_label="木门作者",
        title="木门预算怎么定",
    )
    with service.database.transaction() as conn:
        conn.execute(
            """
            INSERT INTO collection_job_content_items(
                collection_job_id, workspace_id, content_item_id, created_at
            ) VALUES (?, ?, ?, ?)
            """,
            (job.id, WORKSPACE_ID, content.id, content.created_at),
        )
    for index, text in enumerate(comments):
        comment, _ = evidence.put_comment(
            workspace_id=WORKSPACE_ID,
            content_item_id=content.id,
            platform="douyin",
            platform_comment_id=f"radar-comment-{suffix}-{index}",
            author_id=f"viewer-{suffix}-{index}",
            author_label=f"公开用户 {index + 1}",
            text=text,
            canonical_hash=f"radar-hash-{suffix}-{index}",
        )
        with service.database.transaction() as conn:
            conn.execute(
                """
                INSERT INTO collection_job_comments(
                    collection_job_id, workspace_id, comment_id, created_at
                ) VALUES (?, ?, ?, ?)
                """,
                (job.id, WORKSPACE_ID, comment.id, comment.created_at),
            )
    jobs.transition(job.id, expected="running", target="completed")
    return job.id


def _analyze(service: DouyinLeadService, job_id: str):
    run = service.create_analysis_run(WORKSPACE_ID, job_id, trigger_kind="manual")
    return service.execute_analysis_run(WORKSPACE_ID, run.id)


def test_radar_compares_completed_runs_and_keeps_evidence_traceable(tmp_path: Path) -> None:
    service = _service(tmp_path)
    first_job = _completed_job(
        service,
        suffix="first",
        comments=["预算三万元，想买一套木门，求推荐。"],
    )
    second_job = _completed_job(
        service,
        suffix="second",
        comments=[
            "预算三万元，想买一套木门，求推荐。",
            "预算五万元，最近装修，想问哪款合适？",
        ],
    )
    first = _analyze(service, first_job)
    second = _analyze(service, second_job)

    radar = service.get_demand_radar(
        WORKSPACE_ID, comparison_key=second.comparison_key
    )

    assert [item["analysisRunId"] for item in radar["includedRuns"]] == [
        first.id,
        second.id,
    ]
    topic = next(item for item in radar["topics"] if item["clusterKey"] == "budget_inquiry")
    assert topic["latest"]["supportCount"] == 2
    assert topic["latest"]["supportRate"] == 1.0
    assert topic["change"] == {"supportCountDelta": 1, "supportRateDelta": 0.0}
    assert topic["representativeEvidence"][0]["text"]
    assert topic["representativeEvidence"][0]["contentItem"]["url"].startswith(
        "https://www.douyin.com/video/"
    )


def test_radar_excludes_partial_and_taxonomy_mismatch_by_default(tmp_path: Path) -> None:
    service = _service(tmp_path)
    job_id = _completed_job(
        service,
        suffix="eligible",
        comments=["预算三万元，想买一套木门。"],
    )
    eligible = _analyze(service, job_id)

    partial = service.create_analysis_run(WORKSPACE_ID, job_id, trigger_kind="reanalysis")
    partial = service.analysis_runs.finish(
        WORKSPACE_ID,
        partial.id,
        status="partial",
        analyzed_count=0,
        failed_count=1,
        eligible_for_trend=False,
        error_code="ANALYSIS_INCOMPLETE",
        error_message="部分数据",
    )
    mismatched = service.create_analysis_run(
        WORKSPACE_ID,
        job_id,
        trigger_kind="reanalysis",
        taxonomy_version="demand-v2",
    )
    mismatched = service.analysis_runs.finish(
        WORKSPACE_ID,
        mismatched.id,
        status="completed",
        analyzed_count=1,
        failed_count=0,
        eligible_for_trend=True,
    )
    with service.database.transaction() as conn:
        conn.execute(
            "UPDATE analysis_runs SET comparison_key = ? WHERE id = ?",
            (eligible.comparison_key, mismatched.id),
        )

    radar = service.get_demand_radar(
        WORKSPACE_ID, comparison_key=eligible.comparison_key
    )

    assert [item["analysisRunId"] for item in radar["includedRuns"]] == [eligible.id]
    reasons = {item["analysisRunId"]: item["reason"] for item in radar["excludedRuns"]}
    assert reasons[partial.id] == "partial_analysis"
    assert reasons[mismatched.id] == "taxonomy_version_mismatch"


def test_review_rebuilds_cluster_without_mutating_ai_insight(tmp_path: Path) -> None:
    service = _service(tmp_path)
    job_id = _completed_job(
        service,
        suffix="review",
        comments=["预算三万元，想买一套木门。"],
    )
    run = _analyze(service, job_id)
    insight = service.comment_insights.list_for_run(WORKSPACE_ID, run.id)[0]

    service.append_insight_review(
        WORKSPACE_ID,
        insight.id,
        demand_type="comparison",
        is_real_demand=True,
        note="人工确认是选型比较",
    )
    radar = service.get_demand_radar(
        WORKSPACE_ID, comparison_key=run.comparison_key
    )

    assert service.comment_insights.get(WORKSPACE_ID, insight.id).demand_type == "budget_inquiry"
    assert [topic["clusterKey"] for topic in radar["topics"]] == ["comparison"]


def test_research_project_locks_sampling_scope(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path)
    project = service.create_research_project(
        WORKSPACE_ID,
        payload={
            "comments_per_work": 20,
            "excluded_keywords": ["广告"],
            "keywords": ["木门 装修"],
            "name": "木门装修需求",
            "source_kinds": ["keyword_search"],
            "works_limit": 3,
        },
    )
    empty_radar = service.get_demand_radar(
        WORKSPACE_ID, research_project_id=project.id
    )
    assert empty_radar["comparisonKey"] == f"project:{project.id}"
    assert empty_radar["researchProject"]["id"] == project.id
    assert empty_radar["includedRuns"] == []
    query = {
        "comments_per_work": 20,
        "excluded_keywords": ["广告"],
        "keywords": ["木门 装修"],
        "language": "zh-CN",
        "poc": True,
        "reply_tone": "helpful",
        "research_mode": "collect_and_analyze",
        "research_project_id": project.id,
        "target_audience": "装修用户",
        "works_limit": 3,
    }
    job = service.create_job(WORKSPACE_ID, kind="keyword_search", query=query)

    assert job.query["research_project_id"] == project.id

    mismatched = dict(query)
    mismatched["keywords"] = ["室内门"]
    try:
        service.create_job(WORKSPACE_ID, kind="keyword_search", query=mismatched)
    except DouyinLeadServiceError as exc:
        assert exc.code == "INVALID_REQUEST"
    else:  # pragma: no cover - protects the project-isolation invariant
        raise AssertionError("project keyword mismatch should be rejected")
