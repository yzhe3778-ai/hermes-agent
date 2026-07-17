#!/usr/bin/env python3
"""Sync Codex CLI/App ChatGPT credentials into Hermes.

This intentionally mirrors the lightweight Windows helper referenced by
``switch-to-codex-gpt-5.5.cmd``: read the current Codex auth store and make
Hermes use the same OpenAI Codex OAuth material.

No secrets are printed. The script updates both Hermes' provider state and the
credential pool, clearing any stale exhaustion markers from earlier 401s.

The Codex CLI/App auth file is authoritative.  A sync must leave Hermes with
exactly one ``openai-codex`` device-code credential, and that pool entry must
carry the same token pair as ``providers.openai-codex``.  Do not append fresh
tokens beside old ones: ``fill_first`` can otherwise keep selecting a stale
token and produce ``token_invalidated`` even after the user has re-authenticated.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _ensure_import_path() -> None:
    root = str(_repo_root())
    if root not in sys.path:
        sys.path.insert(0, root)


def _codex_auth_path() -> Path:
    codex_home = os.environ.get("CODEX_HOME")
    if codex_home:
        return Path(codex_home).expanduser() / "auth.json"
    return Path.home() / ".codex" / "auth.json"


def _load_codex_tokens(path: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    if not path.is_file():
        raise SystemExit(f"Codex auth file not found: {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    tokens = payload.get("tokens")
    if not isinstance(tokens, dict):
        raise SystemExit(f"Codex auth file has no tokens object: {path}")
    access = str(tokens.get("access_token") or "").strip()
    refresh = str(tokens.get("refresh_token") or "").strip()
    if not access or not refresh:
        raise SystemExit("Codex auth tokens are missing access_token or refresh_token")
    return payload, dict(tokens)


def _assert_openai_codex_synced(store: dict[str, Any], tokens: dict[str, Any]) -> None:
    """Fail closed if Hermes still has mixed or stale Codex credentials."""

    providers = store.get("providers")
    if not isinstance(providers, dict):
        raise SystemExit("Hermes auth store has no providers object after sync")
    state = providers.get("openai-codex")
    if not isinstance(state, dict):
        raise SystemExit("Hermes auth store has no providers.openai-codex after sync")
    state_tokens = state.get("tokens")
    if not isinstance(state_tokens, dict):
        raise SystemExit("providers.openai-codex has no tokens object after sync")

    pool = store.get("credential_pool")
    if not isinstance(pool, dict):
        raise SystemExit("Hermes auth store has no credential_pool after sync")
    entries = pool.get("openai-codex")
    if not isinstance(entries, list) or len(entries) != 1:
        raise SystemExit(
            "credential_pool.openai-codex must contain exactly one current device_code credential"
        )
    entry = entries[0]
    if not isinstance(entry, dict):
        raise SystemExit("credential_pool.openai-codex[0] is not an object")

    expected_access = tokens["access_token"]
    expected_refresh = tokens["refresh_token"]
    if state_tokens.get("access_token") != expected_access:
        raise SystemExit("providers.openai-codex access_token does not match current Codex auth")
    if state_tokens.get("refresh_token") != expected_refresh:
        raise SystemExit("providers.openai-codex refresh_token does not match current Codex auth")
    if entry.get("access_token") != expected_access:
        raise SystemExit("credential_pool.openai-codex[0] access_token does not match current Codex auth")
    if entry.get("refresh_token") != expected_refresh:
        raise SystemExit("credential_pool.openai-codex[0] refresh_token does not match current Codex auth")
    if entry.get("source") != "device_code":
        raise SystemExit("credential_pool.openai-codex[0] must use source=device_code")

    stale_status_fields = (
        "last_status",
        "last_status_at",
        "last_error_code",
        "last_error_reason",
        "last_error_message",
        "last_error_reset_at",
    )
    stale = [field for field in stale_status_fields if entry.get(field) is not None]
    if stale:
        raise SystemExit(
            "credential_pool.openai-codex[0] still has stale failure state: "
            + ", ".join(stale)
        )


def main() -> int:
    _ensure_import_path()

    from hermes_cli.auth import (  # pylint: disable=import-error
        DEFAULT_CODEX_BASE_URL,
        _auth_store_lock,
        _load_auth_store,
        _save_auth_store,
        _save_provider_state,
        _auth_file_path,
    )

    source_path = _codex_auth_path()
    source_payload, tokens = _load_codex_tokens(source_path)
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    last_refresh = str(source_payload.get("last_refresh") or now)
    base_url = os.environ.get("HERMES_CODEX_BASE_URL", "").strip().rstrip("/") or DEFAULT_CODEX_BASE_URL

    with _auth_store_lock():
        target_path = _auth_file_path()
        if target_path.exists():
            backup = target_path.with_name(
                f"{target_path.name}.bak.{datetime.now().strftime('%Y%m%d-%H%M%S')}"
            )
            shutil.copy2(target_path, backup)
        else:
            backup = None

        store = _load_auth_store()
        _save_provider_state(
            store,
            "openai-codex",
            {
                "tokens": tokens,
                "last_refresh": last_refresh,
                "auth_mode": source_payload.get("auth_mode") or "chatgpt",
                "source": f"codex-auth:{source_path}",
            },
        )

        pool = store.setdefault("credential_pool", {})
        if not isinstance(pool, dict):
            pool = {}
            store["credential_pool"] = pool
        old_entries = pool.get("openai-codex")
        old_entry_count = len(old_entries) if isinstance(old_entries, list) else 0
        pool["openai-codex"] = [
            {
                "id": "codex-" + uuid.uuid4().hex[:6],
                "label": "Codex current auth",
                "auth_type": "oauth",
                "priority": 0,
                "source": "device_code",
                "access_token": tokens["access_token"],
                "refresh_token": tokens["refresh_token"],
                "base_url": base_url,
                "last_refresh": last_refresh,
                "last_status": None,
                "last_status_at": None,
                "last_error_code": None,
                "last_error_reason": None,
                "last_error_message": None,
                "last_error_reset_at": None,
            }
        ]

        _assert_openai_codex_synced(store, tokens)
        _save_auth_store(store)

    print(f"Synced OpenAI Codex auth from {source_path}")
    print(f"Hermes auth store: {target_path}")
    if backup:
        print(f"Backup: {backup}")
    print(f"Removed old openai-codex pool entries: {old_entry_count}")
    print("Credential pool openai-codex now has exactly one current device_code credential.")
    print("Provider singleton and credential pool verified against current Codex auth.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
