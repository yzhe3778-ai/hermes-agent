# ChatCut Capability for Hermes Editing Agent

## Goal

Give the isolated Hermes Dev `editing-agent` profile access to ChatCut's editable video workflow without modifying Hermes core or exposing the capability to other profiles.

Success means the agent can discover its ChatCut instructions and MCP tools, authenticate using the user's approved ChatCut account, create and read a project, import at least one local test asset, change a timeline, and return a working editor URL.

## Scope and isolation

- Target only `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent`.
- Do not modify production `~/.hermes`.
- Do not delete, move, or rewrite source media.
- Do not add ChatCut tools to Hermes core or other agent profiles.
- Treat the existing Codex ChatCut plugin as reference material; do not copy Codex-only browser or Node REPL assumptions unchanged.

## Architecture

The integration has four profile-local parts:

1. A 14-skill `chatcut-*` suite containing the editing workflows, supported operations, local import guidance, verification rules, and Hermes-specific editor handoff.
2. A profile-scoped remote MCP registration for `https://api.chatcut.io/api/external-mcp/mcp`, authenticated through Hermes' supported OAuth path.
3. A `chatcut-secure-import` plugin that consumes short-lived import credentials inside the host process and exposes only a secret-free local import tool.
4. A `chatcut-multicam-sync` plugin that wraps only ChatCut's upstream sync/read-back calls after the normal Hermes agent executor in an active Desktop gateway session has opened the editor through that session's browser webview.

The skill is the operating policy. The remote MCP provides structured project and timeline operations. Local media import uses the profile-local secure plugin described below. The editor opens through Hermes' browser surface or a clean external URL; Codex-only boot-token and in-app-browser conventions are excluded.

## Approved expansion: secure import and Codex-parity closure

Approved on 2026-07-12 after the first live Hermes smoke test proved MCP discovery and project creation but also proved that raw `import_media` results are persisted in conversation state. This section expands the approved implementation. Where it differs from the earlier minimal-import wording, this section controls.

The target is functional parity with the installed Codex ChatCut experience for `editing-agent`: the same editing outcome must be available through Hermes even when the host-specific implementation differs. Parity is not established by tool enumeration alone. Each capability must have either durable read-back evidence, a non-mutating schema/availability proof where execution would spend credits, or an explicitly tested Hermes adapter. Unsupported behavior remains a named gap; it must not be presented as complete. Verification keeps `secureImportSmokeVerdict` separate from `overallParityVerdict`: a safe import can pass while overall parity remains partial because of multicam or another capability.

### Profile-local secure-import plugin

Add a third profile-local component at `editing-agent/plugins/chatcut-secure-import/`. It registers a single model-facing `chatcut_secure_import` tool and a `pre_tool_call` policy hook. The tool accepts only non-secret inputs such as `projectId`, an absolute local `sourcePath`, and import options. It never accepts an OAuth token, import token, import endpoint, presigned URL, or arbitrary request headers.

