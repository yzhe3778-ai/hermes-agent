import json
from types import SimpleNamespace

import pytest

from plugins.douyin_lead.domain.scoring import (
    AnalysisValidationError,
    BoundedKnowledgeSnippet,
    DeterministicLeadIntelligenceAdapter,
    LeadAnalysis,
    LeadAnalysisInput,
    ProfileBackedLeadIntelligenceAdapter,
)


def _valid_analysis(**overrides):
    payload = {
        "intentScore": 82,
        "intentLabels": ["explicit_need", "budget_mentioned"],
        "riskLabels": [],
        "rationale": "用户明确说明需求和预算。",
    }
    payload.update(overrides)
    return payload


@pytest.mark.parametrize("score", [-1, 101, 1.5, "82"])
def test_analysis_rejects_out_of_range_or_non_integer_scores(score) -> None:
    with pytest.raises(AnalysisValidationError, match="intent score"):
        LeadAnalysis.from_mapping(_valid_analysis(intentScore=score))


def test_analysis_rejects_unknown_labels_and_missing_rationale() -> None:
    with pytest.raises(AnalysisValidationError, match="unknown intent label"):
        LeadAnalysis.from_mapping(
            _valid_analysis(intentLabels=["secret_profile_match"])
        )

    with pytest.raises(AnalysisValidationError, match="rationale"):
        LeadAnalysis.from_mapping(_valid_analysis(rationale="  "))


def test_deterministic_adapter_returns_the_same_explainable_score() -> None:
    adapter = DeterministicLeadIntelligenceAdapter()
    evidence = LeadAnalysisInput(
        source_id="comment-1",
        source_kind="comment",
        source_text="最近正在装修，想找全屋木门厂家，预算两万元，能给个方案吗？",
        author_label="准备装修的小林",
        content_title="全屋木门怎么选",
        content_url="https://www.douyin.com/video/7420001",
        target_keywords=("木门", "全屋定制"),
    )

    first = adapter.analyze(evidence)
    second = adapter.analyze(evidence)

    assert first == second
    assert first.intent_score >= 70
    assert "explicit_need" in first.intent_labels
    assert "budget_mentioned" in first.intent_labels
    assert first.rationale


def test_explicit_need_with_budget_crosses_the_high_intent_threshold() -> None:
    analysis = DeterministicLeadIntelligenceAdapter().analyze(
        LeadAnalysisInput(
            source_id="comment-strong-buying-intent",
            source_kind="comment",
            source_text="预算三万元，送老婆，想买一个，求推荐什么款合适？",
        )
    )

    assert analysis.intent_score >= 70
    assert {"explicit_need", "budget_mentioned"}.issubset(analysis.intent_labels)


class FakePluginLlm:
    def __init__(self) -> None:
        self.kwargs = None

    def complete_structured(self, **kwargs):
        self.kwargs = kwargs
        return SimpleNamespace(
            parsed=_valid_analysis(),
            provider="fake-provider",
            model="fake-model",
        )


def test_profile_adapter_sends_only_bounded_normalized_evidence() -> None:
    llm = FakePluginLlm()
    adapter = ProfileBackedLeadIntelligenceAdapter(
        llm,
        provider="custom:yunwu",
        model="gpt-5.6-luna",
    )
    evidence = LeadAnalysisInput(
        source_id="comment-1",
        source_kind="comment",
        source_text="想了解木门报价。",
        author_label="公开昵称",
        content_title="木门选购",
        content_url="https://www.douyin.com/video/7420001",
        target_keywords=("木门",),
        knowledge_snippets=(
            BoundedKnowledgeSnippet(
                id="kb:product",
                label="产品说明",
                version="sha256:test",
                text="支持按空间需求提供木门选型建议。",
            ),
        ),
    )

    analysis = adapter.analyze(evidence)

    assert analysis.model_ref == "fake-provider/fake-model"
    assert llm.kwargs["purpose"] == "douyin-lead-analysis"
    assert llm.kwargs["provider"] == "custom:yunwu"
    assert llm.kwargs["model"] == "gpt-5.6-luna"
    serialized = json.dumps(llm.kwargs["input"], ensure_ascii=False, default=str)
    assert "想了解木门报价" in serialized
    assert "支持按空间需求" in serialized
    assert "cookie" not in serialized.lower()
    assert "raw_ref" not in serialized.lower()
    assert "state.db" not in serialized.lower()
    assert llm.kwargs["max_tokens"] <= 1_500


def test_analysis_input_rejects_unbounded_evidence_and_knowledge() -> None:
    with pytest.raises(AnalysisValidationError, match="source text"):
        LeadAnalysisInput(
            source_id="comment-1",
            source_kind="comment",
            source_text="x" * 4_001,
        )

    snippets = tuple(
        BoundedKnowledgeSnippet(
            id=f"kb:{index}",
            label=f"知识 {index}",
            version="sha256:test",
            text="有效内容",
        )
        for index in range(9)
    )
    with pytest.raises(AnalysisValidationError, match="knowledge snippets"):
        LeadAnalysisInput(
            source_id="comment-1",
            source_kind="comment",
            source_text="有需求",
            knowledge_snippets=snippets,
        )

    with pytest.raises(AnalysisValidationError, match="target keywords"):
        LeadAnalysisInput(
            source_id="comment-1",
            source_kind="comment",
            source_text="想了解木门报价。",
            target_keywords=("木" * 201,),
        )
