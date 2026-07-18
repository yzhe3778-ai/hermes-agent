import hashlib
from pathlib import Path

import pytest

from plugins.douyin_lead.domain.drafts import (
    DraftCandidate,
    DraftGenerationInput,
    DraftGenerationResult,
    DraftValidationError,
    GroundedDraftService,
)
from plugins.douyin_lead.domain.knowledge import KnowledgeError, KnowledgeStore
from plugins.douyin_lead.domain.service import DouyinLeadService, DouyinLeadServiceError
from plugins.douyin_lead.storage.database import DouyinLeadDatabase
from plugins.douyin_lead.storage.repositories import (
    AuditEventRepository,
    EvidenceRepository,
)


def _candidate(**overrides) -> DraftCandidate:
    values = {
        "factual_claims": ("可根据空间需求提供木门选型建议。",),
        "knowledge_ref_ids": ("kb:product",),
        "policy_findings": (),
        "text": "可以先说说你更关注隔音、材质还是预算，我可以按你的空间需求整理选型建议。",
    }
    values.update(overrides)
    return DraftCandidate(**values)


def test_factual_claims_require_knowledge_references() -> None:
    with pytest.raises(DraftValidationError, match="knowledge reference"):
        _candidate(knowledge_ref_ids=()).validate(
            available_knowledge_ids={"kb:product"},
            prohibited_phrases=(),
        )


def test_unknown_refs_and_prohibited_phrases_are_rejected() -> None:
    with pytest.raises(DraftValidationError, match="unknown knowledge"):
        _candidate(knowledge_ref_ids=("kb:missing",)).validate(
            available_knowledge_ids={"kb:product"},
            prohibited_phrases=(),
        )

    with pytest.raises(DraftValidationError, match="prohibited phrase"):
        _candidate(text="加微信，我保证百分百有效。", factual_claims=()).validate(
            available_knowledge_ids={"kb:product"},
            prohibited_phrases=("加微信", "百分百"),
        )


def test_draft_generation_input_revalidates_bounded_model_context() -> None:
    with pytest.raises(DraftValidationError, match="language"):
        DraftGenerationInput(
            lead_id="lead-1",
            source_text="想了解木门报价。",
            author_label="准备装修的小林",
            content_title="全屋木门怎么选",
            content_url="https://www.douyin.com/video/7420001",
            language="z" * 21,
            tone="helpful",
            knowledge_snippets=(),
        )


class FakeDraftAdapter:
    def __init__(self, candidate: DraftCandidate) -> None:
        self.candidate = candidate
        self.last_input = None

    def generate(self, request):
        self.last_input = request
        return DraftGenerationResult(
            candidate=self.candidate, model_ref="fake-provider/fake-model"
        )


@pytest.fixture
def database(tmp_path: Path) -> DouyinLeadDatabase:
    value = DouyinLeadDatabase(tmp_path / "douyin_lead.db")
    value.initialize()
    return value


def _seed_lead(evidence: EvidenceRepository):
    content, _ = evidence.put_content_item(
        workspace_id="local-default",
        platform="douyin",
        platform_item_id="7420001",
        url="https://www.douyin.com/video/7420001",
        author_id="creator-1",
        author_label="木门工厂老周",
        title="全屋木门怎么选",
    )
    comment, _ = evidence.put_comment(
        workspace_id="local-default",
        content_item_id=content.id,
        platform="douyin",
        platform_comment_id="comment-1",
        author_id="viewer-1",
        author_label="准备装修的小林",
        text="最近在装修，想了解木门怎么选。",
        canonical_hash="comment-hash-1",
    )
    lead = evidence.create_lead(
        workspace_id="local-default",
        source_kind="comment",
        source_id=comment.id,
        intent_score=78,
        intent_labels=["explicit_need"],
        risk_labels=[],
        rationale="用户明确表达装修和选型需求。",
    )
    return lead, comment, content


