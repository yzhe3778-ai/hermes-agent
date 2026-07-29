"""Deterministic qualification for persisted Douyin live comments."""

from __future__ import annotations

import hashlib
import json
import unicodedata
import uuid
from dataclasses import dataclass
from typing import Any

from plugins.douyin_lead.domain.models import (
    LeadRecord,
    LeadRuleMatchRecord,
    LiveEventRecord,
    MessageRuleRecord,
    PublicProfileLookupRecord,
)
from plugins.douyin_lead.domain.benchmarks import (
    BenchmarkValidationError,
    canonical_public_douyin_profile_url,
)
from plugins.douyin_lead.storage.database import DouyinLeadDatabase
from plugins.douyin_lead.storage.repositories import (
    EvidenceRepository,
    LeadRuleMatchRepository,
    MessageRuleRepository,
    ProfileLookupRepository,
)


def normalize_match_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", str(value or ""))
    return " ".join(normalized.split()).casefold()


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex}"


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


@dataclass(frozen=True)
class LiveLeadQualificationResult:
    lead: LeadRecord
    match: LeadRuleMatchRecord
    lookup: PublicProfileLookupRecord | None
    created: bool


@dataclass(frozen=True)
class LiveLeadWorkflowRecord:
    lead: LeadRecord
    event: LiveEventRecord
    match: LeadRuleMatchRecord
    lookup: PublicProfileLookupRecord | None


class MessageRuleValidationError(ValueError):
    pass


class MessageRuleService:
    def __init__(self, database: DouyinLeadDatabase) -> None:
        self.database = database
        self.rules = MessageRuleRepository(database)

    @staticmethod
    def _validate(
        *,
        name: str,
        keywords: list[str],
        reply_template: str,
    ) -> tuple[str, list[str], list[str], str]:
        clean_name = " ".join(str(name or "").split())
        if not clean_name or len(clean_name) > 120:
            raise MessageRuleValidationError("规则名称不能为空且最多 120 个字符。")
        if len(keywords) > 20:
            raise MessageRuleValidationError("每条规则最多包含 20 个关键词。")
        display_keywords: list[str] = []
        normalized_keywords: list[str] = []
        seen: set[str] = set()
        for value in keywords:
            display = " ".join(str(value or "").split())
            normalized = normalize_match_text(display)
            if not normalized or len(display) > 80 or normalized in seen:
                continue
            seen.add(normalized)
            display_keywords.append(display)
            normalized_keywords.append(normalized)
        if not normalized_keywords:
            raise MessageRuleValidationError("请至少填写一个有效关键词。")
        template = str(reply_template or "").strip()
        if not template or len(template) > 2_000:
            raise MessageRuleValidationError("回复模板不能为空且最多 2000 个字符。")
        return clean_name, display_keywords, normalized_keywords, template

    def create(
        self,
        *,
        workspace_id: str,
        name: str,
        keywords: list[str],
        reply_template: str,
        enabled: bool = True,
    ) -> MessageRuleRecord:
        self.database.initialize()
        clean_name, display, normalized, template = self._validate(
            name=name,
            keywords=keywords,
            reply_template=reply_template,
        )
        return self.rules.create(
            workspace_id=workspace_id,
            name=clean_name,
            keywords=display,
            normalized_keywords=normalized,
            reply_template=template,
            enabled=enabled,
        )

    def update(
        self,
        *,
        workspace_id: str,
        rule_id: str,
        name: str,
        keywords: list[str],
        reply_template: str,
        enabled: bool,
    ) -> MessageRuleRecord:
        self.database.initialize()
        clean_name, display, normalized, template = self._validate(
            name=name,
            keywords=keywords,
            reply_template=reply_template,
        )
        return self.rules.update(
            workspace_id=workspace_id,
            rule_id=rule_id,
            name=clean_name,
            keywords=display,
            normalized_keywords=normalized,
            reply_template=template,
            enabled=enabled,
        )

    def list(self, workspace_id: str) -> list[MessageRuleRecord]:
        self.database.initialize()
        return self.rules.list(workspace_id)


