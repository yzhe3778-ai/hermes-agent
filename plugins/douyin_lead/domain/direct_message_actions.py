"""Approval-bound, at-most-once private-message actions for Douyin leads."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from plugins.douyin_lead.domain.live_lead_drafts import (
    LiveLeadDraftError,
    LiveLeadDraftService,
)
from plugins.douyin_lead.domain.models import DirectMessageActionRecord, MessageRuleRecord
from plugins.douyin_lead.domain.state_machine import InvalidStateTransition
from plugins.douyin_lead.storage.database import DouyinLeadDatabase
from plugins.douyin_lead.storage.repositories import (
    AuditEventRepository,
    DirectMessageActionRepository,
    DirectMessageAutomationPolicyRepository,
    DuplicateDirectMessageAction,
    EvidenceRepository,
    LeadRuleMatchRepository,
    MessageRuleRepository,
    ProfileLookupRepository,
)


_SHANGHAI = timezone(timedelta(hours=8))
_RESULT_STATUSES = frozenset(
    {"verified", "verification_failed", "unknown", "blocked"}
)
_COMMENT_DM_RULE_NAME = "任务中心目标用户指定私信"
_COMMENT_DM_RULE_TEMPLATE = "由任务中心操作员逐条指定并确认"
_AUTOMATION_RISK_STATUSES = frozenset({"blocked", "unknown", "verification_failed"})


class DirectMessageActionError(RuntimeError):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        status: int,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status = status
        self.retryable = retryable


@dataclass(frozen=True)
class DirectMessageDispatchPermit:
    action: DirectMessageActionRecord
    dispatch_token: str
    message_text: str


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.isoformat()


def _hash_payload(payload: dict[str, Any]) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _normalize_public_id(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", str(value or ""))
    return " ".join(normalized.split()).casefold()


def _normalize_message_text(value: str | None) -> str:
    normalized = str(value or "")
    return normalized.replace("\r\n", "\n").replace("\r", "\n").strip()


class DirectMessageActionService:
    def __init__(self, database: DouyinLeadDatabase) -> None:
        self.database = database
        self.actions = DirectMessageActionRepository(database)
        self.automation = DirectMessageAutomationPolicyRepository(database)
        self.audit = AuditEventRepository(database)
        self.evidence = EvidenceRepository(database)
        self.lookups = ProfileLookupRepository(database)
        self.matches = LeadRuleMatchRepository(database)
        self.rules = MessageRuleRepository(database)
        self.drafts = LiveLeadDraftService(database)

    def automation_status(self, workspace_id: str) -> dict[str, Any]:
        """Return the persisted mode and bounded automatic-work queue state."""
        self.database.initialize()
        policy = self.automation.get_or_create(workspace_id)
        with self.database.connection() as conn:
            verified_manual_count = int(
                conn.execute(
                    """
                    SELECT COUNT(*) FROM direct_message_actions
                    WHERE workspace_id = ? AND status = 'verified'
                      AND authorization_kind = 'manual'
                    """,
                    (workspace_id,),
                ).fetchone()[0]
            )
        day = _now().astimezone(_SHANGHAI).date().isoformat()
        daily_sent = self.actions.count_dispatched_for_date(workspace_id, day)
        minimum = 1
        eligible = (
            verified_manual_count >= minimum
            and not policy.circuit_breaker_open
        )
        return {
            "circuitBreakerOpen": policy.circuit_breaker_open,
            "circuitBreakerReason": policy.circuit_breaker_reason,
            "dailyCap": policy.daily_cap,
            "dailySent": daily_sent,
            "remainingDailyCap": max(0, policy.daily_cap - daily_sent),
            "eligibleForAutomatic": eligible,
            "enabledRuleIds": policy.enabled_rule_ids,
            "minimumVerifiedManualSends": minimum,
            "mode": policy.mode,
            "updatedAt": policy.updated_at,
            "verifiedManualSends": verified_manual_count,
        }

    def update_automation_policy(
        self, *, workspace_id: str, mode: str
    ) -> dict[str, Any]:
        if mode not in {"manual", "automatic"}:
            raise DirectMessageActionError(
                "INVALID_REQUEST", "私信模式无效。", status=422
            )
        current = self.automation_status(workspace_id)
        if mode == "automatic" and not current["eligibleForAutomatic"]:
            raise DirectMessageActionError(
                "AUTOMATION_NOT_ELIGIBLE",
                "需要至少一条人工发送并回读验证成功的记录后才能开启全自动。",
                status=409,
            )
        enabled_rule_ids = [
            rule.id for rule in self.rules.list(workspace_id) if rule.enabled
        ]
        if mode == "automatic" and not enabled_rule_ids:
            raise DirectMessageActionError(
                "AUTOMATION_NO_ENABLED_RULES",
                "请先启用至少一条直播消息规则。",
                status=409,
            )
        policy = self.automation.update(
            workspace_id=workspace_id,
            mode=mode,
            enabled_rule_ids=enabled_rule_ids if mode == "automatic" else [],
            circuit_breaker_open=False,
            circuit_breaker_reason=None,
            explicitly_enabled_at=_iso(_now()) if mode == "automatic" else None,
        )
        self.audit.append(
            workspace_id=workspace_id,
            actor="current-user",
            action="direct_message_automation.mode_changed",
            target=workspace_id,
            result=policy.mode,
            payload={"enabled_rule_ids": policy.enabled_rule_ids},
        )
        return self.automation_status(workspace_id)

    def trip_automation_circuit(
        self, *, workspace_id: str, reason: str, actor: str
    ) -> dict[str, Any]:
        policy = self.automation.get_or_create(workspace_id)
        if policy.circuit_breaker_open and policy.mode == "manual":
            return self.automation_status(workspace_id)
        updated = self.automation.update(
            workspace_id=workspace_id,
            mode="manual",
            enabled_rule_ids=policy.enabled_rule_ids,
            circuit_breaker_open=True,
            circuit_breaker_reason=reason[:500],
            explicitly_enabled_at=policy.explicitly_enabled_at,
        )
        self.audit.append(
            workspace_id=workspace_id,
            actor=actor,
            action="direct_message_automation.circuit_opened",
            target=workspace_id,
            result="manual",
            payload={"reason": updated.circuit_breaker_reason},
        )
        return self.automation_status(workspace_id)

    def claim_next_automatic_task(self, *, workspace_id: str) -> dict[str, Any]:
        """Return one immutable lookup or DM action for the isolated executor.

        This never searches by nickname.  A lookup is returned only when the
        monitor captured a public profile URL; direct-message actions are
        created only after the stored lookup is verified.
        """
        status = self.automation_status(workspace_id)
        if status["mode"] != "automatic" or status["circuitBreakerOpen"]:
            return {"kind": "idle", "reason": "manual_or_circuit_open"}
        if not status["enabledRuleIds"]:
            return {"kind": "idle", "reason": "no_enabled_rules"}

        lookup = self._next_automatic_lookup(workspace_id, status["enabledRuleIds"])
        if lookup is not None:
            return {"kind": "profile_lookup", "lookupId": lookup.id}
        if status["remainingDailyCap"] <= 0:
            return {"kind": "idle", "reason": "daily_cap_reached"}

        lead_id = self._next_automatic_lead(workspace_id, status["enabledRuleIds"])
        if lead_id is None:
            return {"kind": "idle", "reason": "queue_empty"}
        action = self.prepare(workspace_id=workspace_id, lead_id=lead_id)
        if action.status == "pending_approval":
            action = self.request_approval(
                workspace_id=workspace_id,
                action_id=action.id,
                expires_in_seconds=900,
                actor="automation",
            )
            action = self.actions.mark_automatic_authorization(
                workspace_id=workspace_id, action_id=action.id
            )
            self.audit.append(
                workspace_id=workspace_id,
                actor="automation",
                action="direct_message_automation.action_authorized",
                target=action.id,
                result="approved",
                payload={"lead_id": action.lead_id, "rule_id": action.message_rule_id},
            )
        if action.authorization_kind != "automatic" or action.status != "approved":
            return {"kind": "idle", "reason": "existing_action"}
        return {"kind": "direct_message", "actionId": action.id}

    def _next_automatic_lookup(
        self, workspace_id: str, enabled_rule_ids: list[str]
    ):
        placeholders = ",".join("?" for _ in enabled_rule_ids)
        with self.database.connection() as conn:
            row = conn.execute(
                f"""
                SELECT lookup.* FROM native_profile_lookups AS lookup
                JOIN leads AS lead ON lead.id = lookup.lead_id
                JOIN lead_rule_matches AS matched ON matched.lead_id = lead.id
                JOIN message_rules AS rule ON rule.id = matched.message_rule_id
                WHERE lookup.workspace_id = ? AND lookup.status = 'queued'
                  AND lookup.profile_url IS NOT NULL
                  AND lead.source_kind = 'live_event' AND lead.status = 'qualified'
                  AND rule.enabled = 1 AND matched.message_rule_id IN ({placeholders})
                ORDER BY lookup.created_at, lookup.id
                LIMIT 1
                """,
                (workspace_id, *enabled_rule_ids),
            ).fetchone()
        return self.lookups.get(workspace_id, row["id"]) if row is not None else None

    def _next_automatic_lead(
        self, workspace_id: str, enabled_rule_ids: list[str]
    ) -> str | None:
        day = _now().astimezone(_SHANGHAI).date().isoformat()
        placeholders = ",".join("?" for _ in enabled_rule_ids)
        with self.database.connection() as conn:
            row = conn.execute(
                f"""
                SELECT lead.id FROM leads AS lead
                JOIN native_profile_lookups AS lookup ON lookup.lead_id = lead.id
                JOIN lead_rule_matches AS matched ON matched.lead_id = lead.id
                JOIN message_rules AS rule ON rule.id = matched.message_rule_id
                LEFT JOIN direct_message_actions AS action
                  ON action.workspace_id = lead.workspace_id
                 AND action.lead_id = lead.id AND action.local_date = ?
                WHERE lead.workspace_id = ? AND lead.source_kind = 'live_event'
                  AND lead.status = 'qualified' AND lookup.status = 'verified'
                  AND lookup.profile_url IS NOT NULL AND lookup.douyin_id IS NOT NULL
                  AND rule.enabled = 1 AND matched.message_rule_id IN ({placeholders})
                  AND action.id IS NULL
                ORDER BY lead.created_at, lead.id
                LIMIT 1
                """,
                (day, workspace_id, *enabled_rule_ids),
            ).fetchone()
        return str(row["id"]) if row is not None else None

    def prepare(
        self,
        *,
        workspace_id: str,
        lead_id: str,
        local_date: str | None = None,
        message_text: str | None = None,
    ) -> DirectMessageActionRecord:
        self.database.initialize()
        try:
            lead = self.evidence.get_lead(workspace_id, lead_id)
        except KeyError as exc:
            raise DirectMessageActionError(
                "NOT_FOUND", "目标用户不存在。", status=404
            ) from exc
        if lead.source_kind not in {"comment", "live_event"} or lead.status != "qualified":
            raise DirectMessageActionError(
                "INVALID_STATE_TRANSITION",
                "只有 AI 或人工确认的目标用户可以创建私信审批。",
                status=409,
            )
        lookup = self.lookups.get_for_lead(workspace_id, lead_id)
        if (
            lookup is None
            or lookup.status != "verified"
            or not lookup.profile_url
            or not lookup.douyin_id
        ):
            raise DirectMessageActionError(
                "LOOKUP_NOT_VERIFIED",
                "请先完成公开主页和抖音号核对。",
                status=409,
            )

        if lead.source_kind == "live_event":
            try:
                match = self.matches.get_for_lead(workspace_id, lead_id)
            except KeyError as exc:
                raise DirectMessageActionError(
                    "NOT_FOUND", "直播目标用户绑定的消息规则不存在。", status=404
                ) from exc
            message_rule_id = match.message_rule_id
            message_rule_version = match.message_rule_version
            normalized_message = None
        else:
            normalized_message = _normalize_message_text(message_text)
            if not normalized_message:
                raise DirectMessageActionError(
                    "INVALID_REQUEST", "请输入要发送的私信内容。", status=422
                )
            if len(normalized_message) > 500:
                raise DirectMessageActionError(
                    "INVALID_REQUEST", "私信内容不能超过 500 个字符。", status=422
                )
            rule = self._comment_message_rule(workspace_id)
            message_rule_id = rule.id
            message_rule_version = rule.version

        day = local_date or _now().astimezone(_SHANGHAI).date().isoformat()
        normalized_douyin_id = _normalize_public_id(lookup.douyin_id)
        idempotency_key = _hash_payload(
            {
                "local_date": day,
                "message_rule_id": message_rule_id,
                "target_douyin_id": normalized_douyin_id,
                "workspace_id": workspace_id,
            }
        )
        target_fingerprint = _hash_payload(
            {
                "douyin_id": normalized_douyin_id,
                "nickname": lookup.nickname,
                "profile_url": lookup.profile_url,
            }
        )
        existing = self.actions.get_by_idempotency_key(
            workspace_id, idempotency_key
        )
        if existing is not None:
            if normalized_message is not None:
                requested_sha256 = hashlib.sha256(
                    normalized_message.encode("utf-8")
                ).hexdigest()
                if requested_sha256 != existing.message_sha256:
                    raise DirectMessageActionError(
                        "DIRECT_MESSAGE_ALREADY_EXISTS",
                        "今天已为该用户创建另一条私信审批，请先查看已有动作，系统不会自动改写或重发。",
                        status=409,
                    )
            return existing

        if lead.source_kind == "live_event":
            try:
                draft = self.drafts.ensure_for_lead(
                    workspace_id=workspace_id,
                    lead_id=lead_id,
                )
            except LiveLeadDraftError as exc:
                raise DirectMessageActionError(
                    exc.code,
                    str(exc),
                    status=exc.status,
                ) from exc
        else:
            assert normalized_message is not None
            draft = self.evidence.create_reply_draft(
                workspace_id=workspace_id,
                lead_id=lead_id,
                knowledge_refs=[],
                text=normalized_message,
                text_sha256=hashlib.sha256(
                    normalized_message.encode("utf-8")
                ).hexdigest(),
                model_ref="operator-specified",
                policy_findings=["operator_specified_direct_message"],
            )

        try:
            action = self.actions.create(
                workspace_id=workspace_id,
                lead_id=lead_id,
                lookup_id=lookup.id,
                draft_id=draft.id,
                message_rule_id=message_rule_id,
                message_rule_version=message_rule_version,
                local_date=day,
                idempotency_key=idempotency_key,
                target_profile_url=lookup.profile_url,
                target_douyin_id=lookup.douyin_id,
                target_nickname=lookup.nickname,
                target_fingerprint=target_fingerprint,
                message_sha256=draft.text_sha256,
            )
        except DuplicateDirectMessageAction:
            concurrent = self.actions.get_by_idempotency_key(
                workspace_id, idempotency_key
            )
            if concurrent is None:
                raise
            return concurrent
        self.audit.append(
            workspace_id=workspace_id,
            actor="current-user",
            action="direct_message_action.prepared",
            target=action.id,
            result="pending_approval",
            payload={
                "draft_id": draft.id,
                "lead_id": lead_id,
                "lookup_id": lookup.id,
                "message_rule_id": message_rule_id,
                "message_sha256": draft.text_sha256,
                "source_kind": lead.source_kind,
                "target_fingerprint": target_fingerprint,
            },
        )
        return action

    def _comment_message_rule(self, workspace_id: str) -> MessageRuleRecord:
        rule = self.rules.get_by_name(workspace_id, _COMMENT_DM_RULE_NAME)
        if rule is not None:
            return rule
        try:
            return self.rules.create(
                workspace_id=workspace_id,
                name=_COMMENT_DM_RULE_NAME,
                keywords=[],
                normalized_keywords=[],
                reply_template=_COMMENT_DM_RULE_TEMPLATE,
                enabled=False,
            )
        except sqlite3.IntegrityError:
            concurrent = self.rules.get_by_name(
                workspace_id, _COMMENT_DM_RULE_NAME
            )
            if concurrent is None:
                raise
            return concurrent

    def request_approval(
        self,
        *,
        workspace_id: str,
        action_id: str,
        expires_in_seconds: int = 300,
        actor: str = "current-user",
    ) -> DirectMessageActionRecord:
        if not 30 <= expires_in_seconds <= 900:
            raise DirectMessageActionError(
                "INVALID_REQUEST", "审批有效期必须为 30 到 900 秒。", status=422
            )
        try:
            action = self.actions.get(workspace_id, action_id)
            draft = self.evidence.get_reply_draft(workspace_id, action.draft_id)
            lookup = self.lookups.get(workspace_id, action.lookup_id)
        except KeyError as exc:
            raise DirectMessageActionError(
                "NOT_FOUND", "私信动作、草稿或目标不存在。", status=404
            ) from exc
        if action.status == "approved" and self._approval_is_current(action):
            return action
        renewing_expired_approval = action.status == "approved"
        if action.status != "pending_approval" and not renewing_expired_approval:
            raise DirectMessageActionError(
                "INVALID_STATE_TRANSITION",
                f"当前私信动作状态不能批准：{action.status}",
                status=409,
            )
        if draft.status not in {"needs_review", "approved"}:
            raise DirectMessageActionError(
                "DRAFT_NOT_READY", "当前草稿已失效，请重新生成审批。", status=409
            )
        if draft.text_sha256 != action.message_sha256:
            raise DirectMessageActionError(
                "DRAFT_CHANGED", "草稿内容已变化，请重新创建私信动作。", status=409
            )
        self._require_bound_lookup(action, lookup)
        approval_id = f"dm_approval_{uuid.uuid4().hex}"
        expires_at = _iso(_now() + timedelta(seconds=expires_in_seconds))
        now = _iso(_now())
        with self.database.transaction() as conn:
            if draft.status == "needs_review":
                result = conn.execute(
                    """
                    UPDATE reply_drafts
                    SET status = 'approved', updated_at = ?
                    WHERE workspace_id = ? AND id = ?
                      AND status = 'needs_review' AND text_sha256 = ?
                    """,
                    (
                        now,
                        workspace_id,
                        draft.id,
                        draft.text_sha256,
                    ),
                )
                if result.rowcount != 1:
                    raise DirectMessageActionError(
                        "DRAFT_CHANGED",
                        "草稿在批准时发生变化，请重新检查。",
                        status=409,
                    )
            if renewing_expired_approval:
                result = conn.execute(
                    """
                    UPDATE direct_message_actions
                    SET approval_id = ?, approval_expires_at = ?, updated_at = ?
                    WHERE workspace_id = ? AND id = ?
                      AND status = 'approved'
                      AND approval_id = ?
                      AND approval_expires_at = ?
                      AND message_sha256 = ?
                    """,
                    (
                        approval_id,
                        expires_at,
                        now,
                        workspace_id,
                        action.id,
                        action.approval_id,
                        action.approval_expires_at,
                        draft.text_sha256,
                    ),
                )
            else:
                result = conn.execute(
                    """
                    UPDATE direct_message_actions
                    SET status = 'approved', approval_id = ?,
                        approval_expires_at = ?, updated_at = ?
                    WHERE workspace_id = ? AND id = ?
                      AND status = 'pending_approval'
                      AND message_sha256 = ?
                    """,
                    (
                        approval_id,
                        expires_at,
                        now,
                        workspace_id,
                        action.id,
                        draft.text_sha256,
                    ),
                )
            if result.rowcount != 1:
                raise DirectMessageActionError(
                    "INVALID_STATE_TRANSITION",
                    "私信动作已被其他操作处理。",
                    status=409,
                )
            conn.execute(
                """
                INSERT INTO audit_events(
                    id, workspace_id, actor, action, target, result,
                    payload_json, created_at
                ) VALUES (?, ?, ?, 'direct_message_action.approved', ?,
                          'approved', ?, ?)
                """,
                (
                    f"audit_{uuid.uuid4().hex}",
                    workspace_id,
                    actor,
                    action.id,
                    json.dumps(
                        {
                            "approval_expires_at": expires_at,
                            "draft_id": draft.id,
                            "message_sha256": draft.text_sha256,
                            "target_fingerprint": action.target_fingerprint,
                        },
                        ensure_ascii=False,
                        separators=(",", ":"),
                        sort_keys=True,
                    ),
                    now,
                ),
            )
        return self.actions.get(workspace_id, action.id)

    def confirm_target(
        self,
        *,
        workspace_id: str,
        action_id: str,
        observed_profile_url: str,
        observed_douyin_id: str,
        dispatch_owner: str,
    ) -> DirectMessageActionRecord:
        try:
            action = self.actions.get(workspace_id, action_id)
            lookup = self.lookups.get(workspace_id, action.lookup_id)
            draft = self.evidence.get_reply_draft(workspace_id, action.draft_id)
        except KeyError as exc:
            raise DirectMessageActionError(
                "NOT_FOUND", "私信动作绑定记录不存在。", status=404
            ) from exc
        if action.status != "approved" or not self._approval_is_current(action):
            raise DirectMessageActionError(
                "APPROVAL_EXPIRED",
                "私信审批不存在或已过期，请回到页面重新确认。",
                status=409,
            )
        self._require_bound_lookup(action, lookup)
        if (
            observed_profile_url.strip() != action.target_profile_url
            or _normalize_public_id(observed_douyin_id)
            != _normalize_public_id(action.target_douyin_id)
        ):
            raise DirectMessageActionError(
                "TARGET_MISMATCH",
                "浏览器中的公开主页或抖音号与审批目标不一致。",
                status=409,
            )
        if (
            draft.status != "approved"
            or draft.text_sha256 != action.message_sha256
        ):
            raise DirectMessageActionError(
                "DRAFT_CHANGED", "已批准草稿已变化，禁止发送。", status=409
            )
        try:
            verified = self.actions.claim_target_verified(
                workspace_id=workspace_id,
                action_id=action.id,
                approval_id=action.approval_id or "",
                dispatch_owner=dispatch_owner,
            )
        except InvalidStateTransition as exc:
            raise DirectMessageActionError(exc.code, str(exc), status=409) from exc
        self.audit.append(
            workspace_id=workspace_id,
            actor=dispatch_owner,
            action="direct_message_target.verified",
            target=action.id,
            result="target_verified",
            payload={"target_fingerprint": action.target_fingerprint},
        )
        return verified

    def claim_dispatch(
        self,
        *,
        workspace_id: str,
        action_id: str,
        dispatch_owner: str,
    ) -> DirectMessageDispatchPermit:
        try:
            action = self.actions.get(workspace_id, action_id)
            draft = self.evidence.get_reply_draft(workspace_id, action.draft_id)
        except KeyError as exc:
            raise DirectMessageActionError(
                "NOT_FOUND", "私信动作或草稿不存在。", status=404
            ) from exc
        if action.status != "target_verified":
            raise DirectMessageActionError(
                "INVALID_STATE_TRANSITION",
                "当前私信动作不能获取发送许可。",
                status=409,
            )
        if action.authorization_kind == "automatic":
            self._require_automatic_dispatch_allowed(workspace_id, action)
        if draft.status != "approved" or draft.text_sha256 != action.message_sha256:
            raise DirectMessageActionError(
                "DRAFT_CHANGED", "已批准草稿已变化，禁止发送。", status=409
            )
        token = f"dm_dispatch_{uuid.uuid4().hex}"
        token_sha = hashlib.sha256(token.encode("utf-8")).hexdigest()
        try:
            dispatched = self.actions.claim_dispatch(
                workspace_id=workspace_id,
                action_id=action.id,
                dispatch_owner=dispatch_owner,
                dispatch_token_sha256=token_sha,
                actor=dispatch_owner,
            )
        except InvalidStateTransition as exc:
            raise DirectMessageActionError(exc.code, str(exc), status=409) from exc
        return DirectMessageDispatchPermit(
            action=dispatched,
            dispatch_token=token,
            message_text=draft.text,
        )

    def submit_result(
        self,
        *,
        workspace_id: str,
        action_id: str,
        status: str,
        verification: dict[str, Any],
        actor: str,
    ) -> DirectMessageActionRecord:
        if status not in _RESULT_STATUSES:
            raise DirectMessageActionError(
                "INVALID_REQUEST", "私信结果状态无效。", status=422
            )
        safe_verification = {
            key: value
            for key, value in verification.items()
            if key
            in {
                "code",
                "message_sha256",
                "profile_url",
                "read_back",
                "risk_control",
            }
            and isinstance(value, (bool, str))
        }
        try:
            finalized = self.actions.finalize(
                workspace_id=workspace_id,
                action_id=action_id,
                status=status,
                verification=safe_verification,
                actor=actor,
            )
            if (
                finalized.authorization_kind == "automatic"
                and status in _AUTOMATION_RISK_STATUSES
            ):
                reason = str(safe_verification.get("code") or status)
                self.trip_automation_circuit(
                    workspace_id=workspace_id,
                    reason=f"自动私信动作 {action_id} 触发风险：{reason}",
                    actor=actor,
                )
            return finalized
        except KeyError as exc:
            raise DirectMessageActionError(
                "NOT_FOUND", "私信动作不存在。", status=404
            ) from exc
        except InvalidStateTransition as exc:
            raise DirectMessageActionError(exc.code, str(exc), status=409) from exc

    def get(
        self, workspace_id: str, action_id: str
    ) -> DirectMessageActionRecord:
        try:
            return self.actions.get(workspace_id, action_id)
        except KeyError as exc:
            raise DirectMessageActionError(
                "NOT_FOUND", "私信动作不存在。", status=404
            ) from exc

    def list(
        self, workspace_id: str, *, limit: int = 100
    ) -> list[DirectMessageActionRecord]:
        return self.actions.list(workspace_id, limit=limit)

    def to_dict(
        self, action: DirectMessageActionRecord, *, include_message: bool = True
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "approvalExpiresAt": action.approval_expires_at,
            "approvalId": action.approval_id,
            "authorizationKind": action.authorization_kind,
            "createdAt": action.created_at,
            "dispatchedAt": action.dispatched_at,
            "draftId": action.draft_id,
            "id": action.id,
            "leadId": action.lead_id,
            "localDate": action.local_date,
            "lookupId": action.lookup_id,
            "messageRuleId": action.message_rule_id,
            "messageRuleVersion": action.message_rule_version,
            "messageSha256": action.message_sha256,
            "status": action.status,
            "targetDouyinId": action.target_douyin_id,
            "targetFingerprint": action.target_fingerprint,
            "targetNickname": action.target_nickname,
            "targetProfileUrl": action.target_profile_url,
            "updatedAt": action.updated_at,
            "verification": action.verification,
        }
        if include_message:
            draft = self.evidence.get_reply_draft(
                action.workspace_id, action.draft_id
            )
            payload["messageText"] = draft.text
        return payload

    @staticmethod
    def _approval_is_current(action: DirectMessageActionRecord) -> bool:
        if not action.approval_id or not action.approval_expires_at:
            return False
        try:
            expires_at = datetime.fromisoformat(action.approval_expires_at)
        except ValueError:
            return False
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        return expires_at > _now()

    @staticmethod
    def _require_bound_lookup(action, lookup) -> None:
        if (
            lookup.status != "verified"
            or lookup.profile_url != action.target_profile_url
            or _normalize_public_id(lookup.douyin_id or "")
            != _normalize_public_id(action.target_douyin_id)
        ):
            raise DirectMessageActionError(
                "TARGET_CHANGED",
                "公开主页或抖音号已变化，请重新核对目标。",
                status=409,
            )

    def _require_automatic_dispatch_allowed(
        self, workspace_id: str, action: DirectMessageActionRecord
    ) -> None:
        policy = self.automation.get_or_create(workspace_id)
        if (
            policy.mode != "automatic"
            or policy.circuit_breaker_open
            or action.message_rule_id not in policy.enabled_rule_ids
        ):
            raise DirectMessageActionError(
                "AUTOMATION_DISABLED",
                "自动模式已停止，当前动作必须回到人工审核。",
                status=409,
            )
        try:
            rule = self.rules.get(workspace_id, action.message_rule_id)
        except KeyError as exc:
            raise DirectMessageActionError(
                "AUTOMATION_DISABLED", "绑定的消息规则已不存在。", status=409
            ) from exc
        if not rule.enabled:
            raise DirectMessageActionError(
                "AUTOMATION_DISABLED", "绑定的消息规则已停用。", status=409
            )
        dispatched = self.actions.count_dispatched_for_date(
            workspace_id, action.local_date
        )
        if dispatched >= policy.daily_cap:
            raise DirectMessageActionError(
                "AUTOMATION_DAILY_CAP_REACHED",
                "今日自动私信额度已用尽。",
                status=409,
            )
