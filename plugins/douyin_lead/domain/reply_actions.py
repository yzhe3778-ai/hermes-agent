"""Approval-bound, at-most-once reply action orchestration."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable, Literal, Protocol

from plugins.douyin_lead.domain.approvals import (
    ReplyTargetBinding,
    build_idempotency_key,
    build_target_fingerprint,
    constant_time_equal,
    normalize_target_url,
    text_sha256,
)
from plugins.douyin_lead.domain.models import ReplyActionRecord
from plugins.douyin_lead.domain.state_machine import InvalidStateTransition
from plugins.douyin_lead.storage.database import DouyinLeadDatabase
from plugins.douyin_lead.storage.repositories import (
    AuditEventRepository,
    DuplicateActionId,
    DuplicateDraftAction,
    DuplicateIdempotencyKey,
    EvidenceRepository,
    ReplyActionRepository,
)


VerificationOutcome = Literal["unknown", "verification_failed", "verified"]


@dataclass(frozen=True)
class BrowserTargetSnapshot:
    risk_code: str | None
    snapshot_version: str
    target_fingerprint: str
    url: str


@dataclass(frozen=True)
class BrowserVerificationResult:
    final_url: str
    outcome: VerificationOutcome
    target_fingerprint: str


@dataclass(frozen=True)
class BrowserDispatchResult:
    dispatched: bool
    final_url: str
    input_verified: bool
    snapshot_version: str
    target_fingerprint: str
    verification: BrowserVerificationResult | None
    error_code: str | None = None


class ReplyBrowserAdapter(Protocol):
    def inspect(self, action: ReplyActionRecord) -> BrowserTargetSnapshot: ...

    def dispatch(
        self,
        action: ReplyActionRecord,
        *,
        reply_text: str,
        snapshot_version: str,
    ) -> BrowserDispatchResult: ...

    def verify(
        self,
        action: ReplyActionRecord,
        *,
        reply_text: str,
    ) -> BrowserVerificationResult: ...


class ReplyActionError(RuntimeError):
    def __init__(
        self, code: str, message: str, *, status: int, retryable: bool = False
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status = status
        self.retryable = retryable


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ReplyActionService:
    def __init__(
        self,
        database: DouyinLeadDatabase,
        *,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self.database = database
        self.clock = clock
        self.actions = ReplyActionRepository(database)
        self.audit = AuditEventRepository(database)
        self.evidence = EvidenceRepository(database)

    def prepare_for_draft(
        self,
        *,
        workspace_id: str,
        draft_id: str,
        task_id: str,
        run_id: str,
        action_id: str | None = None,
    ) -> ReplyActionRecord:
        self.database.initialize()
        existing = self.actions.get_by_draft(workspace_id, draft_id)
        if existing is not None:
            if action_id and not constant_time_equal(existing.action_id, action_id):
                raise ReplyActionError(
                    "INVALID_STATE_TRANSITION",
                    "该草稿已经有一个外部回复动作。",
                    status=409,
                )
            return existing
        try:
            draft = self.evidence.get_reply_draft(workspace_id, draft_id)
            if draft.status != "approved":
                raise ReplyActionError(
                    "INVALID_STATE_TRANSITION",
                    "只有内容已批准的草稿才能准备外部回复动作。",
                    status=409,
                )
            lead = self.evidence.get_lead(workspace_id, draft.lead_id)
            if lead.source_kind != "comment":
                raise ReplyActionError(
                    "INVALID_REQUEST",
                    "当前版本只支持对已核验的公开视频评论准备回复。",
                    status=422,
                )
            comment = self.evidence.get_comment(workspace_id, lead.source_id)
            content = self.evidence.get_content_item(
                workspace_id, comment.content_item_id
            )
        except KeyError as exc:
            raise ReplyActionError(
                "NOT_FOUND", "草稿或原始评论证据不存在。", status=404
            ) from exc
        public_action_id = action_id or f"action_{uuid.uuid4().hex}"
        binding = ReplyTargetBinding(
            action_id=public_action_id,
            author_id=comment.author_id,
            comment_id=comment.platform_comment_id
            or f"fallback:{comment.canonical_hash}",
            comment_text_sha256=text_sha256(comment.text),
            reply_sha256=draft.text_sha256,
            run_id=run_id,
            target_url=content.url,
            task_id=task_id,
        )
        target_fingerprint = build_target_fingerprint(binding)
        provisional_key = build_idempotency_key(binding, expires_at="pending")
        try:
            action = self.actions.create(
                workspace_id=workspace_id,
                draft_id=draft.id,
                action_id=public_action_id,
                task_id=task_id,
                run_id=run_id,
                idempotency_key=provisional_key,
                target_url=normalize_target_url(content.url),
                target_comment_id=binding.comment_id,
                target_author_id=binding.author_id,
                target_text_sha256=binding.comment_text_sha256,
                reply_sha256=binding.reply_sha256,
                target_fingerprint=target_fingerprint,
            )
        except (DuplicateActionId, DuplicateIdempotencyKey) as exc:
            raise ReplyActionError(
                "ACTION_ALREADY_DISPATCHED",
                "该外部回复动作标识已存在，不能重复创建。",
                status=409,
            ) from exc
        except DuplicateDraftAction as exc:
            raise ReplyActionError(
                "INVALID_STATE_TRANSITION",
                "该草稿已经有一个外部回复动作。",
                status=409,
            ) from exc
        self._audit(
            action,
            "reply_action.prepared",
            "pending_approval",
            {"draft_id": draft.id, "target_fingerprint": target_fingerprint},
        )
        return action

    def request_approval(
        self,
        *,
        workspace_id: str,
        action_id: str,
        expires_in_seconds: int,
        actor: str,
    ) -> ReplyActionRecord:
        if isinstance(expires_in_seconds, bool) or not 30 <= expires_in_seconds <= 900:
            raise ReplyActionError(
                "INVALID_REQUEST", "外部动作审批有效期必须为 30–900 秒。", status=422
            )
        action = self.get(workspace_id, action_id)
        if action.status not in {"pending_approval", "approved"}:
            error = ReplyActionError(
                "ACTION_ALREADY_DISPATCHED",
                "该动作已经进入目标核验或派发阶段，不能重新审批。",
                status=409,
            )
            self._audit_denied(action, "approval", error)
            raise error
        draft = self._validated_draft(action)
        now = self._now()
        expires_at = (now + timedelta(seconds=expires_in_seconds)).isoformat()
        binding = self._binding(action)
        key = build_idempotency_key(binding, expires_at=expires_at)
        try:
            approved = self.actions.approve(
                workspace_id=workspace_id,
                action_id=action_id,
                approval_id=f"approval_{uuid.uuid4().hex}",
                approval_expires_at=expires_at,
                idempotency_key=key,
            )
        except (DuplicateIdempotencyKey, InvalidStateTransition) as exc:
            error = ReplyActionError(
                getattr(exc, "code", "INVALID_STATE_TRANSITION"),
                "外部动作审批状态已经变化，请刷新后重试。",
                status=409,
            )
            self._audit_denied(action, "approval", error)
            raise error from exc
        self.audit.append(
            workspace_id=workspace_id,
            actor=actor,
            action="reply_action.approved",
            target=approved.action_id,
            result="approved",
            payload={
                "approval_id": approved.approval_id,
                "draft_id": draft.id,
                "expires_at": expires_at,
                "idempotency_key": key,
                "reply_sha256": approved.reply_sha256,
                "target_fingerprint": approved.target_fingerprint,
            },
        )
        return approved

    def execute(
        self,
        *,
        workspace_id: str,
        action_id: str,
        task_id: str,
        run_id: str,
        adapter: ReplyBrowserAdapter,
    ) -> ReplyActionRecord:
        action = self.get(workspace_id, action_id)
        try:
            draft = self._validate_execution(action, task_id=task_id, run_id=run_id)
        except ReplyActionError as exc:
            self._audit_denied(action, "execute", exc)
            raise
        try:
            snapshot = adapter.inspect(action)
        except Exception as exc:
            error = ReplyActionError(
                "OPERATOR_BROWSER_UNAVAILABLE",
                "无法从当前内置浏览器读取发送目标。",
                status=503,
                retryable=True,
            )
            self._audit_denied(action, "target_inspection", error)
            raise error from exc
        try:
            self._validate_snapshot(action, snapshot)
        except ReplyActionError as exc:
            self._audit_denied(action, "target_inspection", exc)
            raise

        dispatch_owner = f"dispatch_{uuid.uuid4().hex}"
        try:
            target_verified = self.actions.claim_target_verified(
                workspace_id=workspace_id,
                action_id=action_id,
                approval_id=action.approval_id or "",
                dispatch_owner=dispatch_owner,
                snapshot_version=snapshot.snapshot_version,
            )
            self._audit(
                target_verified,
                "reply_action.target_verified",
                "target_verified",
                {
                    "snapshot_version": snapshot.snapshot_version,
                    "target_fingerprint": action.target_fingerprint,
                },
            )
            dispatched = self.actions.mark_dispatched(
                workspace_id=workspace_id,
                action_id=action_id,
                dispatch_owner=dispatch_owner,
            )
        except InvalidStateTransition as exc:
            error = ReplyActionError(
                "ACTION_ALREADY_DISPATCHED",
                "该动作已经被另一执行请求领取；只能刷新或执行只读核验。",
                status=409,
            )
            self._audit_denied(action, "dispatch_claim", error)
            raise error from exc

        # The durable state changes before handoff. This is intentionally
        # at-most-once: a crash in the tiny gap may lose a send, but can never
        # cause an automatic duplicate send on retry.
        self._audit(
            dispatched,
            "reply_action.dispatch_claimed",
            "dispatched",
            {
                "approval_id": dispatched.approval_id,
                "snapshot_version": snapshot.snapshot_version,
            },
        )
        try:
            result = adapter.dispatch(
                dispatched,
                reply_text=draft.text,
                snapshot_version=snapshot.snapshot_version,
            )
        except Exception as exc:
            return self._finalize(
                dispatched,
                outcome="unknown",
                verification={
                    "error_code": "DISPATCH_RESULT_UNKNOWN",
                    "phase": "browser_handoff",
                },
            )
        if not result.dispatched:
            return self._finalize(
                dispatched,
                outcome="verification_failed",
                verification={
                    "error_code": result.error_code or "DISPATCH_NOT_ACKNOWLEDGED",
                    "input_verified": result.input_verified,
                    "snapshot_version": result.snapshot_version,
                },
            )
        if not result.input_verified or not self._same_target(
            action,
            url=result.final_url,
            fingerprint=result.target_fingerprint,
        ):
            return self._finalize(
                dispatched,
                outcome="unknown",
                verification={
                    "error_code": "POST_DISPATCH_TARGET_UNKNOWN",
                    "input_verified": result.input_verified,
                    "snapshot_version": result.snapshot_version,
                },
            )
        if result.verification is None:
            return self.actions.get(workspace_id, action_id)
        return self._finalize_verification(dispatched, result.verification)

    def verify(
        self,
        *,
        workspace_id: str,
        action_id: str,
        adapter: ReplyBrowserAdapter,
    ) -> ReplyActionRecord:
        action = self.get(workspace_id, action_id)
        if action.status == "verified":
            return action
        if action.status not in {"dispatched", "unknown", "verification_failed"}:
            error = ReplyActionError(
                "INVALID_STATE_TRANSITION",
                "该动作尚未派发，不能执行平台回读核验。",
                status=409,
            )
            self._audit_denied(action, "verify", error)
            raise error
        try:
            draft = self._validated_draft(action)
            result = adapter.verify(action, reply_text=draft.text)
        except ReplyActionError:
            raise
        except Exception as exc:
            return self._finalize(
                action,
                outcome="unknown",
                verification={
                    "error_code": "VERIFICATION_UNKNOWN",
                    "phase": "readback",
                },
                allowed_from=("dispatched", "unknown", "verification_failed"),
            )
        return self._finalize_verification(action, result)

    def get(self, workspace_id: str, action_id: str) -> ReplyActionRecord:
        self.database.initialize()
        try:
            return self.actions.get(workspace_id, action_id)
        except KeyError as exc:
            raise ReplyActionError(
                "NOT_FOUND", "外部回复动作不存在。", status=404
            ) from exc

    def list(
        self,
        workspace_id: str,
        *,
        cursor: str | None,
        limit: int,
        status: str | None = None,
    ) -> tuple[list[ReplyActionRecord], str | None]:
        self.database.initialize()
        try:
            return self.actions.list(
                workspace_id, cursor=cursor, limit=limit, status=status
            )
        except ValueError as exc:
            raise ReplyActionError("INVALID_REQUEST", str(exc), status=422) from exc

    def _validate_execution(
        self, action: ReplyActionRecord, *, task_id: str, run_id: str
    ):
        if action.status == "pending_approval" or not action.approval_id:
            raise ReplyActionError(
                "APPROVAL_REQUIRED",
                "该外部回复动作尚未获得一次性人工审批。",
                status=409,
            )
        if action.status != "approved":
            raise ReplyActionError(
                "ACTION_ALREADY_DISPATCHED",
                "该动作已进入目标核验或派发阶段；只能执行只读核验，不能重发。",
                status=409,
            )
        if not constant_time_equal(action.task_id, task_id) or not constant_time_equal(
            action.run_id, run_id
        ):
            raise ReplyActionError(
                "TARGET_CHANGED", "任务或运行上下文与审批绑定不一致。", status=409
            )
        try:
            expires_at = datetime.fromisoformat(action.approval_expires_at or "")
        except ValueError as exc:
            raise ReplyActionError(
                "APPROVAL_REQUIRED", "外部动作审批记录不完整。", status=409
            ) from exc
        if expires_at <= self._now():
            raise ReplyActionError(
                "APPROVAL_EXPIRED", "外部动作审批已过期，请重新人工确认。", status=409
            )
        draft = self._validated_draft(action)
        binding = self._binding(action)
        if not constant_time_equal(
            build_target_fingerprint(binding), action.target_fingerprint
        ) or not constant_time_equal(
            build_idempotency_key(binding, expires_at=action.approval_expires_at or ""),
            action.idempotency_key,
        ):
            raise ReplyActionError(
                "TARGET_CHANGED", "目标或审批绑定校验失败。", status=409
            )
        return draft

    def _validated_draft(self, action: ReplyActionRecord):
        try:
            draft = self.evidence.get_reply_draft(action.workspace_id, action.draft_id)
        except KeyError as exc:
            raise ReplyActionError(
                "NOT_FOUND", "审批绑定的回复草稿不存在。", status=404
            ) from exc
        if draft.status != "approved" or not constant_time_equal(
            draft.text_sha256, action.reply_sha256
        ):
            raise ReplyActionError(
                "TARGET_CHANGED", "回复草稿版本或哈希已经变化。", status=409
            )
        return draft

    def _validate_snapshot(
        self, action: ReplyActionRecord, snapshot: BrowserTargetSnapshot
    ) -> None:
        if snapshot.risk_code:
            raise ReplyActionError(
                "RISK_CONTROL_DETECTED",
                "页面出现登录、验证码或账号风控提示，已停止回复。",
                status=409,
            )
        if not snapshot.snapshot_version or not self._same_target(
            action,
            url=snapshot.url,
            fingerprint=snapshot.target_fingerprint,
        ):
            raise ReplyActionError(
                "TARGET_CHANGED", "当前页面或目标评论与审批绑定不一致。", status=409
            )

    def _same_target(
        self, action: ReplyActionRecord, *, url: str, fingerprint: str
    ) -> bool:
        try:
            normalized_url = normalize_target_url(url)
        except ValueError:
            return False
        return constant_time_equal(
            normalized_url, action.target_url
        ) and constant_time_equal(fingerprint, action.target_fingerprint)

    def _binding(self, action: ReplyActionRecord) -> ReplyTargetBinding:
        return ReplyTargetBinding(
            action_id=action.action_id,
            author_id=action.target_author_id,
            comment_id=action.target_comment_id or "",
            comment_text_sha256=action.target_text_sha256,
            reply_sha256=action.reply_sha256,
            run_id=action.run_id,
            target_url=action.target_url,
            task_id=action.task_id,
        )

    def _finalize_verification(
        self,
        action: ReplyActionRecord,
        result: BrowserVerificationResult,
    ) -> ReplyActionRecord:
        outcome: VerificationOutcome = result.outcome
        same_target = self._same_target(
            action,
            url=result.final_url,
            fingerprint=result.target_fingerprint,
        )
        if not same_target:
            outcome = "unknown"
        return self._finalize(
            action,
            outcome=outcome,
            verification={
                "final_url": (
                    normalize_target_url(result.final_url)
                    if same_target
                    else action.target_url
                ),
                "outcome": outcome,
                "target_fingerprint": result.target_fingerprint,
            },
            allowed_from=("dispatched", "unknown", "verification_failed"),
        )

    def _finalize(
        self,
        action: ReplyActionRecord,
        *,
        outcome: VerificationOutcome,
        verification: dict,
        allowed_from: tuple[str, ...] = ("dispatched",),
    ) -> ReplyActionRecord:
        try:
            finalized = self.actions.finalize(
                workspace_id=action.workspace_id,
                action_id=action.action_id,
                target=outcome,
                verification=verification,
                allowed_from=allowed_from,
            )
        except InvalidStateTransition as exc:
            current = self.get(action.workspace_id, action.action_id)
            if current.status == "verified":
                return current
            raise ReplyActionError(
                "ACTION_ALREADY_DISPATCHED",
                "动作核验状态已由另一请求更新。",
                status=409,
            ) from exc
        self._audit(
            finalized,
            f"reply_action.{outcome}",
            outcome,
            {
                "error_code": verification.get("error_code"),
                "reply_sha256": finalized.reply_sha256,
                "target_fingerprint": finalized.target_fingerprint,
            },
        )
        return finalized

    def _audit(
        self,
        action: ReplyActionRecord,
        event: str,
        result: str,
        payload: dict,
    ) -> None:
        self.audit.append(
            workspace_id=action.workspace_id,
            actor="douyin-lead-reply-service",
            action=event,
            target=action.action_id,
            result=result,
            payload=payload,
        )

    def _audit_denied(
        self, action: ReplyActionRecord, phase: str, error: ReplyActionError
    ) -> None:
        self._audit(
            action,
            "reply_action.denied",
            "denied",
            {
                "error_code": error.code,
                "phase": phase,
                "reply_sha256": action.reply_sha256,
                "target_fingerprint": action.target_fingerprint,
            },
        )

    def _now(self) -> datetime:
        value = self.clock()
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