class LiveLeadQualificationService:
    def __init__(self, database: DouyinLeadDatabase) -> None:
        self.database = database
        self.evidence = EvidenceRepository(database)
        self.matches = LeadRuleMatchRepository(database)
        self.lookups = ProfileLookupRepository(database)

    def qualify(
        self,
        *,
        workspace_id: str,
        room_url: str,
        event: LiveEventRecord,
    ) -> LiveLeadQualificationResult | None:
        if event.event_type != "comment":
            return None
        source_text = str(event.payload.get("text") or "")
        normalized_text = normalize_match_text(source_text)
        if not normalized_text:
            return None

        with self.database.connection() as conn:
            rule_rows = conn.execute(
                """
                SELECT * FROM message_rules
                WHERE workspace_id = ? AND enabled = 1
                ORDER BY created_at, id
                """,
                (workspace_id,),
            ).fetchall()
        matched_rules: list[tuple[MessageRuleRecord, list[str]]] = []
        rules = MessageRuleRepository(self.database)
        for row in rule_rows:
            rule = rules.get(workspace_id, row["id"])
            matched = [
                keyword
                for keyword in rule.normalized_keywords
                if keyword in normalized_text
            ]
            if matched:
                matched_rules.append((rule, matched))
        if not matched_rules:
            return None
        selected, _primary_keywords = matched_rules[0]
        selected_keywords = list(
            dict.fromkeys(
                keyword
                for _rule, keywords in matched_rules
                for keyword in keywords
            )
        )

        nickname = " ".join(str(event.payload.get("author_label") or "").split())[:240]
        raw_profile_url = str(event.payload.get("author_profile_url") or "").strip()
        try:
            profile_url = canonical_public_douyin_profile_url(raw_profile_url).profile_url
        except BenchmarkValidationError:
            profile_url = None
        if profile_url and not profile_url.startswith("https://www.douyin.com/user/"):
            profile_url = None
        source_sha = hashlib.sha256(source_text.encode("utf-8")).hexdigest()
        lead_id = _id("lead")
        lookup_id = _id("profile_lookup")
        now = event.observed_at
        snapshot = {
            "all_matches": [
                {
                    "id": rule.id,
                    "matched_keywords": keywords,
                    "name": rule.name,
                    "version": rule.version,
                }
                for rule, keywords in matched_rules
            ],
            "id": selected.id,
            "name": selected.name,
            "keywords": selected.keywords,
            "normalized_keywords": selected.normalized_keywords,
            "reply_template": selected.reply_template,
            "version": selected.version,
        }
        with self.database.transaction() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO leads(
                    id, workspace_id, source_kind, source_id, intent_score,
                    intent_labels_json, risk_labels_json, status, rationale,
                    created_at, updated_at
                ) VALUES (?, ?, 'live_event', ?, 100, ?, '[]', 'qualified', ?, ?, ?)
                """,
                (
                    lead_id,
                    workspace_id,
                    event.id,
                    _json(
                        [
                            "keyword_match",
                            *[f"rule:{rule.id}" for rule, _ in matched_rules],
                        ]
                    ),
                    "命中关键词规则："
                    + "、".join(rule.name for rule, _ in matched_rules),
                    now,
                    now,
                ),
            )
            lead_row = conn.execute(
                """
                SELECT * FROM leads
                WHERE workspace_id = ? AND source_kind = 'live_event'
                  AND source_id = ?
                """,
                (workspace_id, event.id),
            ).fetchone()
            persisted_lead_id = lead_row["id"]
            match_insert = conn.execute(
                """
                INSERT OR IGNORE INTO lead_rule_matches(
                    lead_id, workspace_id, live_event_id, message_rule_id,
                    message_rule_version, rule_snapshot_json,
                    matched_keywords_json, source_text_sha256, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    persisted_lead_id,
                    workspace_id,
                    event.id,
                    selected.id,
                    selected.version,
                    _json(snapshot),
                    _json(selected_keywords),
                    source_sha,
                    now,
                ),
            )
            if nickname:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO native_profile_lookups(
                        id, workspace_id, lead_id, live_event_id, nickname,
                        room_url, source, status, profile_url, douyin_id,
                        attempt_count, failure_code, failure_message, claimed_at,
                        resolved_at, created_at, updated_at
                    ) VALUES (
                        ?, ?, ?, ?, ?, ?, ?, 'queued',
                        ?, NULL, 0, NULL, NULL, NULL, NULL, ?, ?
                    )
                    """,
                    (
                        lookup_id,
                        workspace_id,
                        persisted_lead_id,
                        event.id,
                        nickname,
                        room_url,
                        (
                            "live-comment-profile-link"
                            if profile_url
                            else "live-lead-qualification"
                        ),
                        profile_url,
                        now,
                        now,
                    ),
                )
            if match_insert.rowcount == 1:
                conn.execute(
                    """
                    INSERT INTO audit_events(
                        id, workspace_id, actor, action, target, result,
                        payload_json, created_at
                    ) VALUES (
                        ?, ?, 'system', 'live_lead_qualified', ?, 'qualified', ?, ?
                    )
                    """,
                    (
                        _id("audit"),
                        workspace_id,
                        persisted_lead_id,
                        _json(
                            {
                                "live_event_id": event.id,
                                "message_rule_id": selected.id,
                                "message_rule_version": selected.version,
                                "matched_rule_ids": [
                                    rule.id for rule, _ in matched_rules
                                ],
                                "matched_keywords": selected_keywords,
                                "lookup_enqueued": bool(nickname),
                                "profile_link_collected": bool(profile_url),
                            }
                        ),
                        now,
                    ),
                )

        lead = self.evidence.get_lead(workspace_id, persisted_lead_id)
        match = self.matches.get_for_lead(workspace_id, persisted_lead_id)
        lookup = None
        if nickname:
            with self.database.connection() as conn:
                row = conn.execute(
                    """
                    SELECT id FROM native_profile_lookups
                    WHERE workspace_id = ? AND lead_id = ?
                    """,
                    (workspace_id, persisted_lead_id),
                ).fetchone()
            if row is not None:
                lookup = self.lookups.get(workspace_id, row["id"])
        return LiveLeadQualificationResult(
            lead=lead,
            match=match,
            lookup=lookup,
            created=match_insert.rowcount == 1,
        )

    def list(
        self, workspace_id: str, *, limit: int = 100
    ) -> list[LiveLeadWorkflowRecord]:
        with self.database.connection() as conn:
            rows = conn.execute(
                """
                SELECT leads.id AS lead_id, live_events.id AS event_id
                FROM leads
                JOIN lead_rule_matches ON lead_rule_matches.lead_id = leads.id
                JOIN live_events ON live_events.id = lead_rule_matches.live_event_id
                WHERE leads.workspace_id = ? AND leads.source_kind = 'live_event'
                ORDER BY leads.created_at DESC, leads.id DESC
                LIMIT ?
                """,
                (workspace_id, limit),
            ).fetchall()
        return [
            self.get(workspace_id, row["lead_id"])
            for row in rows
        ]

    def get(
        self, workspace_id: str, lead_id: str
    ) -> LiveLeadWorkflowRecord:
        lead = self.evidence.get_lead(workspace_id, lead_id)
        if lead.source_kind != "live_event":
            raise KeyError(lead_id)
        match = self.matches.get_for_lead(workspace_id, lead_id)
        with self.database.connection() as conn:
            event_row = conn.execute(
                """
                SELECT * FROM live_events
                WHERE workspace_id = ? AND id = ?
                """,
                (workspace_id, match.live_event_id),
            ).fetchone()
            lookup_row = conn.execute(
                """
                SELECT id FROM native_profile_lookups
                WHERE workspace_id = ? AND lead_id = ?
                """,
                (workspace_id, lead_id),
            ).fetchone()
        if event_row is None:
            raise KeyError(match.live_event_id)
        event = LiveEventRecord(
            id=event_row["id"],
            workspace_id=event_row["workspace_id"],
            live_session_id=event_row["live_session_id"],
            event_type=event_row["event_type"],
            event_key=event_row["event_key"],
            payload=json.loads(event_row["payload_json"]),
            observed_at=event_row["observed_at"],
        )
        lookup = (
            self.lookups.get(workspace_id, lookup_row["id"])
            if lookup_row is not None
            else None
        )
        return LiveLeadWorkflowRecord(
            lead=lead,
            event=event,
            match=match,
            lookup=lookup,
        )
