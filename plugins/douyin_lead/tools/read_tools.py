"""Bounded Agent tools for the isolated Douyin lead workflow.

External private-message execution is exposed only through an approved,
target-bound, at-most-once dispatch permit. The browser action itself remains
inside the dedicated profile Skill.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Any, Callable

from plugins.douyin_lead.domain.drafts import DraftCandidate, DraftValidationError
from plugins.douyin_lead.domain.direct_message_actions import (
    DirectMessageActionError,
    DirectMessageActionService,
)
from plugins.douyin_lead.domain.knowledge import KnowledgeError
from plugins.douyin_lead.domain.native_chrome_handoff import (
    claim_lookup,
    enqueue_lookup,
    get_lookup,
    list_lookups,
    save_verified_lookup,
    submit_lookup_result,
)
from plugins.douyin_lead.domain.scoring import AnalysisValidationError, LeadAnalysis
from plugins.douyin_lead.domain.service import (
    DouyinLeadService,
    DouyinLeadServiceError,
    collection_job_to_dict,
    lead_to_dict,
    reply_draft_to_dict,
)
from plugins.douyin_lead.domain.state_machine import InvalidStateTransition


_WORKSPACE_ID = "local-default"
_MAX_LIST_LIMIT = 200


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[..., str]

    @property
    def schema(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
        }


def _json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)


def _success(**payload: Any) -> str:
    return _json({"ok": True, **payload})


def _error(code: str, message: str, *, retryable: bool = False) -> str:
    return _json({
        "ok": False,
        "error": {"code": code, "message": message, "retryable": retryable},
    })


def _service() -> DouyinLeadService:
    return DouyinLeadService()


def _limit(args: dict[str, Any], *, default: int = 50) -> int:
    value = args.get("limit", default)
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or not 1 <= value <= _MAX_LIST_LIMIT
    ):
        raise ValueError(f"limit must be an integer between 1 and {_MAX_LIST_LIMIT}")
    return value


def _optional_string(args: dict[str, Any], key: str, *, max_length: int) -> str | None:
    value = args.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{key} must be a string")
    normalized = " ".join(value.split())
    if not normalized or len(normalized) > max_length:
        raise ValueError(f"{key} is invalid")
    return normalized


def _required_string(args: dict[str, Any], key: str, *, max_length: int) -> str:
    value = _optional_string(args, key, max_length=max_length)
    if value is None:
        raise ValueError(f"{key} is required")
    return value


def _string_list(
    args: dict[str, Any],
    key: str,
    *,
    max_items: int,
    max_length: int,
    required: bool = False,
) -> tuple[str, ...]:
    value = args.get(key)
    if value is None:
        if required:
            raise ValueError(f"{key} is required")
        return ()
    if not isinstance(value, list) or len(value) > max_items:
        raise ValueError(f"{key} must be a list with at most {max_items} items")
    normalized: list[str] = []
    for item in value:
        if not isinstance(item, str):
            raise ValueError(f"{key} must contain strings")
        text = " ".join(item.split())
        if not text or len(text) > max_length:
            raise ValueError(f"{key} contains an invalid item")
        normalized.append(text)
    if required and not normalized:
        raise ValueError(f"{key} requires at least one item")
    if len(set(normalized)) != len(normalized):
        raise ValueError(f"{key} contains duplicates")
    return tuple(normalized)


def _safe_call(callback: Callable[[], str]) -> str:
    try:
        return callback()
    except DouyinLeadServiceError as exc:
        return _error(exc.code, str(exc), retryable=exc.retryable)
    except DirectMessageActionError as exc:
        return _error(exc.code, str(exc), retryable=exc.retryable)
    except (
        AnalysisValidationError,
        DraftValidationError,
        KnowledgeError,
        ValueError,
    ) as exc:
        return _error("INVALID_REQUEST", str(exc))
    except KeyError as exc:
        return _error("NOT_FOUND", f"记录不存在：{exc.args[0]}")
    except InvalidStateTransition as exc:
        return _error(exc.code, str(exc))
    except Exception:
        return _error(
            "INTERNAL_ERROR",
            "抖音获客本地工具执行失败，未返回底层路径或凭据。",
            retryable=True,
        )


def handle_health(_args: dict[str, Any], **_: Any) -> str:
    return _safe_call(lambda: _success(health=_service().health()))


def handle_list_jobs(args: dict[str, Any], **_: Any) -> str:
    def run() -> str:
        jobs = _service().list_jobs(_WORKSPACE_ID, limit=_limit(args))
        return _success(
            items=[collection_job_to_dict(job) for job in jobs], nextCursor=None
        )

    return _safe_call(run)


def handle_list_evidence(args: dict[str, Any], **_: Any) -> str:
    def run() -> str:
        items = _service().list_unscored_evidence(_WORKSPACE_ID, limit=_limit(args))
        return _success(items=items, nextCursor=None)

    return _safe_call(run)


def handle_list_leads(args: dict[str, Any], **_: Any) -> str:
    def run() -> str:
        min_score = args.get("min_intent_score")
        if min_score is not None and (
            isinstance(min_score, bool)
            or not isinstance(min_score, int)
            or not 0 <= min_score <= 100
        ):
            raise ValueError("min_intent_score must be an integer between 0 and 100")
        leads, next_cursor = _service().list_leads(
            _WORKSPACE_ID,
            cursor=_optional_string(args, "cursor", max_length=100),
            limit=_limit(args),
            min_intent_score=min_score,
            risk_label=_optional_string(args, "risk_label", max_length=80),
            status=_optional_string(args, "status", max_length=40),
        )
        return _success(
            items=[lead_to_dict(lead) for lead in leads], nextCursor=next_cursor
        )

    return _safe_call(run)


def handle_get_lead(args: dict[str, Any], **_: Any) -> str:
    def run() -> str:
        detail = _service().get_lead_detail(
            _WORKSPACE_ID,
            _required_string(args, "lead_id", max_length=180),
        )
        return _success(**detail)

    return _safe_call(run)


def handle_list_knowledge(_args: dict[str, Any], **_: Any) -> str:
    return _safe_call(
        lambda: _success(items=_service().list_knowledge(include_text=False))
    )


def handle_get_knowledge(args: dict[str, Any], **_: Any) -> str:
    def run() -> str:
        item_ids = _string_list(
            args,
            "knowledge_ids",
            max_items=8,
            max_length=180,
            required=True,
        )
        snapshots = _service().knowledge.snapshot(item_ids)
        return _success(
            items=[{**item.reference(), "text": item.text} for item in snapshots]
        )

    return _safe_call(run)


def handle_submit_analysis(args: dict[str, Any], **_: Any) -> str:
    def run() -> str:
        analysis = LeadAnalysis.from_mapping(
            args, model_ref="hermes-agent/typed-submission"
        )
        lead = _service().submit_analysis(
            _WORKSPACE_ID,
            source_id=_required_string(args, "source_id", max_length=180),
            source_kind=_required_string(args, "source_kind", max_length=40),
            analysis=analysis,
        )
        return _success(lead=lead_to_dict(lead))

    return _safe_call(run)


def handle_submit_draft(args: dict[str, Any], **_: Any) -> str:
    def run() -> str:
        candidate = DraftCandidate.from_mapping(args)
        draft = _service().save_submitted_draft(
            _WORKSPACE_ID,
            _required_string(args, "lead_id", max_length=180),
            candidate=candidate,
            knowledge_ids=_string_list(
                args,
                "knowledge_ids",
                max_items=8,
                max_length=180,
                required=True,
            ),
        )
        return _success(draft=reply_draft_to_dict(draft))

    return _safe_call(run)


def handle_enqueue_profile_lookup(args: dict[str, Any], **_: Any) -> str:
    def run() -> str:
        record = enqueue_lookup(
            _service().database,
            _WORKSPACE_ID,
            nickname=_required_string(args, "nickname", max_length=240),
            room_url=_required_string(args, "room_url", max_length=500),
        )
        return _success(lookup=asdict(record))

    return _safe_call(run)


def handle_list_profile_lookups(args: dict[str, Any], **_: Any) -> str:
    def run() -> str:
        items = list_lookups(_service().database, _WORKSPACE_ID, limit=_limit(args))
        return _success(items=[asdict(item) for item in items], nextCursor=None)

    return _safe_call(run)


def handle_submit_profile_lookup(args: dict[str, Any], **_: Any) -> str:
    def run() -> str:
        record = save_verified_lookup(
            _service().database,
            _WORKSPACE_ID,
            _required_string(args, "lookup_id", max_length=180),
            nickname=_required_string(args, "nickname", max_length=240),
            profile_url=_required_string(args, "profile_url", max_length=600),
            douyin_id=_required_string(args, "douyin_id", max_length=80),
        )
        return _success(lookup=asdict(record))

    return _safe_call(run)


def handle_get_profile_lookup(args: dict[str, Any], **_: Any) -> str:
    def run() -> str:
        record = get_lookup(
            _service().database,
            _WORKSPACE_ID,
            _required_string(args, "lookup_id", max_length=180),
        )
        return _success(lookup=asdict(record))

    return _safe_call(run)


def handle_claim_profile_lookup(args: dict[str, Any], **_: Any) -> str:
    def run() -> str:
        record = claim_lookup(
            _service().database,
            _WORKSPACE_ID,
            _required_string(args, "lookup_id", max_length=180),
        )
        return _success(lookup=asdict(record))

    return _safe_call(run)


def handle_submit_profile_lookup_result(
    args: dict[str, Any], **_: Any
) -> str:
    def run() -> str:
        record = submit_lookup_result(
            _service().database,
            _WORKSPACE_ID,
            _required_string(args, "lookup_id", max_length=180),
            status=_required_string(args, "status", max_length=40),
            profile_url=_optional_string(args, "profile_url", max_length=600),
            douyin_id=_optional_string(args, "douyin_id", max_length=80),
            failure_code=_optional_string(
                args, "failure_code", max_length=80
            ),
            failure_message=_optional_string(
                args, "failure_message", max_length=500
            ),
        )
        return _success(lookup=asdict(record))

    return _safe_call(run)


def handle_get_direct_message_action(
    args: dict[str, Any], **_: Any
) -> str:
    def run() -> str:
        service = DirectMessageActionService(_service().database)
        action = service.get(
            _WORKSPACE_ID,
            _required_string(args, "action_id", max_length=180),
        )
        return _success(action=service.to_dict(action))

    return _safe_call(run)


def handle_confirm_direct_message_target(
    args: dict[str, Any], **_: Any
) -> str:
    def run() -> str:
        service = DirectMessageActionService(_service().database)
        action = service.confirm_target(
            workspace_id=_WORKSPACE_ID,
            action_id=_required_string(args, "action_id", max_length=180),
            observed_profile_url=_required_string(
                args, "observed_profile_url", max_length=600
            ),
            observed_douyin_id=_required_string(
                args, "observed_douyin_id", max_length=80
            ),
            dispatch_owner=_required_string(
                args, "dispatch_owner", max_length=180
            ),
        )
        return _success(action=service.to_dict(action))

    return _safe_call(run)


def handle_claim_direct_message_dispatch(
    args: dict[str, Any], **_: Any
) -> str:
    def run() -> str:
        service = DirectMessageActionService(_service().database)
        permit = service.claim_dispatch(
            workspace_id=_WORKSPACE_ID,
            action_id=_required_string(args, "action_id", max_length=180),
            dispatch_owner=_required_string(
                args, "dispatch_owner", max_length=180
            ),
        )
        return _success(
            action=service.to_dict(permit.action, include_message=False),
            dispatch_token=permit.dispatch_token,
            message_text=permit.message_text,
        )

    return _safe_call(run)


def handle_submit_direct_message_result(
    args: dict[str, Any], **_: Any
) -> str:
    def run() -> str:
        verification = args.get("verification", {})
        if not isinstance(verification, dict):
            raise ValueError("verification must be an object")
        service = DirectMessageActionService(_service().database)
        action = service.submit_result(
            workspace_id=_WORKSPACE_ID,
            action_id=_required_string(args, "action_id", max_length=180),
            status=_required_string(args, "status", max_length=40),
            verification=verification,
            actor=_required_string(args, "actor", max_length=180),
        )
        return _success(action=service.to_dict(action))

    return _safe_call(run)


_NO_EXTRA = {"additionalProperties": False, "type": "object"}
_LIMIT = {"limit": {"type": "integer", "minimum": 1, "maximum": _MAX_LIST_LIMIT}}
_STRING_ARRAY = {"type": "array", "items": {"type": "string"}, "maxItems": 8}


TOOL_SPECS: tuple[ToolSpec, ...] = (
    ToolSpec(
        "douyin_lead_health",
        "Read non-secret readiness for the local Douyin lead workspace.",
        {**_NO_EXTRA, "properties": {}},
        handle_health,
    ),
    ToolSpec(
        "douyin_lead_list_jobs",
        "List local Douyin collection jobs. This tool cannot start or stop collection.",
        {**_NO_EXTRA, "properties": _LIMIT},
        handle_list_jobs,
    ),
    ToolSpec(
        "douyin_lead_list_evidence",
        "List normalized public comments that have not been scored. Raw collector paths are omitted.",
        {**_NO_EXTRA, "properties": _LIMIT},
        handle_list_evidence,
    ),
    ToolSpec(
        "douyin_lead_list_leads",
        "List locally scored lead records without private browser or collector state.",
        {
            **_NO_EXTRA,
            "properties": {
                **_LIMIT,
                "cursor": {"type": "string", "maxLength": 100},
                "min_intent_score": {"type": "integer", "minimum": 0, "maximum": 100},
                "risk_label": {"type": "string", "maxLength": 80},
                "status": {"enum": ["candidate", "qualified", "dismissed"]},
            },
        },
        handle_list_leads,
    ),
    ToolSpec(
        "douyin_lead_get_lead",
        "Read one lead with its normalized public evidence and local drafts.",
        {
            **_NO_EXTRA,
            "properties": {
                "lead_id": {"type": "string", "minLength": 1, "maxLength": 180}
            },
            "required": ["lead_id"],
        },
        handle_get_lead,
    ),
    ToolSpec(
        "douyin_lead_list_knowledge",
        "List versioned local knowledge item metadata without reading full text.",
        {**_NO_EXTRA, "properties": {}},
        handle_list_knowledge,
    ),
    ToolSpec(
        "douyin_lead_get_knowledge",
        "Read up to eight selected, bounded knowledge snippets for grounded analysis or drafting.",
        {
            **_NO_EXTRA,
            "properties": {"knowledge_ids": {**_STRING_ARRAY, "minItems": 1}},
            "required": ["knowledge_ids"],
        },
        handle_get_knowledge,
    ),
    ToolSpec(
        "douyin_lead_submit_analysis",
        "Validate and save a typed lead score for one existing public comment. This only writes the local plugin database.",
        {
            **_NO_EXTRA,
            "properties": {
                "source_id": {"type": "string", "minLength": 1, "maxLength": 180},
                "source_kind": {"const": "comment"},
                "intent_score": {"type": "integer", "minimum": 0, "maximum": 100},
                "intent_labels": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": 12,
                },
                "risk_labels": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": 12,
                },
                "rationale": {"type": "string", "minLength": 1, "maxLength": 2000},
            },
            "required": [
                "source_id",
                "source_kind",
                "intent_score",
                "intent_labels",
                "risk_labels",
                "rationale",
            ],
        },
        handle_submit_analysis,
    ),
    ToolSpec(
        "douyin_lead_submit_draft",
        "Validate and save one knowledge-grounded draft as needs_review. This never sends or types into Douyin.",
        {
            **_NO_EXTRA,
            "properties": {
                "lead_id": {"type": "string", "minLength": 1, "maxLength": 180},
                "text": {"type": "string", "minLength": 1, "maxLength": 500},
                "knowledge_ids": {**_STRING_ARRAY, "minItems": 1},
                "knowledge_ref_ids": _STRING_ARRAY,
                "factual_claims": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": 12,
                },
                "policy_findings": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": 20,
                },
            },
            "required": [
                "lead_id",
                "text",
                "knowledge_ids",
                "knowledge_ref_ids",
                "factual_claims",
                "policy_findings",
            ],
        },
        handle_submit_draft,
    ),
    ToolSpec(
        "douyin_lead_enqueue_profile_lookup",
        "Queue one public live-room nickname for read-only native Chrome profile lookup. No message or follow action is performed.",
        {
            **_NO_EXTRA,
            "properties": {
                "nickname": {"type": "string", "minLength": 1, "maxLength": 240},
                "room_url": {"type": "string", "pattern": "^https://live\\.douyin\\.com/"},
            },
            "required": ["nickname", "room_url"],
        },
        handle_enqueue_profile_lookup,
    ),
    ToolSpec(
        "douyin_lead_list_profile_lookups",
        "List public native Chrome lookup records and their verified status without browser credentials or storage.",
        {**_NO_EXTRA, "properties": _LIMIT},
        handle_list_profile_lookups,
    ),
    ToolSpec(
        "douyin_lead_get_profile_lookup",
        "Read one immutable public profile lookup task by ID.",
        {
            **_NO_EXTRA,
            "properties": {
                "lookup_id": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 180,
                }
            },
            "required": ["lookup_id"],
        },
        handle_get_profile_lookup,
    ),
    ToolSpec(
        "douyin_lead_claim_profile_lookup",
        "Atomically claim one queued public profile lookup before opening native Chrome.",
        {
            **_NO_EXTRA,
            "properties": {
                "lookup_id": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 180,
                }
            },
            "required": ["lookup_id"],
        },
        handle_claim_profile_lookup,
    ),
    ToolSpec(
        "douyin_lead_submit_profile_lookup_result",
        "Submit one structured public profile lookup result after a claimed read-only native Chrome check.",
        {
            **_NO_EXTRA,
            "properties": {
                "lookup_id": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 180,
                },
                "status": {
                    "enum": [
                        "verified",
                        "ambiguous",
                        "not_found",
                        "blocked",
                        "failed",
                    ]
                },
                "profile_url": {
                    "type": "string",
                    "pattern": "^https://www\\.douyin\\.com/user/",
                },
                "douyin_id": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 80,
                },
                "failure_code": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 80,
                },
                "failure_message": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 500,
                },
            },
            "required": ["lookup_id", "status"],
        },
        handle_submit_profile_lookup_result,
    ),
    ToolSpec(
        "douyin_lead_submit_profile_lookup",
        "Save a public profile URL and visible Douyin ID for one queued lookup after read-only native Chrome verification.",
        {
            **_NO_EXTRA,
            "properties": {
                "lookup_id": {"type": "string", "minLength": 1, "maxLength": 180},
                "nickname": {"type": "string", "minLength": 1, "maxLength": 240},
                "profile_url": {"type": "string", "pattern": "^https://www\\.douyin\\.com/user/"},
                "douyin_id": {"type": "string", "minLength": 1, "maxLength": 80},
            },
            "required": ["lookup_id", "nickname", "profile_url", "douyin_id"],
        },
        handle_submit_profile_lookup,
    ),
    ToolSpec(
        "douyin_lead_get_direct_message_action",
        "Read one approved private-message action and its canonical public target and draft binding.",
        {
            **_NO_EXTRA,
            "properties": {
                "action_id": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 180,
                }
            },
            "required": ["action_id"],
        },
        handle_get_direct_message_action,
    ),
    ToolSpec(
        "douyin_lead_confirm_direct_message_target",
        "Confirm that native Chrome shows the exact approved public profile and Douyin ID before requesting a dispatch permit.",
        {
            **_NO_EXTRA,
            "properties": {
                "action_id": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 180,
                },
                "observed_profile_url": {
                    "type": "string",
                    "pattern": "^https://www\\.douyin\\.com/user/",
                },
                "observed_douyin_id": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 80,
                },
                "dispatch_owner": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 180,
                },
            },
            "required": [
                "action_id",
                "observed_profile_url",
                "observed_douyin_id",
                "dispatch_owner",
            ],
        },
        handle_confirm_direct_message_target,
    ),
    ToolSpec(
        "douyin_lead_claim_direct_message_dispatch",
        "Atomically cross the external-write boundary and return the single-use approved message permit.",
        {
            **_NO_EXTRA,
            "properties": {
                "action_id": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 180,
                },
                "dispatch_owner": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 180,
                },
            },
            "required": ["action_id", "dispatch_owner"],
        },
        handle_claim_direct_message_dispatch,
    ),
    ToolSpec(
        "douyin_lead_submit_direct_message_result",
        "Persist read-back verification or a fail-closed private-message result. This never grants another dispatch.",
        {
            **_NO_EXTRA,
            "properties": {
                "action_id": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 180,
                },
                "status": {
                    "enum": [
                        "verified",
                        "verification_failed",
                        "unknown",
                        "blocked",
                    ]
                },
                "actor": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 180,
                },
                "verification": {
                    "additionalProperties": False,
                    "properties": {
                        "code": {"type": "string", "maxLength": 80},
                        "message_sha256": {
                            "type": "string",
                            "maxLength": 64,
                        },
                        "profile_url": {
                            "type": "string",
                            "maxLength": 600,
                        },
                        "read_back": {"type": "boolean"},
                        "risk_control": {"type": "boolean"},
                    },
                    "type": "object",
                },
            },
            "required": ["action_id", "status", "actor", "verification"],
        },
        handle_submit_direct_message_result,
    ),
)


def register_tools(ctx: Any) -> None:
    for spec in TOOL_SPECS:
        ctx.register_tool(
            name=spec.name,
            toolset="douyin_lead",
            schema=spec.schema,
            handler=spec.handler,
            description=spec.description,
            emoji="🔎",
        )
