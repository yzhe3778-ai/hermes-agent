from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from plugins.douyin_lead.domain.approvals import (
    ReplyTargetBinding,
    build_idempotency_key,
    build_target_fingerprint,
)
from plugins.douyin_lead.domain.reply_actions import (
    BrowserDispatchResult,
    BrowserTargetSnapshot,
    BrowserVerificationResult,
    ReplyActionError,
    ReplyActionService,
)
from plugins.douyin_lead.storage.database import DouyinLeadDatabase
from plugins.douyin_lead.storage.repositories import (
    DuplicateActionId,
    EvidenceRepository,
)


NOW = datetime(2026, 7, 18, 8, 0, tzinfo=timezone.utc)


class MutableClock:
    def __init__(self) -> None:
        self.value = NOW

    def __call__(self) -> datetime:
        return self.value


class FakeReplyBrowser:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.dispatch_count = 0
        self.inspect_result: BrowserTargetSnapshot | None = None
        self.dispatch_result = BrowserDispatchResult(
            dispatched=True,
            final_url="https://www.douyin.com/video/7420001",
            input_verified=True,
            snapshot_version="snapshot-1",
            target_fingerprint="",
            verification=None,
        )
        self.verify_result = BrowserVerificationResult(
            final_url="https://www.douyin.com/video/7420001",
            outcome="verified",
            target_fingerprint="",
        )

    def inspect(self, action) -> BrowserTargetSnapshot:
        self.calls.append("inspect")
        if self.inspect_result is not None:
            return self.inspect_result
        return BrowserTargetSnapshot(
            risk_code=None,
            snapshot_version="snapshot-1",
            target_fingerprint=action.target_fingerprint,
            url=action.target_url,
        )

    def dispatch(
        self, action, *, reply_text: str, snapshot_version: str
    ) -> BrowserDispatchResult:
        del reply_text
        self.calls.append("dispatch")
        self.dispatch_count += 1
        return replace(
            self.dispatch_result,
            final_url=self.dispatch_result.final_url or action.target_url,
            snapshot_version=snapshot_version,
            target_fingerprint=(
                self.dispatch_result.target_fingerprint or action.target_fingerprint
            ),
        )

    def verify(self, action, *, reply_text: str) -> BrowserVerificationResult:
        del reply_text
        self.calls.append("verify")
        return replace(
            self.verify_result,
            final_url=self.verify_result.final_url or action.target_url,
            target_fingerprint=(
                self.verify_result.target_fingerprint or action.target_fingerprint
            ),
        )


class BarrierReplyBrowser(FakeReplyBrowser):
    def __init__(self, barrier: threading.Barrier) -> None:
        super().__init__()
        self.barrier = barrier
        self.lock = threading.Lock()

    def inspect(self, action) -> BrowserTargetSnapshot:
        result = super().inspect(action)
        self.barrier.wait(timeout=5)
        return result

    def dispatch(
        self, action, *, reply_text: str, snapshot_version: str
    ) -> BrowserDispatchResult:
        with self.lock:
            return super().dispatch(
                action,
                reply_text=reply_text,
                snapshot_version=snapshot_version,
            )


def _seed_action(
    tmp_path: Path,
    *,
    action_id: str = "action-1",
) -> tuple[ReplyActionService, MutableClock, str]:
    database = DouyinLeadDatabase(tmp_path / "douyin_lead.db")
    database.initialize()
    evidence = EvidenceRepository(database)
    content, _ = evidence.put_content_item(
        workspace_id="local-default",
        platform="douyin",
        platform_item_id="7420001",
        url="https://www.douyin.com/video/7420001",
        author_id="creator-1",
        title="全屋木门怎么选",
    )
    comment, _ = evidence.put_comment(
        workspace_id="local-default",
        content_item_id=content.id,
        platform="douyin",
        platform_comment_id="comment-platform-1",
        author_id="viewer-1",
        text="最近在装修，想了解木门报价。",
        canonical_hash="comment-hash-1",
    )
    lead = evidence.create_lead(
        workspace_id="local-default",
        source_kind="comment",
        source_id=comment.id,
        intent_score=84,
        intent_labels=["explicit_need"],
        risk_labels=[],
        rationale="用户明确询问报价。",
    )
    draft = evidence.create_reply_draft(
        workspace_id="local-default",
        lead_id=lead.id,
        knowledge_refs=[
            {"id": "kb-1", "label": "产品说明.md", "version": "sha256:kb-1"}
        ],
        text="可以先说说您更关注材质、隔音还是预算。",
        text_sha256=(
            "e5f46db81dd3d96f8e907dd1ce8efb5d6df89c6b3b7ff00cbef0a97b2f86d4b3"
        ),
        model_ref="fake/model",
        status="approved",
    )
    clock = MutableClock()
    service = ReplyActionService(database, clock=clock)
    action = service.prepare_for_draft(
        workspace_id="local-default",
        draft_id=draft.id,
        task_id=lead.id,
        run_id=draft.id,
        action_id=action_id,
    )
    return service, clock, action.action_id


