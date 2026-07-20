import json
import re

import pytest

import tools.desktop_browser_tool as desktop_browser_tool
from tools.browser_tool import BROWSER_TOOL_SCHEMAS, browser_snapshot
from tools.desktop_browser_tool import (
    DesktopBrowserProtocolError,
    build_desktop_browser_action,
    desktop_browser_approval_keys,
    desktop_browser_approval_reason,
    execute_desktop_browser_tool,
    normalize_desktop_browser_snapshot,
    validate_desktop_browser_navigation,
)


def _snapshot():
    return {
        "capturedAt": 123,
        "elements": [
            {
                "ariaLabel": "发布评论",
                "hermesRef": "snapshot-1:47",
                "index": 47,
                "role": "button",
                "tag": "button",
                "text": "发布",
                "value": "must-not-reach-the-model",
                "visible": True,
            },
            {
                "index": 48,
                "placeholder": "密码",
                "tag": "input",
                "type": "password",
                "value": "hunter2",
                "visible": True,
            },
        ],
        "headings": [{"level": 1, "text": "商家后台"}],
        "ok": True,
        "snapshotVersion": "snapshot-1",
        "tables": [{"caption": "线索", "headers": ["姓名", "状态"], "rows": [["张三", "待回复"]]}],
        "text": "订单\n客户消息",
        "title": "抖音商家后台",
        "url": "https://fxg.jinritemai.com/im",
    }


def test_browser_snapshot_schema_exposes_bounded_desktop_live_options():
    schema = next(item for item in BROWSER_TOOL_SCHEMAS if item["name"] == "browser_snapshot")
    properties = schema["parameters"]["properties"]

    assert properties["live"] == {
        "type": "string",
        "enum": ["start", "poll", "stop"],
        "description": "Control incremental live-page event watching in the Hermes Desktop browser only.",
    }
    assert properties["max_events"] == {
        "type": "integer",
        "minimum": 1,
        "maximum": 100,
        "default": 50,
        "description": "Maximum new live events to drain for this request (Desktop only).",
    }


def test_non_desktop_browser_snapshot_rejects_live_without_running_backend(monkeypatch):
    monkeypatch.setattr(
        "tools.browser_tool._run_browser_command",
        lambda *_args, **_kwargs: pytest.fail("live must not fall through to a non-Desktop backend"),
    )

    result = json.loads(browser_snapshot(live="poll", max_events=7))

    assert result["success"] is False
    assert "only supported in the Hermes Desktop browser" in result["error"]


def test_desktop_live_request_validation_applies_defaults_and_bounds():
    validate = desktop_browser_tool.validate_desktop_browser_live_request

    assert validate("start", None) == ("start", 50)
    assert validate("poll", 1) == ("poll", 1)
    assert validate("stop", 100) == ("stop", 100)

    for live, max_events in (("stream", 50), ("poll", 0), ("poll", 101), ("poll", True)):
        with pytest.raises(DesktopBrowserProtocolError):
            validate(live, max_events)


def test_desktop_live_result_is_redacted_truncated_and_event_bounded(monkeypatch):
    secret = "live-event-secret"
    redaction_inputs = []

    def fake_redact(value):
        redaction_inputs.append(value)
        return json.loads(json.dumps(value, ensure_ascii=False).replace(secret, "[redacted]"))

    monkeypatch.setattr("tools.browser_tool._redact_browser_output", fake_redact)
    raw = {
        "adapterVersion": "douyin-live-v1",
        "ok": True,
        "status": "watching",
        "url": f"https://live.douyin.com/123?token={secret}",
        "roomId": "123",
        "dropped": 4,
        "events": [
            {
                "eventId": f"event-{index}",
                "kind": "comment",
                "authorId": f"author-{index}",
                "sourceId": f"source-{index}",
                "replyable": True,
                "userName": "用" * 250,
                "text": secret + ("文" * 2_100),
                "observedAt": 123 + index,
                "sequence": index + 1,
                "cookie": "must-not-reach-the-model",
            }
            for index in range(3)
        ],
    }

    result = desktop_browser_tool.normalize_desktop_browser_live_result(raw, max_events=2)

    assert result["live_watch"] == {
        "ok": True,
        "status": "watching",
        "url": result["live_watch"]["url"],
        "roomId": "123",
        "dropped": 4,
        "adapterVersion": "douyin-live-v1",
    }
    assert len(result["live_events"]) == 2
    assert len(result["live_events"][0]["userName"]) == 200
    assert len(result["live_events"][0]["text"]) <= 2_000
    assert set(result["live_events"][0]) == {
        "eventId",
        "kind",
        "userName",
        "text",
        "observedAt",
        "replyable",
        "sequence",
        "authorId",
        "sourceId",
    }
    assert secret not in str(result)
    assert redaction_inputs
    assert "must-not-reach-the-model" not in str(result)