The tool input is exactly this JSON Schema; the implementation registers this schema unchanged:

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "type": "object",
  "additionalProperties": false,
  "required": ["projectId", "sourcePath"],
  "properties": {
    "projectId": {
      "type": "string",
      "format": "uuid"
    },
    "sourcePath": {
      "type": "string",
      "minLength": 1,
      "pattern": "^/"
    },
    "transcribe": {
      "type": "boolean",
      "default": true
    },
    "normalization": {
      "type": "string",
      "enum": ["auto", "never"],
      "default": "auto"
    },
    "uploadMode": {
      "type": "string",
      "enum": ["auto", "single", "multipart"],
      "default": "auto"
    }
  }
}
```

`register(ctx)` retains the host-supplied `PluginContext` in the handler closure. The handler calls the already authenticated `mcp_chatcut_import_media` tool internally through `ctx.dispatch_tool()` to create an import session. The returned short-lived token and endpoint are parsed and consumed in process memory only. They must never be returned to the model, passed to a shell command, placed in argv or environment variables, written to a temp/status file, or included in logs or exceptions. Internal registry dispatch is required; re-entering the agent loop to ask the model to call raw `import_media` is forbidden.

The plugin performs registration and upload itself with `httpx`, which is already a pinned Hermes dependency. It posts the import protocol to the authenticated endpoint and streams file bytes directly from a read-only file handle. For multipart uploads it requests bounded batches of part URLs, streams each byte range, retains only the ETag and part number required for completion, and then completes the upload. It must not buffer the whole source in memory. Redirects are disabled. Import and signed-upload origins are exact allow-lists in profile plugin configuration; URLs must be HTTPS, must come from the current authenticated import response, and must reject user-controlled/private-network targets. Token, endpoint, query string, request headers, and signed URLs are redacted before any error crosses the handler boundary.

Signed-upload origins are discovered only by the non-model temporary-home script `plugins/chatcut-secure-import/scripts/discover_signed_origins.py`. After separate temporary OAuth, it boots the Hermes registry for that temporary profile, internally dispatches project creation plus `mcp_chatcut_import_media` session creation, asks the authenticated import endpoint for a signed slot without uploading bytes, normalizes only the URL origin, and validates public HTTPS scheme/host/DNS. It rejects userinfo, fragments, non-default ports unless explicitly permitted, redirects, IP literals, and private/loopback/link-local/reserved/multicast DNS answers. It writes only sorted normalized origins and a safe project ID to the temporary config/report, discards token/endpoint/full signed URL/raw response in memory, shuts down MCP, and exits. A new Hermes process then reloads the plugin/config before the first import. The script refuses every non-temporary `HERMES_HOME`.

The fake-transport regression uses token, signed-URL, and raw-response canaries, then scans its temporary database/WAL/SHM to prove zero persistence. No model conversation and no long-lived profile participates in origin discovery.

The model-facing success result is limited to this stable schema:

```json
{
  "ok": true,
  "projectId": "project UUID",
  "assetId": "asset UUID",
  "sourcePath": "/absolute/read-only/source/path",
  "sourceSha256": "hex digest",
  "bytesUploaded": 123,
  "uploadState": "complete",
  "remoteReady": true,
  "transcriptionState": "not_requested_or_pending",
  "warnings": []
}
```

Failure results contain only `ok`, `stage`, a stable `code`, a redacted human message, and `retryable`. They never echo a raw upstream response. A registered placeholder is not reported as a completed import; `uploadState: "complete"` and `remoteReady: true` require upload completion plus ChatCut read-back.

Before reading a source, the plugin resolves the real path, requires a regular non-symlink file under a configured source root, checks the allowed media type and size, opens it read-only, and hashes the exact bytes it uploads. Any compatible-media normalization is a clean-room implementation using the user's system `ffprobe`/`ffmpeg` into a plugin-owned temporary directory; secrets never enter those commands and the original remains untouched.

### Raw-tool and signed-URL guards

The `pre_tool_call` hook blocks every model-originated raw ChatCut import-session call, including the canonical `mcp_chatcut_import_media` name and sanitized aliases, and directs the agent to `chatcut_secure_import`. The internal `PluginContext.dispatch_tool()` path is not model-originated and therefore remains usable by the plugin.

The same hook rejects any model-originated tool arguments containing an import bearer token, an `Authorization: Bearer` header, or signed-upload markers such as `X-Amz-Signature`, `X-Amz-Credential`, or `X-Goog-Signature`. This guard applies before terminal, browser, HTTP, file-write, and other registered tools dispatch. It is defense in depth, not a replacement for keeping secrets out of the tool result.

The regression gate is a zero-secret persistence test. A synthetic unit test uses separate canaries for its token, signed URL, and raw response, completes through a fake HTTP transport, and scans only its temporary test database. The live test uses no synthetic markers and runs only inside `/tmp/hermes-chatcut-secure-e2e/hermes-home/profiles/editing-agent`. It performs a separate ChatCut OAuth flow and scans that temporary profile's `state.db`, `state.db-wal`, and `state.db-shm` after the real import. The scanner is fixed at `editing-agent/plugins/chatcut-secure-import/tests/scan_state_db.py`. It accepts the main database path, checks the `-wal` and `-shm` siblings when present, treats an absent sidecar as `missing-not-an-error`, and emits only file presence, pattern names, and counts. It never prints matching bytes. No canary prefix, bearer header, signature parameter, or long JSON token value may be present. Generic operation names are not treated as secrets because they also occur legitimately in skill/tool descriptions. A non-zero finding is a release blocker.

The long-lived `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/state.db` is historical contaminated evidence from direct-MCP session `20260712_131108_018c19`. It is excluded from the new release gate: no synthetic canary, OAuth retry, secure-import E2E, or zero-secret pass/fail scan may target it. It is not deleted or rewritten. `editing-agent/plugins/chatcut-secure-import/tests/prepare_temp_profile.py` creates the temporary clone by copying only profile skill/plugin code, `SOUL.md`, an allow-list of non-secret config fields, and allow-listed plugin entries that actually exist at prepare time; it never synthesizes a future plugin entry. It never copies any state database, WAL/SHM, OAuth/provider credential store, environment file, log, or workspace history. The temporary clone authenticates ChatCut independently. Task 11 therefore starts with `chatcut-secure-import` only; Task 12's `sync-code` adds `chatcut-multicam-sync` after its code and source-profile config entry exist.

On success, only allow-listed secret-free evidence is exported to the long-lived smoke-test workspace, then the exact temporary root is removed after its local OAuth files are deleted. On failure, the root is moved under `/tmp/hermes-chatcut-secure-e2e-quarantine/` with mode `0700` for diagnosis; its database contents are never printed. Cleanup and quarantine refuse any source path other than `/tmp/hermes-chatcut-secure-e2e` and require the clone marker file written during setup.

Protected configuration is verified separately with `editing-agent/plugins/chatcut-secure-import/tests/hash_protected_configs.py`. The non-secret manifest is `editing-agent/workspace/chatcut-smoke-test/protected-config-hashes.json`; it stores only absolute path, present/absent state, and SHA-256. The capture set is production `/Users/ruoyu/.hermes/config.yaml`, Hermes Dev's default `hermes-home/config.yaml`, and every `hermes-home/profiles/*/config.yaml` except `editing-agent/config.yaml`. A pre-change `capture` and post-change `verify` must match exactly without dumping file contents.

### Image-generation fallback

Prefer ChatCut's `submit_image` when it is present on the Hermes MCP surface. If it is absent or returns a capability-unavailable error, `editing-agent` may call Hermes' profile-configured `image_generate` tool, save the generated artifact inside its workspace, and import that artifact with `chatcut_secure_import`. The fallback must return a ChatCut `assetId` and pass project read-back before it is considered equivalent. It may not silently change model, resolution, reference-image semantics, safety settings, or cost; those differences are disclosed before generation.

### Multicam limitation and adapter boundary

ChatCut's `multicam_sync` is editor-local: the target project must be open and connected to the user's editor. Hermes must first try the discovered `mcp_chatcut_multicam_sync` path with the clean project URL open in the Hermes browser surface. If the tool is missing from the Hermes surface or cannot reach the open editor, the capability is `PARTIAL`, not `PASS`.

The local adapter has a fixed profile-local layout: `plugins/chatcut-multicam-sync/plugin.yaml`, `plugins/chatcut-multicam-sync/README.md`, `plugins/chatcut-multicam-sync/__init__.py`, `plugins/chatcut-multicam-sync/adapter.py`, `plugins/chatcut-multicam-sync/tests/test_multicam_sync.py`, and `plugins/chatcut-multicam-sync/tests/test_gateway_executor_integration.py`. It registers `chatcut_multicam_sync`, dispatches only `mcp_chatcut_multicam_sync` through `PluginContext.dispatch_tool()`, and reads the project back through `mcp_chatcut_read_project`.

The plugin never calls, registers, or direct-dispatches `browser_navigate`, Computer Use, or any desktop callback. Browser proof must run inside an active Hermes Desktop session on the repository's existing TUI gateway, never through `hermes ... chat -q` or another standalone CLI agent. The Desktop renderer uses its active `JsonRpcGatewayClient` connection to `/api/ws`: `requestGateway('session.create', { cols: 96, source: 'desktop', profile: 'editing-agent', cwd: TEMP_WORKSPACE })` creates the session, and `requestGateway('prompt.submit', { session_id: SESSION_ID, text: PROMPT })` starts the turn. `tui_gateway.server._agent_cbs(SESSION_ID)` injects `desktop_browser_callback` because the session source is `desktop`; canonical `browser_navigate` becomes a blocking `browser.request` for that session, and the active renderer returns the same-webview result with `requestGateway('browser.respond', { request_id: REQUEST_ID, text: JSON.stringify(RESULT) })`.

Before the plugin tool call, that normal gateway-owned agent executor must call canonical `browser_navigate` for the clean `https://app.chatcut.io/editor/` project URL. Its tool result must contain `desktop_browser: true`, `success: true`, and a normalized final `url` whose `app.chatcut.io` host, `/editor/` path, and project UUID match the requested `editorUrl` and `projectId`. The candidate proof records the gateway session ID, tool name, requested URL, returned URL, `desktop_browser`, success flag, and matched project UUID. If the active-session callback is missing, the browser rail is not attached to that session, `desktop_browser` is not exactly `true`, or the final URL identifies a different project, the plugin is not called and multicam remains `PARTIAL`.

The executable regression is `plugins/chatcut-multicam-sync/tests/test_gateway_executor_integration.py`. It creates a real in-process gateway session through JSON-RPC `session.create` with `source: "desktop"`, binds a fake live Desktop transport, submits the scripted turn through JSON-RPC `prompt.submit`, answers the emitted `browser.request` through JSON-RPC `browser.respond`, and lets the normal `AIAgent` tool executor invoke canonical `browser_navigate`. The positive test asserts `desktop_browser is True`, the exact project URL match, browser-before-plugin ordering, and zero browser dispatches from `PluginContext`; the negative test covers missing/false Desktop metadata and a mismatched project URL and asserts the plugin was not invoked. The exact command is `./venv/bin/python -m pytest -q "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-multicam-sync/tests/test_gateway_executor_integration.py"`, with expected output `2 passed`. This regression validates the gateway/callback contract; the live parity proof still requires the real active Hermes Desktop renderer and its real browser webview.

The adapter is enabled only in `editing-agent/config.yaml` under `plugins.enabled` and `plugins.entries.chatcut-multicam-sync`; default, production, and every other profile must not discover it.

The adapter must never approximate synchronization by hand-computing source offsets. A reference clip that crosses a cut is split first, matching ChatCut's own constraint. If the upstream vendor tool is absent, the adapter returns `UPSTREAM_MULTICAM_UNAVAILABLE`; that state is upstream-only and fails functional parity rather than silently substituting another algorithm. Full parity requires a real two-angle test with aligned audio/lip-sync and durable item positions; until that proof exists, the limitation stays visible in the parity report.

The E2E evidence schema is conditional. Source confirmation first writes a schema-valid `multicamStatus: CANDIDATE` plus `multicamSourceAnalysis` and no PASS-only fields. Imports, item IDs, and Desktop callback proof stay in a separate candidate record. Only successful upstream sync/read-back atomically replaces that state with `multicamStatus: PASS`, `editorOpenViaExecutor: true`, `multicamAssetIds` with at least two unique asset UUIDs, an equally sized `multicamItemIds` array with at least two unique timeline item UUIDs, and `referenceItemId`. Array order is binding: `multicamItemIds[i]` must reference `multicamAssetIds[i]`, and `referenceItemId` is the first item. Failure atomically replaces `CANDIDATE` with `multicamStatus: PARTIAL`, `multicamReason`, and `multicamSourceAnalysis`; all PASS-only fields are absent so incomplete evidence cannot look successful.

The source gate requires two distinct original files with different resolved paths and SHA-256 hashes, overlapping same-take audio/timecode evidence, and visibly different camera framing. Each file is imported separately through `chatcut_secure_import` in the temporary profile and must read back as a different remote-ready asset before placement. Reusing one asset twice, duplicating one file, or treating unrelated shots as angles cannot pass. If `/Users/ruoyu/Downloads/视频测试牛肉面` has no suitable confirmed same-take angle pair, multicam and overall parity remain `PARTIAL`; the test does not fabricate a pair.

The two imported assets are snapshotted before insertion and read back afterward. Their returned item IDs are recorded in insertion order with the primary A-roll first; if a mutation response omits IDs, the verifier deterministically discovers exactly two new items by comparing the before/after item sets and matching the two distinct asset IDs, track IDs, and start times. An ambiguous/non-two-item diff or two items resolving to the same asset stops the test. `run_multicam_e2e.py` consumes both arrays and confirms the item-to-asset mapping from project read-back rather than guessing timeline items.

### Exact specialist skill set

The base `chatcut-editing` skill covers ChatCut plugin basics and secure asset import. The only additional specialist skill directories are:

- `chatcut-motion-graphics`
- `chatcut-export`
- `chatcut-image-generation`
- `chatcut-known-errors`
- `chatcut-music`
- `chatcut-product-help`
- `chatcut-shader-generation`
- `chatcut-talking-head`
- `chatcut-transcription`
- `chatcut-verification`
- `chatcut-video-generation`
- `chatcut-voice`
- `chatcut-widget-forms`

Each directory contains exactly one `SKILL.md` operating contract and one `evals/evals.json` routing suite. Together with `chatcut-editing`, the parity target is 14 profile-local skills. No wildcard-named directory or unspecified specialist module is part of the implementation.

### Licensing constraints

The installed Codex plugin and its `upload-media.mjs`/`@chatcut/skill` helper are behavioral references, not source dependencies. No ChatCut helper source, bundled binary, or specialist-skill prose is copied, vendored, imported, linked, or redistributed unless a compatible license and required notices are first recorded. In particular, a GPL-licensed or license-unclear helper cannot be Hermes' primary import implementation. Optional execution of a separately installed user tool is a future interoperability fallback only and cannot be required for the secure path.

The secure uploader is a clean-room Python implementation based on the authenticated MCP/runtime protocol and uses Hermes' pinned `httpx` dependency. System `ffmpeg`/`ffprobe` may be invoked for media compatibility but are not bundled; their actual build license/configuration must be recorded before distribution. Every clean-room specialist skill must cite its permitted source basis and use original wording.

## Authentication and secrets

The integration may use the same ChatCut account the user approved, but it must authenticate through Hermes. Codex OAuth token files will not be copied or inspected. Credentials must stay in Hermes' normal profile-scoped credential store and must not be embedded in `SKILL.md`, scripts, logs, or the repository.

If Hermes cannot complete the remote MCP OAuth flow directly, the fallback is a profile-local adapter that delegates to a supported authenticated client. This fallback must preserve profile isolation and must not expose bearer tokens to prompts or files under the skill directory.

## Runtime flow

1. `editing-agent` discovers `chatcut-editing` from its own skill root.
2. The skill checks ChatCut MCP availability and authentication before editing.
3. The agent creates or targets a project and records its project ID.
4. The agent imports a small, explicitly selected local test asset without mutating the source.
5. The agent creates or updates a 9:16 timeline and adds the imported media.
6. The agent reads the project back to verify durable state.
7. The agent returns a clean editor URL and records evidence in its standard edit report.

## Failure handling

- Missing OAuth support: report the exact Hermes capability gap, then test the isolated adapter route.
- Import failure: distinguish registration, byte upload, transcode, and timeline insertion; do not claim import from registration alone.
- Browser handoff failure: return the clean editor URL while preserving the successful project mutation result.
- Export failure: do not block the initial integration proof; export is a separate follow-up gate after project/timeline verification.
- Any missing tool or server: stop at the failing layer and retain completed evidence.

## Verification plan

Verification proceeds in increasing-risk stages:

1. Static discovery: confirm the profile-local skill is listed and its paths are self-contained.
2. MCP handshake: confirm Hermes can enumerate ChatCut tools while running as `editing-agent`.
3. Authentication: complete OAuth and perform a read-only project listing or equivalent call.
4. Mutation smoke test: create a clearly named test project.
5. Media test: create the fixed temporary profile clone, complete separate ChatCut OAuth, and import one small source from `/Users/ruoyu/Downloads/视频测试牛肉面` without modifying it.
6. Timeline test: create a 9:16 timeline, insert the media, and read the project back.
7. Handoff: verify the returned editor URL opens or is directly usable, scan only the temporary profile database, export secret-free evidence, and teardown or quarantine the temporary root.

The final report must separate verified successes from unsupported or untested features. A passing test requires durable project state, not only a successful command exit.

## Out of scope

- Full 39-file production import.
- Completion of the existing 60-second Codex edit.
- Cloud or local final export.
- Changes to Hermes core, global MCP catalogs, or production Hermes profiles.
- Sharing ChatCut access with other Hermes agents.

These exclusions apply to the initial secure-import proof. The expanded parity audit still inventories export and the other Codex capabilities, ports their operating guidance where licensing permits, and records each as `PASS`, `PARTIAL`, `BLOCKED`, or `UNTESTED`. It does not spend generation credits, launch a full production render, or upload all 39 files without a separate user-authorized test.