def test_grounded_draft_persists_snapshot_hash_model_and_review_state(
    database: DouyinLeadDatabase,
    tmp_path: Path,
) -> None:
    knowledge_root = tmp_path / "knowledge"
    knowledge_root.mkdir()
    (knowledge_root / "product.md").write_text(
        "# 产品说明\n\n可根据空间需求提供木门选型建议。",
        encoding="utf-8",
    )
    knowledge = KnowledgeStore((knowledge_root,))
    item = knowledge.list_items()[0]
    candidate = _candidate(knowledge_ref_ids=(item.id,))
    adapter = FakeDraftAdapter(candidate)
    evidence = EvidenceRepository(database)
    lead, comment, content = _seed_lead(evidence)
    service = GroundedDraftService(
        adapter=adapter,
        evidence=evidence,
        knowledge=knowledge,
        prohibited_phrases=("加微信", "百分百"),
    )

    draft = service.generate(
        workspace_id="local-default",
        lead=lead,
        source_text=comment.text,
        author_label=comment.author_label,
        content_title=content.title,
        content_url=content.url,
        knowledge_ids=(item.id,),
        language="zh-CN",
        tone="helpful",
    )

    assert draft.status == "needs_review"
    assert draft.model_ref == "fake-provider/fake-model"
    assert (
        draft.text_sha256 == hashlib.sha256(candidate.text.encode("utf-8")).hexdigest()
    )
    assert draft.knowledge_refs == [
        {"id": item.id, "label": "product.md", "version": item.version}
    ]
    assert adapter.last_input.source_text == comment.text
    assert adapter.last_input.knowledge_snippets[0].text.startswith("# 产品说明")


def test_knowledge_store_rejects_unknown_ids(tmp_path: Path) -> None:
    root = tmp_path / "knowledge"
    root.mkdir()
    (root / "product.md").write_text("有效知识。", encoding="utf-8")
    knowledge = KnowledgeStore((root,))

    with pytest.raises(KnowledgeError, match="not found"):
        knowledge.snapshot(("kb:missing",))


def test_typed_draft_submission_is_local_review_state_and_audited(
    database: DouyinLeadDatabase,
    tmp_path: Path,
) -> None:
    root = tmp_path / "knowledge"
    root.mkdir()
    (root / "product.md").write_text(
        "可根据空间需求提供木门选型建议。", encoding="utf-8"
    )
    knowledge = KnowledgeStore((root,))
    item = knowledge.list_items()[0]
    evidence = EvidenceRepository(database)
    lead, _, _ = _seed_lead(evidence)
    service = DouyinLeadService(database=database, knowledge_store=knowledge)

    draft = service.save_submitted_draft(
        "local-default",
        lead.id,
        candidate=_candidate(knowledge_ref_ids=(item.id,)),
        knowledge_ids=(item.id,),
    )

    audit = AuditEventRepository(database).list_for_target("local-default", draft.id)
    assert draft.status == "needs_review"
    assert draft.model_ref == "hermes-agent/typed-submission"
    assert [event.action for event in audit] == ["reply_draft.submitted"]
    assert audit[0].result == "needs_review"


def test_content_review_and_revision_never_create_an_external_action(
    database: DouyinLeadDatabase,
    tmp_path: Path,
) -> None:
    root = tmp_path / "knowledge"
    root.mkdir()
    (root / "product.md").write_text(
        "可根据空间需求提供木门选型建议。", encoding="utf-8"
    )
    knowledge = KnowledgeStore((root,))
    item = knowledge.list_items()[0]
    evidence = EvidenceRepository(database)
    lead, _, _ = _seed_lead(evidence)
    service = DouyinLeadService(database=database, knowledge_store=knowledge)
    original = service.save_submitted_draft(
        "local-default",
        lead.id,
        candidate=_candidate(knowledge_ref_ids=(item.id,)),
        knowledge_ids=(item.id,),
    )

    approved = service.review_draft("local-default", original.id, decision="approved")
    revision = service.revise_draft(
        "local-default",
        approved.id,
        text="可以先告诉我空间、预算和隔音需求，我再帮您梳理选型方向。",
    )

    assert approved.status == "approved"
    assert evidence.get_reply_draft("local-default", original.id).status == "superseded"
    assert revision.status == "needs_review"
    assert revision.id != original.id
    assert revision.text_sha256 != original.text_sha256
    assert revision.knowledge_refs == original.knowledge_refs
    assert "operator_edited_requires_grounding_review" in revision.policy_findings
    with database.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM reply_actions").fetchone()[0] == 0

    with pytest.raises(DouyinLeadServiceError) as repeated:
        service.review_draft("local-default", original.id, decision="approved")
    assert repeated.value.code == "INVALID_STATE_TRANSITION"