def test_desktop_live_result_preserves_well_formed_watcher_failure(monkeypatch):
    secret = "watcher-failure-secret"

    def fake_redact(value):
        return json.loads(json.dumps(value, ensure_ascii=False).replace(secret, "[redacted]"))

    monkeypatch.setattr("tools.browser_tool._redact_browser_output", fake_redact)

    result = desktop_browser_tool.normalize_desktop_browser_live_result(
        {
            "adapterVersion": "douyin-live-v1",
            "ok": False,
            "status": "no-container",
            "url": f"https://live.douyin.com/123?token={secret}",
            "roomId": "123",
            "dropped": 2,
            "error": f"Douyin live event container was not found: {secret}",
            "events": [{"text": "must-not-be-returned"}],
            "cookie": "must-not-reach-the-model",
        },
        max_events=2,
    )

    assert result == {
        "live_watch": {
            "ok": False,
            "status": "no-container",
            "url": "https://live.douyin.com/123?token=[redacted]",
            "roomId": "123",
            "dropped": 2,
            "error": "Douyin live event container was not found: [redacted]",
            "adapterVersion": "douyin-live-v1",
        },
        "live_events": [],
    }
    assert "must-not-be-returned" not in str(result)
    assert "must-not-reach-the-model" not in str(result)


def test_snapshot_uses_stable_refs_and_drops_form_values():
    result, state = normalize_desktop_browser_snapshot(_snapshot())

    assert result["success"] is True
    assert result["url"] == "https://fxg.jinritemai.com/im"
    assert "@e0 button" in result["snapshot"]
    assert "@e1 input" in result["snapshot"]
    assert "H1: 商家后台" in result["snapshot"]
    assert "Table: 线索" in result["snapshot"]
    assert "姓名 | 状态" in result["snapshot"]
    assert "订单\n客户消息" in result["snapshot"]
    assert "hunter2" not in str(result)
    assert "must-not-reach-the-model" not in str(result)
    assert state["refs"]["@e0"] == {
        "ariaLabel": "发布评论",
        "hermesRef": "snapshot-1:47",
        "role": "button",
        "tag": "button",
        "text": "发布",
    }
    assert state["snapshotVersion"] == "snapshot-1"


def test_action_resolves_ref_to_fingerprint_and_snapshot_url():
    _, state = normalize_desktop_browser_snapshot(_snapshot())

    action = build_desktop_browser_action("browser_click", {"ref": "@e0"}, state)

    assert action["expectedUrl"] == "https://fxg.jinritemai.com/im"
    assert action["kind"] == "click"
    assert action["snapshotVersion"] == "snapshot-1"
    assert re.fullmatch(r"browser-action-[0-9a-f]{24}", action["actionId"])
    assert action["target"] == {
            "ariaLabel": "发布评论",
            "hermesRef": "snapshot-1:47",
            "role": "button",
            "tag": "button",
            "text": "发布",
    }

    assert build_desktop_browser_action("browser_click", {"ref": "@e0"}, state)["actionId"] == action["actionId"]


def test_action_rejects_unknown_or_missing_snapshot_ref():
    _, state = normalize_desktop_browser_snapshot(_snapshot())

    with pytest.raises(DesktopBrowserProtocolError, match="not present in the latest Desktop snapshot"):
        build_desktop_browser_action("browser_click", {"ref": "@e99"}, state)

    with pytest.raises(DesktopBrowserProtocolError, match="Take a new browser_snapshot"):
        build_desktop_browser_action("browser_click", {"ref": "@e0"}, None)


