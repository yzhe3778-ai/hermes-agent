"""Safe protocol helpers for driving the visible Desktop browser webview.

The model keeps using Hermes' existing ``browser_*`` tool schemas.  When a
Desktop bridge callback is configured, these helpers translate the renderer's
same-webview snapshot into opaque refs and bind every action to a page URL and
an element fingerprint.  Raw DOM indexes are never exposed as an execution
contract.
"""

from __future__ import annotations

import json
import hashlib
import mimetypes
import re
import unicodedata
import urllib.parse
from pathlib import Path
from typing import Any, Callable


DESKTOP_BROWSER_TOOL_NAMES = frozenset(
    {
        "browser_back",
        "browser_click",
        "browser_navigate",
        "browser_press",
        "browser_scroll",
        "browser_snapshot",
        "browser_type",
    }
)

_FINGERPRINT_KEYS = (
    "ariaLabel",
    "hermesRef",
    "href",
    "id",
    "name",
    "placeholder",
    "role",
    "tag",
    "text",
    "type",
)
_RISKY_ACTION_WORDS = (
    "发送",
    "发布",
    "评论",
    "私信",
    "回复",
    "点赞",
    "关注",
    "提交",
    "删除",
    "确认",
    "支付",
    "下单",
    "send",
    "publish",
    "comment",
    "reply",
    "like",
    "follow",
    "submit",
    "delete",
    "confirm",
    "pay",
)



class DesktopBrowserProtocolError(ValueError):
    """The Desktop browser request cannot be executed safely."""


def validate_desktop_browser_live_request(
    live: object,
    max_events: object = None,
) -> tuple[str, int]:
    """Validate and normalize a Desktop ``browser_snapshot`` live request."""
    if live not in {"start", "poll", "stop"}:
        raise DesktopBrowserProtocolError(
            "Desktop browser live mode must be one of: start, poll, stop"
        )

    if max_events is None:
        normalized_max_events = 50
    elif isinstance(max_events, bool) or not isinstance(max_events, int):
        raise DesktopBrowserProtocolError(
            "Desktop browser max_events must be an integer from 1 to 100"
        )
    else:
        normalized_max_events = max_events

    if not 1 <= normalized_max_events <= 100:
        raise DesktopBrowserProtocolError(
            "Desktop browser max_events must be an integer from 1 to 100"
        )

    return str(live), normalized_max_events


def _clean(value: Any, limit: int = 2_000) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _nonnegative_int(value: object) -> int:
    if isinstance(value, bool):
        return 0
    try:
        return max(0, int(value))
    except (TypeError, ValueError, OverflowError):
        return 0


def normalize_desktop_browser_live_result(
    raw: object,
    *,
    max_events: int = 50,
) -> dict[str, Any]:
    """Bound, sanitize, and redact a renderer live-watch result."""
    _, event_limit = validate_desktop_browser_live_request("poll", max_events)
    if not isinstance(raw, dict):
        raise DesktopBrowserProtocolError("Desktop browser live watch returned no data")

    adapter_version = _clean(raw.get("adapterVersion"), 100)
    watch_ok = raw.get("ok") is True
    live_watch = {
        "ok": watch_ok,
        "status": _clean(raw.get("status"), 100) or ("unknown" if watch_ok else "error"),
        "url": _clean(raw.get("url"), 8_000),
        "roomId": _clean(raw.get("roomId"), 500),
        "dropped": _nonnegative_int(raw.get("dropped")),
        **({"adapterVersion": adapter_version} if adapter_version else {}),
    }

    from tools.browser_tool import _redact_browser_output

    if not watch_ok:
        live_watch["error"] = (
            _clean(raw.get("error"), 500) or "Desktop browser live watch failed"
        )
        return _redact_browser_output(
            {
                "live_watch": live_watch,
                "live_events": [],
            }
        )

    allowed_kinds = {"comment", "gift", "follow", "enter", "system", "unknown"}
    live_events: list[dict[str, Any]] = []
    source_events = raw.get("events") if isinstance(raw.get("events"), list) else []
    for event in source_events[:event_limit]:
        if not isinstance(event, dict):
            continue
        kind = _clean(event.get("kind"), 100).lower()
        if kind not in allowed_kinds:
            kind = "unknown"
        author_id = _clean(event.get("authorId"), 500)
        source_id = _clean(event.get("sourceId"), 500)
        live_events.append(
            {
                "eventId": _clean(event.get("eventId"), 500),
                "kind": kind,
                "userName": _clean(event.get("userName"), 200),
                "text": _clean(event.get("text"), 2_000),
                "observedAt": _nonnegative_int(event.get("observedAt")),
                "replyable": (
                    event.get("replyable")
                    if isinstance(event.get("replyable"), bool)
                    else kind == "comment"
                ),
                "sequence": _nonnegative_int(event.get("sequence")),
                **({"authorId": author_id} if author_id else {}),
                **({"sourceId": source_id} if source_id else {}),
            }
        )

    result = {
        "live_watch": live_watch,
        "live_events": live_events,
    }

    return _redact_browser_output(result)