def _approve(
    service: ReplyActionService,
    action_id: str,
    *,
    expires_in_seconds: int = 300,
):
    return service.request_approval(
        workspace_id="local-default",
        action_id=action_id,
        expires_in_seconds=expires_in_seconds,
        actor="current-user",
    )


def test_target_and_idempotency_hashes_bind_every_required_field() -> None:
    binding = ReplyTargetBinding(
        action_id="action-1",
        author_id="viewer-1",
        comment_id="comment-platform-1",
        comment_text_sha256="comment-digest",
        reply_sha256="reply-digest",
        run_id="run-1",
        target_url="https://www.douyin.com/video/7420001/",
        task_id="task-1",
    )
    fingerprint = build_target_fingerprint(binding)
    expires_at = "2026-07-18T08:05:00+00:00"
    key = build_idempotency_key(binding, expires_at=expires_at)

    assert len(fingerprint) == 64
    assert len(key) == 64
    assert (
        build_target_fingerprint(
            replace(binding, target_url="https://www.douyin.com/video/7420001")
        )
        == fingerprint
    )
    for field, value in (
        ("task_id", "task-2"),
        ("run_id", "run-2"),
        ("action_id", "action-2"),
        ("comment_id", "comment-2"),
        ("author_id", "viewer-2"),
        ("comment_text_sha256", "other-comment"),
        ("reply_sha256", "other-reply"),
    ):
        assert (
            build_idempotency_key(
                replace(binding, **{field: value}), expires_at=expires_at
            )
            != key
        )
    assert build_idempotency_key(binding, expires_at="2026-07-18T08:06:00+00:00") != key


def test_execute_rejects_missing_and_expired_approval_without_browser_calls(
    tmp_path: Path,
) -> None:
    service, clock, action_id = _seed_action(tmp_path)
    browser = FakeReplyBrowser()

    with pytest.raises(ReplyActionError) as missing:
        service.execute(
            workspace_id="local-default",
            action_id=action_id,
            task_id=service.get("local-default", action_id).task_id,
            run_id=service.get("local-default", action_id).run_id,
            adapter=browser,
        )
    assert missing.value.code == "APPROVAL_REQUIRED"
    assert browser.calls == []

    approved = _approve(service, action_id, expires_in_seconds=60)
    clock.value = datetime.fromisoformat(approved.approval_expires_at) + timedelta(
        seconds=1
    )
    with pytest.raises(ReplyActionError) as expired:
        service.execute(
            workspace_id="local-default",
            action_id=action_id,
            task_id=approved.task_id,
            run_id=approved.run_id,
            adapter=browser,
        )
    assert expired.value.code == "APPROVAL_EXPIRED"
    assert browser.calls == []


def test_execute_rejects_wrong_context_changed_target_and_changed_reply_before_dispatch(
    tmp_path: Path,
) -> None:
    service, _, action_id = _seed_action(tmp_path)
    approved = _approve(service, action_id)
    browser = FakeReplyBrowser()

    with pytest.raises(ReplyActionError) as wrong_context:
        service.execute(
            workspace_id="local-default",
            action_id=action_id,
            task_id="wrong-task",
            run_id=approved.run_id,
            adapter=browser,
        )
    assert wrong_context.value.code == "TARGET_CHANGED"
    assert browser.calls == []

    browser.inspect_result = BrowserTargetSnapshot(
        risk_code=None,
        snapshot_version="snapshot-1",
        target_fingerprint=approved.target_fingerprint,
        url="https://www.douyin.com/video/9999999",
    )
    with pytest.raises(ReplyActionError) as changed_url:
        service.execute(
            workspace_id="local-default",
            action_id=action_id,
            task_id=approved.task_id,
            run_id=approved.run_id,
            adapter=browser,
        )
    assert changed_url.value.code == "TARGET_CHANGED"
    assert browser.dispatch_count == 0

    browser.inspect_result = BrowserTargetSnapshot(
        risk_code=None,
        snapshot_version="snapshot-1",
        target_fingerprint="different-fingerprint",
        url=approved.target_url,
    )
    with pytest.raises(ReplyActionError) as changed_target:
        service.execute(
            workspace_id="local-default",
            action_id=action_id,
            task_id=approved.task_id,
            run_id=approved.run_id,
            adapter=browser,
        )
    assert changed_target.value.code == "TARGET_CHANGED"
    assert browser.dispatch_count == 0

    with service.database.transaction() as conn:
        conn.execute(
            "UPDATE reply_drafts SET text_sha256 = 'changed-reply' WHERE id = ?",
            (approved.draft_id,),
        )
    browser.calls.clear()
    browser.inspect_result = None
    with pytest.raises(ReplyActionError) as changed_reply:
        service.execute(
            workspace_id="local-default",
            action_id=action_id,
            task_id=approved.task_id,
            run_id=approved.run_id,
            adapter=browser,
        )
    assert changed_reply.value.code == "TARGET_CHANGED"
    assert browser.calls == []