def test_douyin_mutations_and_enter_require_approval_but_navigation_links_do_not():
    _, state = normalize_desktop_browser_snapshot(_snapshot())
    publish = build_desktop_browser_action("browser_click", {"ref": "@e0"}, state)

    assert "发布" in desktop_browser_approval_reason(publish)
    assert "Enter" in desktop_browser_approval_reason(
        build_desktop_browser_action("browser_press", {"key": "Enter", "ref": "@e0"}, state)
    )
    assert (
        desktop_browser_approval_reason(
            {
                "expectedUrl": "https://www.douyin.com/user/example",
                "kind": "click",
                "target": {"href": "https://www.douyin.com/video/1", "tag": "a", "text": "查看视频"},
            }
        )
        is None
    )
    assert (
        desktop_browser_approval_reason(
            {
                "expectedUrl": "https://www.douyin.com/jingxuan",
                "kind": "click",
                "target": {"tag": "div", "text": "印度第一大城市孟买"},
            }
        )
        is None
    )


def test_enter_requires_a_current_target_ref_but_escape_does_not():
    _, state = normalize_desktop_browser_snapshot(_snapshot())

    with pytest.raises(DesktopBrowserProtocolError, match="current snapshot"):
        build_desktop_browser_action("browser_press", {"key": "Enter"}, state)

    enter = build_desktop_browser_action(
        "browser_press", {"key": "Enter", "ref": "@e0"}, state
    )
    assert enter["target"]["hermesRef"] == "snapshot-1:47"
    assert enter["snapshotVersion"] == "snapshot-1"

    escape = build_desktop_browser_action("browser_press", {"key": "Escape"}, state)
    assert escape["key"] == "Escape"
    assert "target" not in escape


def test_browser_press_schema_exposes_optional_target_ref():
    schema = next(item for item in BROWSER_TOOL_SCHEMAS if item["name"] == "browser_press")

    assert schema["parameters"]["properties"]["ref"] == {
        "type": "string",
        "description": "Element reference from the latest snapshot. Required for Enter/Return in the Desktop browser.",
    }
    assert schema["parameters"]["required"] == ["key"]


def test_upload_is_a_separate_approved_action_with_path_free_reason(tmp_path):
    raw = _snapshot()
    raw["elements"].append(
        {
            "ariaLabel": "上传文件",
            "hermesRef": "snapshot-1:49",
            "index": 49,
            "role": "button",
            "tag": "button",
            "text": "上传",
            "visible": True,
        }
    )
    upload_path = tmp_path / "customer-list.csv"
    upload_path.write_text("name\n张三\n", encoding="utf-8")
    _, state = normalize_desktop_browser_snapshot(raw)

    action = build_desktop_browser_action(
        "browser_type", {"ref": "@e2", "text": str(upload_path)}, state
    )
    reason = desktop_browser_approval_reason(action)

    assert action["kind"] == "upload"
    assert action["text"] == str(upload_path)
    assert action["upload"] == {
        "mime": "text/csv",
        "name": "customer-list.csv",
        "size": upload_path.stat().st_size,
    }
    assert "fxg.jinritemai.com" in reason
    assert "customer-list.csv" in reason
    assert "text/csv" in reason
    assert str(upload_path) not in reason


def test_desktop_browser_approval_key_is_scoped_to_semantic_target():
    send = {
        "expectedUrl": "https://live.douyin.com/123",
        "kind": "click",
        "target": {"ariaLabel": "发送", "role": "button", "tag": "svg"},
    }
    follow = {
        "expectedUrl": "https://live.douyin.com/123",
        "kind": "click",
        "target": {"text": "关注", "role": "button", "tag": "button"},
    }

    assert desktop_browser_approval_keys(send) == (
        "desktop-browser:live.douyin.com:click:发送",
        "desktop-browser:live.douyin.com:click",
    )
    assert desktop_browser_approval_keys(follow)[0] == "desktop-browser:live.douyin.com:click:关注"


def test_navigation_preflight_normalizes_public_urls_and_blocks_secret_or_metadata_urls():
    assert validate_desktop_browser_navigation("example.com") == ("https://example.com/", None)

    _, secret_error = validate_desktop_browser_navigation("https://example.com/?token=sk-ant-api03-secret")
    assert "API key or token" in secret_error

    _, metadata_error = validate_desktop_browser_navigation("http://169.254.169.254/latest/meta-data/")
    assert "cloud metadata" in metadata_error


def test_string_callback_results_still_cross_the_browser_redaction_boundary():
    secret = "sk-proj-ABCD1234567890EFGH"

    result = execute_desktop_browser_tool(
        "browser_snapshot",
        {},
        lambda _name, _args: json.dumps({"success": True, "snapshot": secret}),
    )

    assert secret not in result
    assert "sk-pro" in result
