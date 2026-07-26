"""Rule-grounded draft generation for verified live-room leads."""

from __future__ import annotations

import hashlib

from plugins.douyin_lead.domain.models import ReplyDraftRecord
from plugins.douyin_lead.storage.database import DouyinLeadDatabase
from plugins.douyin_lead.storage.repositories import (
    AuditEventRepository,
    EvidenceRepository,
    LeadRuleMatchRepository,
    ProfileLookupRepository,
)


_PROHIBITED_PHRASES = ("加微信", "百分百", "保证有效", "绝对治愈")


class LiveLeadDraftError(RuntimeError):
    def __init__(self, code: str, message: str, *, status: int) -> None:
        super().__init__(message)
        self.code = code
        self.status = status
        self.retryable = False


class LiveLeadDraftService:
    def __init__(self, database: DouyinLeadDatabase) -> None:
        self.database = database
        self.evidence = EvidenceRepository(database)
        self.matches = LeadRuleMatchRepository(database)
        self.lookups = ProfileLookupRepository(database)
        self.audit = AuditEventRepository(database)

    def ensure_for_lookup(
        self,
        *,
        workspace_id: str,
        lookup_id: str,
    ) -> ReplyDraftRecord:
        self.database.initialize()
        try:
            lookup = self.lookups.get(workspace_id, lookup_id)
        except KeyError as exc:
            raise LiveLeadDraftError(
                "NOT_FOUND", "公开抖音号核对任务不存在。", status=404
            ) from exc
        if lookup.status != "verified" or not lookup.lead_id:
            raise LiveLeadDraftError(
                "LOOKUP_NOT_VERIFIED",
                "只有已核对抖音号的直播高价值用户才能生成私信草稿。",
                status=409,
            )
        return self.ensure_for_lead(
            workspace_id=workspace_id,
            lead_id=lookup.lead_id,
        )

    def ensure_for_lead(
        self,
        *,
        workspace_id: str,
        lead_id: str,
    ) -> ReplyDraftRecord:
        self.database.initialize()
        try:
            lead = self.evidence.get_lead(workspace_id, lead_id)
            match = self.matches.get_for_lead(workspace_id, lead_id)
        except KeyError as exc:
            raise LiveLeadDraftError(
                "NOT_FOUND", "直播高价值用户或规则快照不存在。", status=404
            ) from exc
        if lead.source_kind != "live_event":
            raise LiveLeadDraftError(
                "INVALID_REQUEST", "该线索不是直播高价值用户。", status=422
            )
        lookup = self.lookups.get_for_lead(workspace_id, lead_id)
        if (
            lookup is None
            or lookup.status != "verified"
            or not lookup.profile_url
            or not lookup.douyin_id
        ):
            raise LiveLeadDraftError(
                "LOOKUP_NOT_VERIFIED",
                "请先完成公开主页和抖音号核对。",
                status=409,
            )
        existing = self.evidence.list_reply_drafts(workspace_id, lead_id)
        active = next(
            (
                draft
                for draft in existing
                if draft.status
                in {"generated", "needs_review", "approved"}
            ),
            None,
        )
        if active is not None:
            return active

        template = str(match.rule_snapshot.get("reply_template") or "").strip()
        text = self._render(
            template,
            nickname=lookup.nickname,
            douyin_id=lookup.douyin_id,
        )
        if not text or len(text) > 500:
            raise LiveLeadDraftError(
                "INVALID_MESSAGE_TEMPLATE",
                "规则模板生成的私信必须为 1 到 500 个字符。",
                status=422,
            )
        findings = [
            f"包含受限表述：{phrase}"
            for phrase in _PROHIBITED_PHRASES
            if phrase in text
        ]
        template_sha = hashlib.sha256(template.encode("utf-8")).hexdigest()
        text_sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
        draft = self.evidence.create_reply_draft(
            workspace_id=workspace_id,
            lead_id=lead_id,
            knowledge_refs=[
                {
                    "id": match.message_rule_id,
                    "label": str(match.rule_snapshot.get("name") or "消息规则"),
                    "template_sha256": template_sha,
                    "version": (
                        f"message-rule:{match.message_rule_id}:"
                        f"v{match.message_rule_version}"
                    ),
                }
            ],
            text=text,
            text_sha256=text_sha,
            model_ref="deterministic/message-rule-template",
            status="needs_review",
            policy_findings=findings,
        )
        self.audit.append(
            workspace_id=workspace_id,
            actor="system",
            action="direct_message_draft.created",
            target=draft.id,
            result="needs_review",
            payload={
                "lead_id": lead_id,
                "lookup_id": lookup.id,
                "message_rule_id": match.message_rule_id,
                "message_rule_version": match.message_rule_version,
                "text_sha256": text_sha,
            },
        )
        return draft

    @staticmethod
    def _render(template: str, *, nickname: str, douyin_id: str) -> str:
        replacements = {
            "{{nickname}}": nickname,
            "{{douyin_id}}": douyin_id,
            "{nickname}": nickname,
            "{douyin_id}": douyin_id,
        }
        rendered = template
        for marker, value in replacements.items():
            rendered = rendered.replace(marker, value)
        return rendered.strip()