def test_duplicate_action_id_is_rejected(tmp_path: Path) -> None:
    service, _, action_id = _seed_action(tmp_path)
    original = service.get("local-default", action_id)

    with pytest.raises(DuplicateActionId) as duplicate:
        service.actions.create(
            workspace_id="local-default",
            draft_id=original.draft_id,
            action_id=action_id,
            task_id="another-task",
            run_id="another-run",
            idempotency_key="another-idempotency-key",
            target_url=original.target_url,
            target_comment_id=original.target_comment_id,
            target_author_id=original.target_author_id,
            target_text_sha256=original.target_text_sha256,
            reply_sha256=original.reply_sha256,
            target_fingerprint=original.target_fingerprint,
        )
    assert duplicate.value.code == "ACTION_ALREADY_DISPATCHED"


def test_concurrent_execute_calls_dispatch_exactly_once(tmp_path: Path) -> None:
    service, _, action_id = _seed_action(tmp_path)
    approved = _approve(service, action_id)
    browser = BarrierReplyBrowser(threading.Barrier(2))

    def execute_once():
        try:
            return service.execute(
                workspace_id="local-default",
                action_id=action_id,
                task_id=approved.task_id,
                run_id=approved.run_id,
                adapter=browser,
            )
        except ReplyActionError as exc:
            return exc

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _index: execute_once(), range(2)))

    assert browser.dispatch_count == 1
    assert (
        sum(getattr(result, "status", None) == "dispatched" for result in results) == 1
    )
    errors = [result for result in results if isinstance(result, ReplyActionError)]
    assert len(errors) == 1
    assert errors[0].code == "ACTION_ALREADY_DISPATCHED"


def test_dispatched_action_never_resends_and_can_be_verified_independently(
    tmp_path: Path,
) -> None:
    service, _, action_id = _seed_action(tmp_path)
    approved = _approve(service, action_id)
    browser = FakeReplyBrowser()

    dispatched = service.execute(
        workspace_id="local-default",
        action_id=action_id,
        task_id=approved.task_id,
        run_id=approved.run_id,
        adapter=browser,
    )
    assert dispatched.status == "dispatched"
    assert browser.dispatch_count == 1

    with pytest.raises(ReplyActionError) as repeated:
        service.execute(
            workspace_id="local-default",
            action_id=action_id,
            task_id=approved.task_id,
            run_id=approved.run_id,
            adapter=browser,
        )
    assert repeated.value.code == "ACTION_ALREADY_DISPATCHED"
    assert browser.dispatch_count == 1

    verified = service.verify(
        workspace_id="local-default",
        action_id=action_id,
        adapter=browser,
    )
    assert verified.status == "verified"
    assert browser.dispatch_count == 1
    assert browser.calls == ["inspect", "dispatch", "verify"]


def test_unknown_post_dispatch_state_only_allows_read_only_verification(
    tmp_path: Path,
) -> None:
    service, _, action_id = _seed_action(tmp_path)
    approved = _approve(service, action_id)
    browser = FakeReplyBrowser()
    browser.dispatch_result = replace(
        browser.dispatch_result,
        verification=BrowserVerificationResult(
            final_url=approved.target_url,
            outcome="unknown",
            target_fingerprint=approved.target_fingerprint,
        ),
    )

    unknown = service.execute(
        workspace_id="local-default",
        action_id=action_id,
        task_id=approved.task_id,
        run_id=approved.run_id,
        adapter=browser,
    )
    assert unknown.status == "unknown"
    assert browser.dispatch_count == 1

    with pytest.raises(ReplyActionError):
        service.execute(
            workspace_id="local-default",
            action_id=action_id,
            task_id=approved.task_id,
            run_id=approved.run_id,
            adapter=browser,
        )
    browser.verify_result = BrowserVerificationResult(
        final_url=approved.target_url,
        outcome="verified",
        target_fingerprint=approved.target_fingerprint,
    )
    verified = service.verify(
        workspace_id="local-default",
        action_id=action_id,
        adapter=browser,
    )
    assert verified.status == "verified"
    assert browser.dispatch_count == 1

    audits = service.audit.list_for_target("local-default", action_id)
    serialized = repr([audit.payload for audit in audits])
    assert "最近在装修" not in serialized
    assert "可以先说说" not in serialized
    assert any(audit.action == "reply_action.dispatch_claimed" for audit in audits)
    assert any(audit.action == "reply_action.verified" for audit in audits)
