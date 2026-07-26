"""Authoritative backend state transitions for Douyin lead workflows."""

from __future__ import annotations

from collections.abc import Mapping, Set


COLLECTION_JOB_TRANSITIONS: Mapping[str, Set[str]] = {
    "cancelled": frozenset(),
    "completed": frozenset(),
    "draft": frozenset({"queued", "cancelled"}),
    "failed": frozenset(),
    "paused": frozenset({"queued", "cancelled"}),
    "queued": frozenset({"running", "cancelled"}),
    "running": frozenset({"paused", "completed", "failed", "cancelled"}),
}

REPLY_ACTION_TRANSITIONS: Mapping[str, Set[str]] = {
    "approved": frozenset({"target_verified"}),
    "dispatched": frozenset({"verified", "verification_failed", "unknown"}),
    "pending_approval": frozenset({"approved"}),
    "target_verified": frozenset({"dispatched"}),
    "unknown": frozenset({"verified", "verification_failed", "unknown"}),
    "verification_failed": frozenset({"verified", "unknown", "verification_failed"}),
    "verified": frozenset(),
}

DIRECT_MESSAGE_ACTION_TRANSITIONS: Mapping[str, Set[str]] = {
    "approved": frozenset({"target_verified", "blocked"}),
    "blocked": frozenset(),
    "dispatched": frozenset(
        {"verified", "verification_failed", "unknown", "blocked"}
    ),
    "pending_approval": frozenset({"approved"}),
    "target_verified": frozenset({"dispatched", "blocked"}),
    "unknown": frozenset(
        {"verified", "verification_failed", "unknown", "blocked"}
    ),
    "verification_failed": frozenset(
        {"verified", "unknown", "verification_failed"}
    ),
    "verified": frozenset(),
}

REPLY_DRAFT_TRANSITIONS: Mapping[str, Set[str]] = {
    "approved": frozenset({"superseded"}),
    "generated": frozenset({"needs_review", "superseded"}),
    "needs_review": frozenset({"approved", "rejected", "superseded"}),
    "rejected": frozenset({"superseded"}),
    "superseded": frozenset(),
}


class InvalidStateTransition(RuntimeError):
    code = "INVALID_STATE_TRANSITION"

    def __init__(self, entity: str, current: str, target: str) -> None:
        super().__init__(f"Cannot transition {entity} from {current!r} to {target!r}")
        self.entity = entity
        self.current = current
        self.target = target


def require_collection_job_transition(current: str, target: str) -> None:
    if target not in COLLECTION_JOB_TRANSITIONS.get(current, frozenset()):
        raise InvalidStateTransition("collection job", current, target)


def require_reply_action_transition(current: str, target: str) -> None:
    if target not in REPLY_ACTION_TRANSITIONS.get(current, frozenset()):
        raise InvalidStateTransition("reply action", current, target)


def require_direct_message_action_transition(current: str, target: str) -> None:
    if target not in DIRECT_MESSAGE_ACTION_TRANSITIONS.get(current, frozenset()):
        raise InvalidStateTransition("direct message action", current, target)


def require_reply_draft_transition(current: str, target: str) -> None:
    if target not in REPLY_DRAFT_TRANSITIONS.get(current, frozenset()):
        raise InvalidStateTransition("reply draft", current, target)
