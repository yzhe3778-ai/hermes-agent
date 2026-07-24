"""Small Feishu Bitable client with persisted record ids for idempotent sync."""

from __future__ import annotations

import json
from typing import Any
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen


OPEN_API = "https://open.feishu.cn/open-apis"


class FeishuError(RuntimeError):
    """Raised when Feishu returns a non-success response."""


def _json_request(url: str, *, method: str = "GET", token: str = "", body: dict[str, Any] | None = None) -> dict[str, Any]:
    headers = {"Content-Type": "application/json; charset=utf-8"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(
        url,
        method=method,
        headers=headers,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None,
    )
    try:
        with urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise FeishuError(f"Feishu HTTP {error.code}: {detail[:500]}") from error
    if payload.get("code", 0) != 0:
        raise FeishuError(f"Feishu API error {payload.get('code')}: {payload.get('msg')}")
    return payload


def tenant_access_token(app_id: str, app_secret: str) -> str:
    payload = _json_request(
        f"{OPEN_API}/auth/v3/tenant_access_token/internal",
        method="POST",
        body={"app_id": app_id, "app_secret": app_secret},
    )
    token = str(payload.get("tenant_access_token") or "")
    if not token:
        raise FeishuError("Feishu response did not include tenant_access_token")
    return token


def upsert_record(
    *,
    token: str,
    app_token: str,
    table_id: str,
    fields: dict[str, Any],
    record_id: str = "",
) -> str:
    root = f"{OPEN_API}/bitable/v1/apps/{quote(app_token)}/tables/{quote(table_id)}/records"
    if record_id:
        payload = _json_request(
            f"{root}/{quote(record_id)}",
            method="PUT",
            token=token,
            body={"fields": fields},
        )
    else:
        payload = _json_request(root, method="POST", token=token, body={"fields": fields})
    record = (payload.get("data") or {}).get("record") or {}
    result_id = str(record.get("record_id") or record_id)
    if not result_id:
        raise FeishuError("Feishu response did not include record_id")
    return result_id
