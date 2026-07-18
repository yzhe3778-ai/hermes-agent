from __future__ import annotations

from dataclasses import replace

import pytest

from plugins.douyin_lead.adapters.desktop_browser import (
    DesktopBrowserReadError,
    DesktopBrowserReplyAdapter,
)
from plugins.douyin_lead.domain.models import ReplyActionRecord


def _action() -> ReplyActionRecord:
    return ReplyActionRecord(
        id="reply-row-1",
        workspace_id="local-default",
        draft_id="draft-1",
        action_id="action-1",
        task_id="task-1",
        run_id="run-1",
        approval_id="approval-1",
        approval_expires_at="2026-07-18T08:05:00+00:00",
        idempotency_key="i" * 64,
        target_url="https://live.douyin.com/123456",
        target_comment_id="baseline-comment",
        target_author_id="user-baseline",
        target_text_sha256="a" * 64,
        reply_sha256="b" * 64,
        target_fingerprint="c" * 64,
        status="approved",
        dispatch_owner=None,
        snapshot_version=None,
        verification=None,
        created_at="2026-07-18T08:00:00+00:00",
        updated_at="2026-07-18T08:00:00+00:00",
    )


class RecordingActionCallback:
    def __init__(self) -> None:
        self.actions: list[dict] = []
        self.results: list[dict] = []

    def __call__(self, action: dict):
        self.actions.append(action)
        if self.results:
            return self.results.pop(0)
        reply = action["reply"]
        return {
            "ok": True,
            "action": {
                "action": "douyinReply",
                "actionId": action["actionId"],
                "dispatched": reply["mode"] == "dispatch",
                "errorCode": None,
                "finalUrl": reply["expectedUrl"],
                "inputVerified": reply["mode"] == "dispatch",
                "ok": True,
                "riskCode": None,
                "snapshotVersion": "snapshot-renderer-1",
                "targetFingerprint": reply["targetFingerprint"],
                "targetVerified": True,
                "verification": (
                    {
                        "outcome": "verified",
                        "targetFingerprint": reply["targetFingerprint"],
                    }
                    if reply["mode"] == "verify"
                    else None
                ),
            },
        }


def test_reply_adapter_uses_one_atomic_renderer_action_for_each_phase() -> None:
    action = _action()
    callback = RecordingActionCallback()
    adapter = DesktopBrowserReplyAdapter(callback)

    snapshot = adapter.inspect(action)
    dispatched = adapter.dispatch(
        action,
        reply_text="可以先说说您更关注材质还是预算。",
        snapshot_version=snapshot.snapshot_version,
    )
    verified = adapter.verify(
        replace(action, status="dispatched"),
        reply_text="可以先说说您更关注材质还是预算。",
    )

    assert [item["reply"]["mode"] for item in callback.actions] == [
        "inspect",
        "dispatch",
        "verify",
    ]
    assert all(item["kind"] == "douyinReply" for item in callback.actions)
    assert callback.actions[1]["reply"] == {
        "actionId": action.action_id,
        "expectedUrl": action.target_url,
        "mode": "dispatch",
        "replySha256": action.reply_sha256,
        "replyText": "可以先说说您更关注材质还是预算。",
        "snapshotVersion": snapshot.snapshot_version,
        "targetAuthorId": action.target_author_id,
        "targetCommentId": action.target_comment_id,
        "targetFingerprint": action.target_fingerprint,
        "targetTextSha256": action.target_text_sha256,
    }
    assert snapshot.risk_code is None
    assert snapshot.target_fingerprint == action.target_fingerprint
    assert dispatched.dispatched is True
    assert dispatched.input_verified is True
    assert verified.outcome == "verified"


def test_reply_adapter_preserves_pre_dispatch_risk_and_post_dispatch_unknown() -> None:
    action = _action()
    callback = RecordingActionCallback()
    callback.results.extend([
        {
            "ok": True,
            "action": {
                "action": "douyinReply",
                "actionId": action.action_id,
                "dispatched": False,
                "finalUrl": action.target_url,
                "inputVerified": False,
                "ok": True,
                "riskCode": "CAPTCHA_DETECTED",
                "snapshotVersion": "snapshot-risk",
                "targetFingerprint": "",
                "targetVerified": False,
                "verification": None,
            },
        },
        {
            "ok": True,
            "action": {
                "action": "douyinReply",
                "actionId": action.action_id,
                "dispatched": True,
                "errorCode": "POST_DISPATCH_UNKNOWN",
                "finalUrl": action.target_url,
                "inputVerified": True,
                "ok": True,
                "riskCode": None,
                "snapshotVersion": "snapshot-after-send",
                "targetFingerprint": action.target_fingerprint,
                "targetVerified": True,
                "verification": {
                    "outcome": "unknown",
                    "targetFingerprint": action.target_fingerprint,
                },
            },
        },
    ])
    adapter = DesktopBrowserReplyAdapter(callback)

    inspected = adapter.inspect(action)
    dispatched = adapter.dispatch(
        action,
        reply_text="已发送但结果未知",
        snapshot_version="snapshot-before-send",
    )

    assert inspected.risk_code == "CAPTCHA_DETECTED"
    assert inspected.target_fingerprint == ""
    assert dispatched.dispatched is True
    assert dispatched.verification is not None
    assert dispatched.verification.outcome == "unknown"


@pytest.mark.parametrize(
    "response",
    [None, {}, {"ok": False, "error": "renderer unavailable"}, {"ok": True}],
)
def test_reply_adapter_rejects_malformed_or_failed_bridge_results(response) -> None:
    adapter = DesktopBrowserReplyAdapter(lambda _action: response)

    with pytest.raises(DesktopBrowserReadError):
        adapter.inspect(_action())