def _multiline(value: Any, limit: int = 200_000) -> str:
    text = str(value or "").replace("\x00", "").replace("\r\n", "\n")
    return "\n".join(_clean(line, 20_000) for line in text.splitlines()).strip()[:limit]


def _fingerprint(element: object) -> dict[str, str]:
    if not isinstance(element, dict):
        return {}
    return {
        key: cleaned
        for key in _FINGERPRINT_KEYS
        if (cleaned := _clean(element.get(key)))
    }


def _element_line(ref: str, fingerprint: dict[str, str]) -> str:
    tag = fingerprint.get("tag", "element")
    text = fingerprint.get("text", "")
    attributes = []
    for key, label in (
        ("role", "role"),
        ("ariaLabel", "aria-label"),
        ("placeholder", "placeholder"),
        ("type", "type"),
        ("href", "href"),
    ):
        if value := fingerprint.get(key):
            attributes.append(f'{label}={json.dumps(value, ensure_ascii=False)}')
    suffix = f" {json.dumps(text, ensure_ascii=False)}" if text else ""
    attrs = f" {' '.join(attributes)}" if attributes else ""
    return f"{ref} {tag}{attrs}{suffix}"


def normalize_desktop_browser_snapshot(
    raw: object,
    *,
    max_chars: int = 8_000,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build model-facing snapshot text and a private ref/fingerprint map."""
    if not isinstance(raw, dict):
        raise DesktopBrowserProtocolError("Desktop browser snapshot returned no data")
    if raw.get("ok") is not True:
        raise DesktopBrowserProtocolError(
            _clean(raw.get("error")) or "Desktop browser snapshot failed"
        )

    url = _clean(raw.get("url"), 8_000)
    if not url:
        raise DesktopBrowserProtocolError("Desktop browser snapshot is missing its page URL")

    refs: dict[str, dict[str, str]] = {}
    element_lines: list[str] = []
    elements = raw.get("elements") if isinstance(raw.get("elements"), list) else []
    for element in elements:
        if isinstance(element, dict) and element.get("visible") is False:
            continue
        fingerprint = _fingerprint(element)
        if not fingerprint:
            continue
        ref = f"@e{len(refs)}"
        refs[ref] = fingerprint
        element_lines.append(_element_line(ref, fingerprint))

    title = _clean(raw.get("title"), 4_000)
    body = _multiline(raw.get("text"), 200_000)
    headings = []
    for heading in raw.get("headings") if isinstance(raw.get("headings"), list) else []:
        if not isinstance(heading, dict):
            continue
        text = _clean(heading.get("text"), 2_000)
        if text:
            try:
                level = max(1, min(6, int(heading.get("level") or 1)))
            except (TypeError, ValueError):
                level = 1
            headings.append(f"H{level}: {text}")

    table_blocks = []
    tables = raw.get("tables") if isinstance(raw.get("tables"), list) else []
    for table in tables:
        if not isinstance(table, dict):
            continue
        lines = []
        caption = _clean(table.get("caption"), 1_000)
        lines.append(f"Table: {caption}" if caption else "Table")
        headers = table.get("headers") if isinstance(table.get("headers"), list) else []
        if headers:
            lines.append(" | ".join(_clean(cell, 500) for cell in headers))
        for row in table.get("rows") if isinstance(table.get("rows"), list) else []:
            if isinstance(row, list):
                lines.append(" | ".join(_clean(cell, 500) for cell in row))
        table_blocks.append("\n".join(lines))

    sections = [f"Title: {title}" if title else "", f"URL: {url}"]
    if headings:
        sections.append("Headings:\n" + "\n".join(headings))
    if element_lines:
        sections.append("Interactive elements:\n" + "\n".join(element_lines))
    if table_blocks:
        sections.append("Tables:\n" + "\n\n".join(table_blocks))
    if body:
        sections.append("Page text:\n" + body)
    snapshot_text = "\n\n".join(section for section in sections if section)

    from tools.browser_tool import _redact_browser_output, _truncate_snapshot

    snapshot_version = _clean(raw.get("snapshotVersion"), 500)
    if not snapshot_version:
        versions = {
            hermes_ref.rsplit(":", 1)[0]
            for fingerprint in refs.values()
            if (hermes_ref := fingerprint.get("hermesRef")) and ":" in hermes_ref
        }
        if len(versions) == 1:
            snapshot_version = versions.pop()

    result = _redact_browser_output(
        {
            "success": True,
            "url": url,
            "title": title,
            "snapshot": _truncate_snapshot(snapshot_text, max_chars=max_chars),
            "element_count": len(refs),
        }
    )
    state = {
        "url": url,
        "title": title,
        "refs": refs,
        "snapshotVersion": snapshot_version,
        "capturedAt": _nonnegative_int(raw.get("capturedAt")),
    }
    return result, state


def _resolve_snapshot_ref(
    tool_args: dict[str, Any],
    snapshot_state: dict[str, Any],
) -> dict[str, str]:
    ref = _clean(tool_args.get("ref"), 100)
    if ref and not ref.startswith("@"):
        ref = f"@{ref}"
    target = (snapshot_state.get("refs") or {}).get(ref)
    if not target:
        raise DesktopBrowserProtocolError(
            f"Element reference {ref or '(missing)'} is not present in the latest Desktop snapshot. "
            "Take a new browser_snapshot and retry with a current ref."
        )
    return target


def _desktop_action_id(action: dict[str, Any]) -> str:
    canonical = json.dumps(
        action,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return f"browser-action-{hashlib.sha256(canonical).hexdigest()[:24]}"


def _is_upload_target(target: dict[str, str]) -> bool:
    if target.get("type", "").lower() == "file":
        return True
    searchable = " ".join(
        str(target.get(key) or "") for key in ("ariaLabel", "text")
    ).lower()
    button_like = target.get("tag", "").lower() in {"button", "svg"} or target.get(
        "role", ""
    ).lower() == "button"
    return button_like and ("上传" in searchable or "upload" in searchable)


def _upload_metadata(path_value: object) -> tuple[str, dict[str, Any]]:
    raw_path = str(path_value or "")
    path = Path(raw_path)
    if not path.is_absolute():
        raise DesktopBrowserProtocolError(
            "Desktop browser file upload requires an absolute local file path."
        )
    try:
        if not path.is_file():
            raise DesktopBrowserProtocolError(
                "Desktop browser upload target is not a readable regular file."
            )
        size = path.stat().st_size
    except OSError as exc:
        raise DesktopBrowserProtocolError(
            "Desktop browser upload target could not be inspected."
        ) from exc
    if size > 16 * 1024 * 1024:
        raise DesktopBrowserProtocolError(
            "Desktop browser uploads are limited to 16 MB."
        )
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return raw_path, {"name": path.name, "size": size, "mime": mime}


def build_desktop_browser_action(
    function_name: str,
    args: dict[str, Any] | None,
    snapshot_state: dict[str, Any] | None,
) -> dict[str, Any]:
    """Translate a browser tool call into a URL-bound same-webview action."""
    if not snapshot_state or not snapshot_state.get("url"):
        raise DesktopBrowserProtocolError(
            "Take a new browser_snapshot before acting in the Desktop browser."
        )

    snapshot_version = _clean(snapshot_state.get("snapshotVersion"), 500)
    if not snapshot_version:
        raise DesktopBrowserProtocolError(
            "The latest Desktop browser snapshot has no identity. Take a new browser_snapshot before acting."
        )

    tool_args = args or {}
    action: dict[str, Any] = {
        "expectedUrl": snapshot_state["url"],
        "snapshotVersion": snapshot_version,
    }

    if function_name in {"browser_click", "browser_type"}:
        target = _resolve_snapshot_ref(tool_args, snapshot_state)
        action.update({"kind": "click" if function_name == "browser_click" else "type", "target": target})
        if function_name == "browser_type":
            if _is_upload_target(target):
                local_path, metadata = _upload_metadata(tool_args.get("text"))
                action.update({"kind": "upload", "text": local_path, "upload": metadata})
            else:
                action["text"] = str(tool_args.get("text") or "")
        action["actionId"] = _desktop_action_id(action)
        return action

    if function_name == "browser_scroll":
        direction = str(tool_args.get("direction") or "")
        if direction not in {"up", "down"}:
            raise DesktopBrowserProtocolError(
                f"Invalid direction {direction!r}. Use 'up' or 'down'."
            )
        action.update({"amount": 500, "direction": direction, "kind": "scroll"})
        action["actionId"] = _desktop_action_id(action)
        return action

    if function_name == "browser_press":
        key = _clean(tool_args.get("key"), 100) or "Enter"
        action.update({"key": key, "kind": "press"})
        if key.lower() in {"enter", "return"}:
            if not _clean(tool_args.get("ref"), 100):
                raise DesktopBrowserProtocolError(
                    "Enter/Return must be bound to an element from the current snapshot. "
                    "Call browser_press with the current target ref."
                )
            action["target"] = _resolve_snapshot_ref(tool_args, snapshot_state)
        elif _clean(tool_args.get("ref"), 100):
            action["target"] = _resolve_snapshot_ref(tool_args, snapshot_state)
        action["actionId"] = _desktop_action_id(action)
        return action

    raise DesktopBrowserProtocolError(
        f"Unsupported Desktop browser action tool: {function_name}"
    )


def desktop_browser_approval_reason(action: dict[str, Any]) -> str | None:
    """Return a user-facing reason when an action may mutate external state."""
    kind = str(action.get("kind") or "")
    if kind == "upload":
        upload = action.get("upload") if isinstance(action.get("upload"), dict) else {}
        try:
            host = urllib.parse.urlsplit(str(action.get("expectedUrl") or "")).hostname or "当前网站"
        except ValueError:
            host = "当前网站"
        name = _clean(upload.get("name"), 255) or "未命名文件"
        mime = _clean(upload.get("mime"), 255) or "application/octet-stream"
        size = _nonnegative_int(upload.get("size"))
        return f"将文件 {name}（{size} 字节，{mime}）上传到 {host}"
    if kind == "press" and str(action.get("key") or "").lower() in {"enter", "return"}:
        return "按下 Enter 可能提交评论、私信、表单或发布操作"
    if kind != "click":
        return None

    target = action.get("target") if isinstance(action.get("target"), dict) else {}
    searchable = " ".join(str(target.get(key) or "") for key in _FINGERPRINT_KEYS).lower()
    matched_word = next((word for word in _RISKY_ACTION_WORDS if word in searchable), None)
    if matched_word:
        return f"点击“{target.get('text') or target.get('ariaLabel') or matched_word}”可能触发外部写操作"

    return None


def desktop_browser_approval_keys(action: dict[str, Any]) -> tuple[str, str]:
    """Return exact and legacy-broad approval keys for one browser action.

    The exact key includes the semantic target label so approving ``发送`` does
    not silently approve unrelated writes such as ``关注`` on the same host.
    The broad key is returned only for backwards-compatible config matching.
    """
    try:
        host = urllib.parse.urlsplit(str(action.get("expectedUrl") or "")).hostname or "page"
    except ValueError:
        host = "page"

    kind = _clean(action.get("kind"), 100).lower() or "action"
    target = action.get("target") if isinstance(action.get("target"), dict) else {}
    upload = action.get("upload") if isinstance(action.get("upload"), dict) else {}
    upload_label = (
        f"{_clean(upload.get('name'), 80)}-{_nonnegative_int(upload.get('size'))}"
        if kind == "upload"
        else ""
    )
    label = _clean(
        upload_label
        or target.get("ariaLabel")
        or target.get("text")
        or action.get("key")
        or kind,
        100,
    )
    normalized_label = unicodedata.normalize("NFKC", label).lower()
    normalized_label = re.sub(r"\s+", "-", normalized_label)
    normalized_label = re.sub(r"[:/\\]+", "-", normalized_label).strip("-") or kind
    broad_key = f"desktop-browser:{host}:{kind}"
    return f"{broad_key}:{normalized_label}", broad_key


def validate_desktop_browser_navigation(url: object) -> tuple[str, str | None]:
    """Apply the local-browser navigation safety floor without opening a second browser."""
    raw = str(url or "").strip()
    if not raw:
        return "", "Navigation URL is empty"
    if raw == "about:blank":
        return raw, None
    if not re.match(r"^[a-zA-Z][a-zA-Z\d+.-]*:", raw):
        raw = f"https://{raw}"

    from agent.redact import _PREFIX_RE
    from tools.url_safety import is_always_blocked_url, normalize_url_for_request
    from tools.website_policy import check_website_access

    decoded = urllib.parse.unquote(raw)
    if _PREFIX_RE.search(raw) or _PREFIX_RE.search(decoded):
        return "", (
            "Blocked: URL contains what appears to be an API key or token. "
            "Secrets must not be sent in URLs."
        )

    normalized = normalize_url_for_request(raw)
    try:
        parsed = urllib.parse.urlsplit(normalized)
    except ValueError:
        return "", "Blocked: URL is invalid"
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return "", "Blocked: Desktop browser navigation only supports HTTP and HTTPS URLs"
    if not parsed.path:
        normalized = urllib.parse.urlunsplit(
            (parsed.scheme, parsed.netloc, "/", parsed.query, parsed.fragment)
        )
    if is_always_blocked_url(normalized):
        return "", "Blocked: URL targets a cloud metadata endpoint"

    blocked = check_website_access(normalized)
    if blocked:
        return "", str(blocked.get("message") or "Blocked by website policy")
    return normalized, None


def execute_desktop_browser_tool(
    function_name: str,
    function_args: dict[str, Any],
    callback: Callable[[str, dict[str, Any]], object],
) -> str:
    """Execute an existing browser tool through a configured Desktop bridge."""
    try:
        result = callback(function_name, function_args)
        from tools.browser_tool import _redact_browser_output

        if isinstance(result, str):
            return _redact_browser_output(result)

        return json.dumps(_redact_browser_output(result), ensure_ascii=False)
    except DesktopBrowserProtocolError as exc:
        return json.dumps({"success": False, "error": str(exc)}, ensure_ascii=False)
    except Exception as exc:
        return json.dumps(
            {"success": False, "error": f"Desktop browser bridge failed: {exc}"},
            ensure_ascii=False,
        )
