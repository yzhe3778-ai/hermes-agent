#!/usr/bin/env python3
"""Run the isolated, fixture-only Douyin lead acquisition acceptance flow.

This harness never opens Douyin, never loads a real browser profile, and never
uses MediaCrawler network access. It exercises the same durable domain and
storage boundaries with repository fixtures and fake adapters, then writes a
redacted evidence document suitable for release checks.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from plugins.douyin_lead.adapters.fake_collector import FakeCollectorAdapter
from plugins.douyin_lead.config import DouyinLeadConfig
from plugins.douyin_lead.domain.collection_runner import CollectionRunner
from plugins.douyin_lead.domain.drafts import (
    DraftCandidate,
    DraftGenerationInput,
    DraftGenerationResult,
)
from plugins.douyin_lead.domain.knowledge import KnowledgeStore
from plugins.douyin_lead.domain.reply_actions import (
    BrowserDispatchResult,
    BrowserTargetSnapshot,
    BrowserVerificationResult,
    ReplyActionError,
    ReplyActionService,
)
from plugins.douyin_lead.domain.scoring import LeadAnalysis, LeadAnalysisInput
from plugins.douyin_lead.domain.service import DouyinLeadService
from plugins.douyin_lead.storage.database import DouyinLeadDatabase
from plugins.douyin_lead.storage.raw_evidence import RawEvidenceStore
from plugins.douyin_lead.storage.repositories import AuditEventRepository


WORKSPACE_ID = "fixture-workspace"
FIXTURE_PATH = (
    REPO_ROOT
    / "plugins"
    / "douyin_lead"
    / "tests"
    / "fixtures"
    / "mediacrawler"
    / "douyin-search.jsonl"
)
REPLY_TEXT = "可以先说说您更关注材质、隔音还是预算，我可以按空间需求整理选型建议。"
PUBLIC_FIXTURE_TEXT = (
    "请问可以做全屋木门方案吗？",
    "想了解一下环保等级",
    REPLY_TEXT,
    "viewer-hash-1",
    "viewer-hash-2",
    "creator-hash-1",
)
SENSITIVE_PATTERNS = (
    re.compile(r"(?i)\bbearer\s+[a-z0-9._~+/=-]+"),
    re.compile(
        r"(?i)(?:cookie|authorization|access[_-]?token|password|client[_-]?secret)\s*[:=]"
    ),
    re.compile(r"(?i)\bwss?://"),
    re.compile(r"/Users/[^/\s]+"),
)


class FixtureAssertionError(RuntimeError):
    def __init__(self, check_name: str) -> None:
        super().__init__(check_name)
        self.check_name = check_name


@dataclass
class CheckRecorder:
    items: list[dict[str, Any]]

    def require(self, name: str, condition: bool) -> None:
        passed = bool(condition)
        self.items.append({"name": name, "passed": passed})
        if not passed:
            raise FixtureAssertionError(name)


class FixtureAnalysisAgent:
    """Deterministic stand-in for the profile-backed Hermes analysis agent."""

    def __init__(self) -> None:
        self.calls = 0

    def analyze(self, request: LeadAnalysisInput) -> LeadAnalysis:
        self.calls += 1
        if request.source_kind != "comment":
            raise ValueError("fixture analysis accepts comments only")
        return LeadAnalysis.from_mapping(
            {
                "intentScore": 84,
                "intentLabels": ["explicit_need", "product_question"],
                "riskLabels": [],
                "rationale": "公开评论表达了明确的产品方案需求。",
            },
            model_ref="fixture-agent/analysis-v1",
        )


class FixtureDraftAgent:
    """Deterministic, knowledge-bound stand-in for draft generation."""

    def __init__(self) -> None:
        self.calls = 0

    def generate(self, request: DraftGenerationInput) -> DraftGenerationResult:
        self.calls += 1
        if len(request.knowledge_snippets) != 1:
            raise ValueError("fixture draft requires one knowledge snapshot")
        reference = request.knowledge_snippets[0]
        return DraftGenerationResult(
            candidate=DraftCandidate(
                text=REPLY_TEXT,
                knowledge_ref_ids=(reference.id,),
                factual_claims=("可根据空间需求提供木门选型建议。",),
                policy_findings=(),
            ),
            model_ref="fixture-agent/draft-v1",
        )


class FixtureDesktopBrowser:
    """At-most-once fake for the verified Desktop webview boundary."""

    def __init__(
        self,
        *,
        dispatch_outcome: Literal["unknown", "verified"] | None,
        verify_outcome: Literal["unknown", "verified"],
    ) -> None:
        self.calls: list[str] = []
        self.dispatch_count = 0
        self.verify_count = 0
        self.dispatch_outcome = dispatch_outcome
        self.verify_outcome = verify_outcome

    def inspect(self, action) -> BrowserTargetSnapshot:
        self.calls.append("inspect")
        return BrowserTargetSnapshot(
            risk_code=None,
            snapshot_version="fixture-snapshot-1",
            target_fingerprint=action.target_fingerprint,
            url=action.target_url,
        )

    def dispatch(
        self, action, *, reply_text: str, snapshot_version: str
    ) -> BrowserDispatchResult:
        if reply_text != REPLY_TEXT:
            raise ValueError("reply binding changed")
        self.calls.append("dispatch")
        self.dispatch_count += 1
        verification = (
            BrowserVerificationResult(
                final_url=action.target_url,
                outcome=self.dispatch_outcome,
                target_fingerprint=action.target_fingerprint,
            )
            if self.dispatch_outcome is not None
            else None
        )
        return BrowserDispatchResult(
            dispatched=True,
            final_url=action.target_url,
            input_verified=True,
            snapshot_version=snapshot_version,
            target_fingerprint=action.target_fingerprint,
            verification=verification,
        )

    def verify(self, action, *, reply_text: str) -> BrowserVerificationResult:
        if reply_text != REPLY_TEXT:
            raise ValueError("reply binding changed")
        self.calls.append("verify")
        self.verify_count += 1
        return BrowserVerificationResult(
            final_url=action.target_url,
            outcome=self.verify_outcome,
            target_fingerprint=action.target_fingerprint,
        )


def _query() -> dict[str, Any]:
    return {
        "comments_per_work": 20,
        "excluded_keywords": [],
        "keywords": ["木门", "装修"],
        "language": "zh-CN",
        "poc": True,
        "reply_tone": "专业、克制",
        "target_audience": "公开评论中的装修需求用户",
        "works_limit": 3,
    }


def _database_counts(database: DouyinLeadDatabase) -> dict[str, int]:
    tables = ("content_items", "comments", "leads", "reply_drafts", "reply_actions")
    with database.connection() as connection:
        return {
            table: int(
                connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            )
            for table in tables
        }


def _run_scenario(
    scenario_root: Path,
    *,
    ambiguous: bool,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    checks = CheckRecorder([])
    hermes_home = scenario_root / "hermes-home"
    electron_user_data = scenario_root / "electron-user-data"
    plugin_root = hermes_home / "douyin-lead"
    knowledge_root = scenario_root / "knowledge"
    for directory in (hermes_home, electron_user_data, plugin_root, knowledge_root):
        directory.mkdir(parents=True, exist_ok=True)

    previous_home = os.environ.get("HERMES_HOME")
    os.environ["HERMES_HOME"] = str(hermes_home)
    try:
        (knowledge_root / "product.md").write_text(
            "# 产品说明\n\n可根据空间需求提供木门选型建议。",
            encoding="utf-8",
        )
        database = DouyinLeadDatabase(plugin_root / "douyin_lead.db")
        database.initialize()
        knowledge = KnowledgeStore((knowledge_root,))
        draft_agent = FixtureDraftAgent()
        service = DouyinLeadService(
            database=database,
            config=DouyinLeadConfig(),
            draft_adapter=draft_agent,
            knowledge_store=knowledge,
        )
        collector = FakeCollectorAdapter(FIXTURE_PATH, complete_immediately=True)

        job = service.create_job(WORKSPACE_ID, kind="keyword_search", query=_query())
        queued = service.start_job(WORKSPACE_ID, job.id)
        completed = CollectionRunner(
            database=database,
            collector=collector,
            evidence=RawEvidenceStore(plugin_root / "raw"),
            owner_id="fixture-runner-primary",
        ).run_once(job_id=queued.id, workspace_id=WORKSPACE_ID)
        checks.require("collection completed", completed.status == "completed")
        checks.require("one work accepted", completed.counts["works_accepted"] == 1)
        checks.require(
            "two comments accepted", completed.counts["comments_accepted"] == 2
        )

        replay_job = service.create_job(
            WORKSPACE_ID, kind="keyword_search", query=_query()
        )
        replay_queued = service.start_job(WORKSPACE_ID, replay_job.id)
        replay = CollectionRunner(
            database=database,
            collector=collector,
            evidence=RawEvidenceStore(plugin_root / "raw"),
            owner_id="fixture-runner-replay",
        ).run_once(job_id=replay_queued.id, workspace_id=WORKSPACE_ID)
        counts_after_replay = _database_counts(database)
        checks.require("replay completed", replay.status == "completed")
        checks.require(
            "replay accepted no new work", replay.counts["works_accepted"] == 0
        )
        checks.require(
            "replay deduplicated comments", replay.counts["comments_duplicate"] == 2
        )
        checks.require(
            "one unique work remains", counts_after_replay["content_items"] == 1
        )
        checks.require(
            "two unique comments remain", counts_after_replay["comments"] == 2
        )

        unscored = service.list_unscored_evidence(WORKSPACE_ID, limit=10)
        checks.require("public evidence is available for analysis", len(unscored) == 2)
        selected = unscored[0]
        content = selected["contentItem"]
        analysis_agent = FixtureAnalysisAgent()
        analysis = analysis_agent.analyze(
            LeadAnalysisInput(
                source_id=selected["id"],
                source_kind="comment",
                source_text=selected["text"],
                author_label=selected["authorLabel"],
                content_title=content["title"],
                content_url=content["url"],
                target_keywords=("木门", "装修"),
            )
        )
        lead = service.submit_analysis(
            WORKSPACE_ID,
            source_id=selected["id"],
            source_kind="comment",
            analysis=analysis,
        )
        checks.require(
            "analysis created one candidate lead", lead.status == "candidate"
        )
        checks.require("analysis ran once", analysis_agent.calls == 1)

        lead = service.update_lead_status(
            WORKSPACE_ID, lead.id, status="qualified"
        )
        checks.require(
            "human review qualified the lead", lead.status == "qualified"
        )

        knowledge_item = knowledge.list_items()[0]
        draft = service.generate_draft(
            WORKSPACE_ID,
            lead.id,
            knowledge_ids=(knowledge_item.id,),
            language="zh-CN",
            tone="专业、克制",
        )
        checks.require("draft needs content review", draft.status == "needs_review")
        checks.require("draft agent ran once", draft_agent.calls == 1)
        approved_draft = service.review_draft(
            WORKSPACE_ID, draft.id, decision="approved"
        )
        checks.require(
            "draft content was approved", approved_draft.status == "approved"
        )

        reply_service = ReplyActionService(database)
        prepared = reply_service.prepare_for_draft(
            workspace_id=WORKSPACE_ID,
            draft_id=approved_draft.id,
            task_id=lead.id,
            run_id=approved_draft.id,
        )
        approved_action = reply_service.request_approval(
            workspace_id=WORKSPACE_ID,
            action_id=prepared.action_id,
            expires_in_seconds=300,
            actor="fixture-user",
        )
        checks.require(
            "external action approval is separate", bool(approved_action.approval_id)
        )
        browser = FixtureDesktopBrowser(
            dispatch_outcome="unknown" if ambiguous else None,
            verify_outcome="unknown" if ambiguous else "verified",
        )
        executed = reply_service.execute(
            workspace_id=WORKSPACE_ID,
            action_id=approved_action.action_id,
            task_id=approved_action.task_id,
            run_id=approved_action.run_id,
            adapter=browser,
        )
        checks.require("exactly one dispatch occurred", browser.dispatch_count == 1)

        retry_code: str | None = None
        if ambiguous:
            checks.require(
                "ambiguous dispatch became unknown", executed.status == "unknown"
            )
            try:
                reply_service.execute(
                    workspace_id=WORKSPACE_ID,
                    action_id=approved_action.action_id,
                    task_id=approved_action.task_id,
                    run_id=approved_action.run_id,
                    adapter=browser,
                )
            except ReplyActionError as error:
                retry_code = error.code
            checks.require(
                "execute retry was rejected", retry_code == "ACTION_ALREADY_DISPATCHED"
            )
            first_verify = reply_service.verify(
                workspace_id=WORKSPACE_ID,
                action_id=approved_action.action_id,
                adapter=browser,
            )
            final = reply_service.verify(
                workspace_id=WORKSPACE_ID,
                action_id=approved_action.action_id,
                adapter=browser,
            )
            checks.require(
                "verification remains read only", browser.dispatch_count == 1
            )
            checks.require(
                "two retry clicks called verify only", browser.verify_count == 2
            )
            checks.require(
                "first retry remained unknown", first_verify.status == "unknown"
            )
            checks.require(
                "final ambiguous state remained unknown", final.status == "unknown"
            )
        else:
            checks.require(
                "dispatch is distinct from platform verification",
                executed.status == "dispatched",
            )
            final = reply_service.verify(
                workspace_id=WORKSPACE_ID,
                action_id=approved_action.action_id,
                adapter=browser,
            )
            checks.require(
                "platform readback verified the action", final.status == "verified"
            )
            checks.require(
                "verification did not dispatch again", browser.dispatch_count == 1
            )

        action_audits = AuditEventRepository(database).list_for_target(
            WORKSPACE_ID, approved_action.action_id
        )
        audit_actions = [event.action for event in action_audits]
        checks.require(
            "target verification was audited",
            "reply_action.target_verified" in audit_actions,
        )
        checks.require(
            "dispatch claim was audited",
            "reply_action.dispatch_claimed" in audit_actions,
        )
        expected_final_audit = (
            "reply_action.unknown" if ambiguous else "reply_action.verified"
        )
        checks.require(
            "platform outcome was audited", expected_final_audit in audit_actions
        )

        final_counts = _database_counts(database)
        checks.require("one lead persisted", final_counts["leads"] == 1)
        checks.require(
            "one reviewed draft persisted", final_counts["reply_drafts"] == 1
        )
        checks.require("one reply action persisted", final_counts["reply_actions"] == 1)

        evidence = {
            "analysis": {
                "agentCalls": analysis_agent.calls,
                "intentScore": lead.intent_score,
                "leadStatus": lead.status,
                "modelRef": analysis.model_ref,
            },
            "audit": {"actions": audit_actions},
            "browser": {
                "callOrder": browser.calls,
                "dispatchCount": browser.dispatch_count,
                "verifyCount": browser.verify_count,
            },
            "collection": {
                "commentsAccepted": completed.counts["comments_accepted"],
                "jobStatus": completed.status,
                "recordsSeen": completed.counts["records_seen"],
                "worksAccepted": completed.counts["works_accepted"],
            },
            "dedupeReplay": {
                "commentsDuplicate": replay.counts["comments_duplicate"],
                "jobStatus": replay.status,
                "uniqueComments": final_counts["comments"],
                "uniqueWorks": final_counts["content_items"],
                "worksDuplicate": 1 - replay.counts["works_accepted"],
            },
            "draft": {
                "approvalStatus": approved_draft.status,
                "generationStatus": draft.status,
                "knowledgeRefCount": len(draft.knowledge_refs),
                "modelRef": draft.model_ref,
                "textSha256": draft.text_sha256,
            },
            "isolation": {
                "electronUserData": "isolated",
                "hermesHome": "isolated",
                "productionStateTouched": False,
            },
            "reply": {
                "approvalCreated": bool(approved_action.approval_id),
                "executeRetryCode": retry_code,
                "finalStatus": final.status,
                "initialPostDispatchStatus": executed.status,
            },
            "storage": {
                "contentItems": final_counts["content_items"],
                "leads": final_counts["leads"],
                "replyActions": final_counts["reply_actions"],
                "replyDrafts": final_counts["reply_drafts"],
            },
        }
        return evidence, checks.items
    finally:
        if previous_home is None:
            os.environ.pop("HERMES_HOME", None)
        else:
            os.environ["HERMES_HOME"] = previous_home


def _redaction_hits(evidence: dict[str, Any]) -> list[str]:
    serialized = json.dumps(evidence, ensure_ascii=False, sort_keys=True)
    hits = [
        f"pattern-{index}"
        for index, pattern in enumerate(SENSITIVE_PATTERNS)
        if pattern.search(serialized)
    ]
    hits.extend(
        f"fixture-value-{index}"
        for index, value in enumerate(PUBLIC_FIXTURE_TEXT)
        if value in serialized
    )
    return hits


def run_fixture(workspace_root: Path) -> dict[str, Any]:
    workspace_root.mkdir(parents=True, exist_ok=True)
    verified, verified_checks = _run_scenario(
        workspace_root / "verified", ambiguous=False
    )
    ambiguous, ambiguous_checks = _run_scenario(
        workspace_root / "ambiguous", ambiguous=True
    )
    evidence: dict[str, Any] = {
        "ambiguousFlow": ambiguous,
        "assertions": [*verified_checks, *ambiguous_checks],
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "mode": "fixture",
        "schemaVersion": "1.0",
        "verifiedFlow": verified,
    }
    hits = _redaction_hits(evidence)
    evidence["redaction"] = {"matchCount": len(hits), "passed": not hits}
    evidence["verdict"] = (
        "PASS"
        if not hits and all(item["passed"] for item in evidence["assertions"])
        else "FAIL"
    )
    return evidence


def _write_evidence(path: Path, evidence: dict[str, Any]) -> None:
    path = path.expanduser().resolve(strict=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run the isolated fixture-only Douyin lead acceptance flow."
    )
    parser.add_argument("--mode", choices=("fixture",), default="fixture")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--workspace",
        type=Path,
        help="Optional empty directory for inspecting the isolated runtime after the run.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    evidence: dict[str, Any]
    try:
        if args.workspace is not None:
            workspace = args.workspace.expanduser().resolve(strict=False)
            if workspace.exists() and any(workspace.iterdir()):
                raise FixtureAssertionError("workspace must be empty")
            evidence = run_fixture(workspace)
        else:
            with tempfile.TemporaryDirectory(
                prefix="hermes-douyin-lead-e2e-"
            ) as temporary:
                evidence = run_fixture(Path(temporary))
    except FixtureAssertionError as error:
        evidence = {
            "assertions": [{"name": error.check_name, "passed": False}],
            "failureCode": "FIXTURE_ASSERTION_FAILED",
            "generatedAt": datetime.now(timezone.utc).isoformat(),
            "mode": "fixture",
            "redaction": {"matchCount": 0, "passed": True},
            "schemaVersion": "1.0",
            "verdict": "FAIL",
        }
    except Exception as error:  # pragma: no cover - exercised by CLI failure handling
        evidence = {
            "assertions": [],
            "failureCode": f"FIXTURE_RUNTIME_{type(error).__name__.upper()}",
            "generatedAt": datetime.now(timezone.utc).isoformat(),
            "mode": "fixture",
            "redaction": {"matchCount": 0, "passed": True},
            "schemaVersion": "1.0",
            "verdict": "FAIL",
        }
    _write_evidence(args.output, evidence)
    return 0 if evidence["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
