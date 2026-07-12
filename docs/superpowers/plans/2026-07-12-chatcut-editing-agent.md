# ChatCut Editing Agent Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Install and prove a profile-local ChatCut editing capability for Hermes Dev's `editing-agent`, then close or explicitly adapt every Codex ChatCut capability without modifying Hermes core or production `~/.hermes`.

**Architecture:** Add one self-contained skill, one OAuth HTTP MCP entry, and one profile-local `chatcut-secure-import` plugin under the isolated profile. The plugin consumes raw import credentials only inside `PluginContext.dispatch_tool()` and streams uploads with `httpx`; the model sees only a safe import result. Validate discovery, authentication, secret non-persistence, real project/media/timeline mutations, specialist workflows, and a capability-by-capability parity matrix.

**Tech Stack:** Hermes profile skills/plugins, YAML configuration, Hermes MCP OAuth 2.1 client, ChatCut remote MCP, Python 3, pinned `httpx`, optional system `ffmpeg`/`ffprobe`, pytest/shell assertions.

The approved expansion in the design replaces Node/ChatCut helper upload as the primary route. The clean-room `httpx` plugin is primary; system `ffmpeg`/`ffprobe` are optional compatibility tools, and any separately installed ChatCut CLI is non-required fallback only after license review.

---

## File map

- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-editing/SKILL.md` — Hermes-specific ChatCut operating policy.
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-editing/scripts/preflight.sh` — non-secret dependency and configuration checks.
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-editing/evals/evals.json` — profile skill routing examples.
- Modify: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/config.yaml` — profile-scoped ChatCut OAuth MCP registration.
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/verification.md` — live test evidence and exact project/editor identifiers.
- Modify: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/SOUL.md` — one narrow capability pointer and completion rules.
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/plugin.yaml` — profile-local plugin manifest.
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/README.md` — clean-room provenance, dependency licenses, and operator configuration.
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/__init__.py` — secure tool registration and raw-tool guards.
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/importer.py` — clean-room import protocol, streaming upload, redaction, and read-back verification.
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/tests/test_secure_import.py` — fake-transport, guard, schema, and zero-secret persistence tests.
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/tests/scan_state_db.py` — non-secret SQLite/main/WAL/SHM pattern scanner.
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/tests/hash_protected_configs.py` — SHA-256 capture/verify utility for protected profile configs.
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/tests/prepare_temp_profile.py` — allow-listed temporary profile clone, evidence export, teardown, and quarantine.
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-multicam-sync/plugin.yaml` — profile-local multicam adapter manifest.
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-multicam-sync/README.md` — adapter boundary and upstream dependency.
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-multicam-sync/__init__.py` — `chatcut_multicam_sync` registration.
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-multicam-sync/adapter.py` — editor URL validation, upstream dispatch, and read-back.
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-multicam-sync/tests/test_multicam_sync.py` — adapter unit/isolation tests.
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-editing/evals/run_routing_evals.py` — routing suite runner for all 14 profile skills.
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-image-generation/tests/test_fallback.py` — preferred/fallback/cost-disclosure tests.
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/run_multicam_e2e.py` — real editor-local multicam proof.
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/select_multicam_sources.py` — same-take audio/timecode analysis, contact-sheet confirmation, and distinct-file verification.
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/validate_parity_matrix.py` — exact tool/skill/status matrix validator.
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/parity-matrix.md` — Codex-to-Hermes capability evidence and limitations.

The specialist skill files are exactly:

| Skill directory | Operating contract | Routing suite |
|---|---|---|
| `chatcut-motion-graphics` | `skills/chatcut-motion-graphics/SKILL.md` | `skills/chatcut-motion-graphics/evals/evals.json` |
| `chatcut-export` | `skills/chatcut-export/SKILL.md` | `skills/chatcut-export/evals/evals.json` |
| `chatcut-image-generation` | `skills/chatcut-image-generation/SKILL.md` | `skills/chatcut-image-generation/evals/evals.json` |
| `chatcut-known-errors` | `skills/chatcut-known-errors/SKILL.md` | `skills/chatcut-known-errors/evals/evals.json` |
| `chatcut-music` | `skills/chatcut-music/SKILL.md` | `skills/chatcut-music/evals/evals.json` |
| `chatcut-product-help` | `skills/chatcut-product-help/SKILL.md` | `skills/chatcut-product-help/evals/evals.json` |
| `chatcut-shader-generation` | `skills/chatcut-shader-generation/SKILL.md` | `skills/chatcut-shader-generation/evals/evals.json` |
| `chatcut-talking-head` | `skills/chatcut-talking-head/SKILL.md` | `skills/chatcut-talking-head/evals/evals.json` |
| `chatcut-transcription` | `skills/chatcut-transcription/SKILL.md` | `skills/chatcut-transcription/evals/evals.json` |
| `chatcut-verification` | `skills/chatcut-verification/SKILL.md` | `skills/chatcut-verification/evals/evals.json` |
| `chatcut-video-generation` | `skills/chatcut-video-generation/SKILL.md` | `skills/chatcut-video-generation/evals/evals.json` |
| `chatcut-voice` | `skills/chatcut-voice/SKILL.md` | `skills/chatcut-voice/evals/evals.json` |
| `chatcut-widget-forms` | `skills/chatcut-widget-forms/SKILL.md` | `skills/chatcut-widget-forms/evals/evals.json` |

All table paths are relative to `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/`. The base `skills/chatcut-editing/SKILL.md` and `skills/chatcut-editing/evals/evals.json` make the fourteenth skill.

### Task 1: Capture the isolated baseline

**Files:**
- Inspect: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/config.yaml`
- Inspect: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/SOUL.md`

- [ ] **Step 1: Confirm target paths and production-home exclusion**

Run:

```bash
test -d "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent"
test "$(python - <<'PY'
from pathlib import Path
print(Path('/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent').resolve())
PY
)" != "$HOME/.hermes"
```

Expected: both commands exit `0`.

- [ ] **Step 2: Save hashes of protected inputs and unrelated profile state**

Run:

```bash
shasum -a 256 "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/config.yaml" "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/SOUL.md"
git status --short
```

Expected: hashes are printed; existing unrelated repository changes are noted and left untouched.

### Task 2: Add the profile-local ChatCut skill

**Files:**
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-editing/SKILL.md`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-editing/evals/evals.json`

- [ ] **Step 1: Write routing evals before the skill**

Create `evals/evals.json` with:

```json
{
  "skill": "chatcut-editing",
  "cases": [
    {"prompt": "用 ChatCut 把本地视频剪成 60 秒竖屏短视频", "should_trigger": true},
    {"prompt": "给这个 ChatCut 项目添加字幕和转场", "should_trigger": true},
    {"prompt": "只用 ffmpeg 查询视频分辨率", "should_trigger": false}
  ]
}
```

- [ ] **Step 2: Write the self-contained skill**

Create `SKILL.md` with YAML frontmatter naming `chatcut-editing`, then document these exact contracts:

```markdown
- Run preflight before the first ChatCut mutation in a session.
- Use only the profile-scoped `chatcut` MCP server.
- Never copy Codex OAuth tokens or Codex-only editor boot tokens.
- Read project state before mutation and read it back afterward.
- Local import is complete only after bytes are uploaded/registered and the asset is readable by ChatCut.
- Do not mutate or delete source media.
- Return a clean ChatCut editor URL.
- Record projectId, timelineId, imported assetId, mutation result, and verification evidence.
```

Include the standard smoke-test sequence: list/create project, import one asset, create 1080x1920 timeline, insert asset, read project, return URL.

- [ ] **Step 3: Verify the skill is profile-local and self-contained**

Run:

```bash
rg -n "codex|editor-boot-token|~/.hermes" "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-editing"
```

Expected: only explicit prohibitions may mention Codex or boot tokens; there is no unfinished-marker text, production-home dependency, or external Vault path.

### Task 3: Add a preflight script

**Files:**
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-editing/scripts/preflight.sh`

- [ ] **Step 1: Write the preflight assertions**

The script must use `set -eu`, derive the profile root relative to its own location, and check:

```sh
command -v python3 >/dev/null
command -v node >/dev/null || test -x /Applications/ChatGPT.app/Contents/Resources/cua_node/bin/node
test -f "$PROFILE_ROOT/config.yaml"
grep -q '^  chatcut:' "$PROFILE_ROOT/config.yaml"
grep -q 'https://api.chatcut.io/api/external-mcp/mcp' "$PROFILE_ROOT/config.yaml"
test -d /Users/ruoyu/Downloads/视频测试牛肉面
```

It must print machine-readable `PASS key=value` lines and never print tokens.

- [ ] **Step 2: Run it before MCP configuration and verify a controlled failure**

Run:

```bash
sh "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-editing/scripts/preflight.sh"
```

Expected: non-zero with the missing `chatcut` config check identified.

### Task 4: Register ChatCut OAuth MCP for editing-agent only

**Files:**
- Modify: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/config.yaml`

- [ ] **Step 1: Add the MCP through Hermes' profile-aware CLI**

Run from the Hermes checkout/venv:

```bash
./venv/bin/python -m hermes_cli.main -p editing-agent mcp add chatcut \
  --url "https://api.chatcut.io/api/external-mcp/mcp" \
  --auth oauth
```

Expected: `editing-agent/config.yaml` gains:

```yaml
mcp_servers:
  chatcut:
    url: https://api.chatcut.io/api/external-mcp/mcp
    auth: oauth
```

No ChatCut entry may appear in `$HOME/.hermes/config.yaml` or another profile.

- [ ] **Step 2: Add the ChatCut surface header only if Hermes supports HTTP headers in config**

If the saved schema accepts headers, add:

```yaml
    headers:
      x-chatcut-mcp-surface: hermes
```

Run `hermes -p editing-agent mcp test chatcut`. If Hermes rejects the field or ChatCut rejects the surface, remove only this header block and repeat; do not change the URL or OAuth mode.

- [ ] **Step 3: Run preflight again**

Expected: all checks print `PASS` and the script exits `0`.

### Task 5: Authenticate and prove MCP tool discovery

**Files:**
- Credential state: Hermes-managed profile OAuth store only

- [ ] **Step 1: Start profile-scoped OAuth**

Run:

```bash
./venv/bin/python -m hermes_cli.main -p editing-agent mcp login chatcut
```

Expected: browser authorization completes for the approved ChatCut account; no token is displayed or copied into the skill.

- [ ] **Step 2: Test the server through Hermes**

Run:

```bash
./venv/bin/python -m hermes_cli.main -p editing-agent mcp list
./venv/bin/python -m hermes_cli.main -p editing-agent mcp test chatcut
```

Expected: ChatCut is listed for `editing-agent`; connection succeeds and reports discovered tools.

- [ ] **Step 3: Verify profile isolation**

Run:

```bash
./venv/bin/python -m hermes_cli.main mcp list
./venv/bin/python -m hermes_cli.main -p video-studio mcp list
```

Expected: neither non-profile command lists a newly added ChatCut server.

### Task 6: Preserve the historical direct-MCP baseline without rerunning it

**Files:**
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/verification.md`

- [ ] **Step 1: Select one small original video without mutating it**

Run:

```bash
find /Users/ruoyu/Downloads/视频测试牛肉面 -type f \( -iname '*.mov' -o -iname '*.mp4' \) -print0 |
  xargs -0 stat -f '%z %N' | sort -n | head -1
```

Expected: one `.MOV` or `.MP4` path is selected; `.LRF` files are excluded.

- [ ] **Step 2: Record the existing historical result**

Do not run another ChatCut/OAuth/import command against the long-lived `editing-agent` profile. Record that session `20260712_131108_018c19` created project `6f0b6513-c854-499c-974c-56e8327b5406` and exposed a short-lived import credential to its state database. Treat this as historical `PARTIAL` evidence only. The clean live proof is Task 11's fresh temporary profile.

- [ ] **Step 3: Validate durable evidence**

The verification file must contain non-empty values for:

```markdown
- projectId:
- timelineId:
- assetId:
- sourcePath:
- sourceSha256Before:
- sourceSha256After:
- editorUrl:
- readBackResult:
```

Run `shasum -a 256` before and after and require identical source hashes.

The final verification document also requires this multicam evidence schema after Task 12:

```json
{
  "type": "object",
  "additionalProperties": true,
  "required": ["multicamAssetIds", "multicamItemIds", "referenceItemId"],
  "properties": {
    "multicamAssetIds": {
      "type": "array",
      "items": {"type": "string", "format": "uuid"},
      "minItems": 2,
      "uniqueItems": true
    },
    "multicamItemIds": {
      "type": "array",
      "items": {"type": "string", "format": "uuid"},
      "minItems": 2,
      "uniqueItems": true
    },
    "referenceItemId": {
      "type": "string",
      "format": "uuid"
    }
  }
}
```

The verifier additionally requires both arrays to have the same length, `referenceItemId` to equal `multicamItemIds[0]`, and project read-back to prove `multicamItemIds[i]` references `multicamAssetIds[i]` for every index.

- [ ] **Step 4: Open or validate the clean editor URL**

Expected: URL host is `app.chatcut.io`, contains the verified `projectId`, and contains no `editor-boot-token`.

### Task 7: Tighten the editing-agent identity and report results

**Files:**
- Modify: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/SOUL.md`
- Modify: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/verification.md`

- [ ] **Step 1: Add one capability pointer to SOUL.md**

Append under responsibilities:

```markdown
- For editable ChatCut projects, use the profile-local `chatcut-editing` skill and verify project state after every mutation.
```

Do not duplicate the detailed workflow from the skill.

- [ ] **Step 2: Run final discovery and regression checks**

Run:

```bash
./venv/bin/python -m hermes_cli.main -p editing-agent skills list | rg 'chatcut-editing'
./venv/bin/python -m hermes_cli.main -p editing-agent mcp test chatcut
git status --short
```

Expected: the skill and MCP pass; repository status contains only pre-existing unrelated changes plus the already committed design/plan documents.

- [ ] **Step 3: Write the final test verdict**

Record `PASS`, `PARTIAL`, or `FAIL` in `verification.md`. `PASS` requires discovered skill, authenticated MCP, created project, imported asset, timeline mutation, read-back proof, unchanged source hash, and clean editor URL. State unsupported or untested export features separately.

### Task 8: Specify the secure-import contract with failing tests

**Files:**
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/plugin.yaml`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/README.md`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/tests/test_secure_import.py`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/tests/scan_state_db.py`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/tests/hash_protected_configs.py`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/tests/prepare_temp_profile.py`

- [ ] **Step 1: Record the dependency and license basis before implementation**

Record in `plugin.yaml` and an adjacent README that the implementation is clean-room Python, requires Hermes' pinned `httpx`, and does not contain or require the installed Codex `upload-media.mjs`, `@chatcut/skill`, or bundled ffmpeg binaries. Query installed package metadata for the `httpx` license and record the exact version. Record `ffmpeg -version` configuration only if system ffmpeg is used. Do not copy upstream prose or source into the plugin.

- [ ] **Step 2: Define the model-facing schema**

Register this exact schema for `chatcut_secure_import`:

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

Test all required fields, both boolean values, every enum value, every default, absolute-path rejection, UUID rejection, and `additionalProperties: false`. The schema cannot accept `token`, `endpoint`, `url`, `headers`, or arbitrary request bodies.

Success JSON must contain only `ok`, `projectId`, `assetId`, `sourcePath`, `sourceSha256`, `bytesUploaded`, `uploadState`, `remoteReady`, `transcriptionState`, and `warnings`. Error JSON must contain only `ok`, `stage`, `code`, `message`, and `retryable`.

- [ ] **Step 3: Write fake-transport tests before code**

Use `httpx.MockTransport` and a fake `PluginContext.dispatch_tool()` response containing unique token, endpoint, single-upload URL, multipart URLs, and signature-query canaries. Add failing tests for:

- single-file streaming and multipart part ordering/ETags;
- exact HTTPS origin allow-lists, no redirects, private/loopback rejection, and source-root/symlink rejection;
- read-only source handling and identical SHA-256 before/after;
- registration-not-complete versus upload-complete/read-back-complete states;
- redaction of bearer tokens, endpoints, signed URLs, query strings, headers, and raw upstream bodies on every exception path;
- safe success/error key sets with no additional fields;
- `pre_tool_call` blocking of model-originated `mcp_chatcut_import_media` and sanitized aliases;
- signed-secret marker blocking across terminal, browser, HTTP, and file-write tool arguments;
- internal `PluginContext.dispatch_tool()` remaining callable by the secure handler.

- [ ] **Step 4: Add the state database canary scanner and test**

Implement `tests/scan_state_db.py` with required `--db`, optional `--report`, and `--require-zero`. It scans the requested file plus its `-wal` and `-shm` siblings as raw bytes. Missing WAL/SHM files are recorded as `missing-not-an-error`; a missing main database is an error. The JSON report contains only `files`, `missingSidecars`, `counts`, and `totalFindings`, never matched bytes or surrounding content. The fixed byte/regex patterns are the canary prefixes `CHATCUT_IMPORT_CANARY_`, `CHATCUT_SIGNED_URL_CANARY_`, and `CHATCUT_RAW_IMPORT_RESPONSE_CANARY_`; `Authorization: Bearer`; `X-Amz-Signature`; `X-Amz-Credential`; `X-Goog-Signature`; and a JSON `token` string value of 20 or more token characters. Generic action/field names are excluded to avoid false positives from legitimate skill and schema text.

Run a minimal Hermes test session against a temporary `HERMES_HOME`; the test appends `uuid.uuid4()` to each of the three canary prefixes, then finishes the fake signed upload through the plugin. Run:

```bash
./venv/bin/python "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/tests/scan_state_db.py" \
  --db "/tmp/chatcut-secure-import-hermes-home/state.db" \
  --report "/tmp/chatcut-secure-import-state-scan.json" \
  --require-zero
```

Expected stdout: `PASS state_db_scan total_findings=0 missing_sidecars_allowed=true`; exit `0`. The test also creates runs with only `state.db`, with `state.db-wal`, and with both sidecars so absent-file handling is covered.

- [ ] **Step 5: Capture protected configuration hashes before profile changes**

Implement `tests/hash_protected_configs.py` with `capture` and `verify` subcommands. It records only absolute path, present/absent state, and SHA-256. The fixed set is `/Users/ruoyu/.hermes/config.yaml`, `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/config.yaml`, and every `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/*/config.yaml` except `editing-agent/config.yaml`.

Run before Tasks 10-12 mutate the editing profile:

```bash
./venv/bin/python "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/tests/hash_protected_configs.py" capture \
  --manifest "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/protected-config-hashes.json"
```

Expected stdout: `PASS protected_config_hashes action=capture excluded_profile=editing-agent`; the manifest must include production, Hermes Dev default, and all other present profile configs without file contents.

- [ ] **Step 6: Implement the temporary-profile lifecycle utility**

Implement `tests/prepare_temp_profile.py` with `prepare`, `sync-code`, `export-evidence`, `teardown`, and `quarantine` subcommands. Every mutating subcommand accepts only the exact root `/tmp/hermes-chatcut-secure-e2e`, requires or creates `/tmp/hermes-chatcut-secure-e2e/.chatcut-secure-e2e-root`, and refuses symlinks or any resolved path outside that root.

`prepare` copies `skills/`, `plugins/`, and `SOUL.md`; writes a new temporary `profiles/editing-agent/config.yaml` from an allow-list containing the profile/model selector, toolset selection, `mcp_servers.chatcut` URL/auth/non-secret headers, and the two ChatCut plugin entries. It never copies `state.db*`, OAuth/provider auth stores, `.env` files, logs, workspace history, caches, or unknown config keys. `sync-code` refreshes only skills/plugins and those allow-listed config fields. After the scan report says zero findings, `export-evidence` copies only `verification.md`, `state-db-secret-scan.json`, `multicam-sources.json`, and `multicam-contact-sheet.jpg`; pass mode rejects a selection file that is absent, unconfirmed, or contains duplicate paths/hashes. `--allow-partial-selection` may export a source-analysis file explicitly marked `PARTIAL`, but its output is also `PARTIAL` and cannot satisfy parity. `teardown` deletes only the validated fixed root after successful export. `quarantine` moves a failed root into a UTC-named mode-`0700` child of `/tmp/hermes-chatcut-secure-e2e-quarantine/` and prints only that path, not database contents.

Unit tests must prove all excluded file classes remain absent and that teardown/quarantine reject another path.

- [ ] **Step 7: Prove the tests fail for the missing implementation**

Run:

```bash
./venv/bin/python -m pytest -q "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/tests/test_secure_import.py"
```

Expected: tests fail because the secure plugin implementation does not exist yet; keep the failure output as red-phase evidence.

### Task 9: Implement the profile-local secure importer

**Files:**
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/__init__.py`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/importer.py`
- Modify: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/tests/test_secure_import.py`

- [ ] **Step 1: Register the tool and policy hook**

In `register(ctx)`, capture the real `PluginContext` in the handler closure, register `chatcut_secure_import` under a `chatcut_secure` toolset, and register `pre_tool_call`. The hook blocks model-originated raw import-session calls and any tool arguments containing bearer/signed-URL markers. It returns only a stable block message that points to `chatcut_secure_import`.

- [ ] **Step 2: Acquire the import session internally**

Resolve the canonical registry name `mcp_chatcut_import_media` exactly and fail closed if it is absent. Call it only through `ctx.dispatch_tool()` with the ChatCut `create_session` action and `projectId`. Parse the returned JSON in memory, validate the expected shape, and immediately place the token/endpoint inside a short-lived import-session object whose `repr` and log formatting are redacted. Never call terminal or write a helper command.

- [ ] **Step 3: Validate and fingerprint the source**

Resolve `sourcePath`, require a regular non-symlink file under the plugin's configured source roots, validate extension/MIME and maximum size, open read-only, and compute SHA-256. If compatibility normalization is required, call only the user's system `ffprobe`/`ffmpeg`, put output under a mode-`0700` plugin temp directory, pass no secrets, and delete generated temporary media in `finally`. Never modify or relink the original.

- [ ] **Step 4: Implement direct `httpx` upload**

Use an injected `httpx.Client` for testability. Disable redirects and environment proxy inheritance for signed uploads unless explicitly approved by profile configuration. Validate exact HTTPS import and upload origins before every request. Stream a single upload from the file handle; for multipart, request bounded part-URL batches through the import endpoint, stream exact byte ranges, collect only part numbers and ETags, complete multipart, then call the ChatCut completion action. Apply bounded timeouts and retry only idempotent upload-part operations for `408`, `425`, `429`, and transient `5xx` responses.

- [ ] **Step 5: Verify remote readiness and return a safe result**

Read the project/assets back through `ctx.dispatch_tool("mcp_chatcut_read_project", ...)`. Return `uploadState: "complete"` and `remoteReady: true` only when the asset is readable and remote-backed. Normalize all failures through one redactor and validate the outgoing key allow-list before JSON serialization.

- [ ] **Step 6: Run the full plugin test file to green**

Run the Task 8 pytest command. Expected: all tests pass, including multipart, guard, redaction, and zero-secret persistence tests.

### Task 10: Install and enable the secure path for editing-agent only

**Files:**
- Modify: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/config.yaml`
- Modify: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-editing/SKILL.md`
- Modify: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-editing/scripts/preflight.sh`

- [ ] **Step 1: Enable only the profile-local plugin**

Add `chatcut-secure-import` to `plugins.enabled` in the isolated `editing-agent/config.yaml`. Add exact `allowed_source_roots`, `allowed_import_origins`, and `allowed_signed_upload_origins` under `plugins.entries.chatcut-secure-import`; derive actual origins from one authenticated probe without recording token/query values. Confirm no entry is added to production `$HOME/.hermes`, another profile, or the repository's bundled plugins.

- [ ] **Step 2: Make secure import the only documented local path**

Update `chatcut-editing/SKILL.md` to require `chatcut_secure_import` for every local file. Explicitly prohibit direct `mcp_chatcut_import_media`, terminal upload helpers, tokens in commands/files, and declaring success from placeholder registration. Update preflight to require the enabled plugin and to print only non-secret `PASS key=value` lines.

- [ ] **Step 3: Verify discovery and guards in a fresh process**

Run:

```bash
./venv/bin/python -m hermes_cli.main -p editing-agent skills list | rg 'chatcut-editing'
./venv/bin/python -m hermes_cli.main -p editing-agent mcp test chatcut
./venv/bin/python -m hermes_cli.main -p editing-agent tools list | rg 'chatcut_secure_import'
```

Do not place synthetic tokens or signed URLs into a long-lived profile conversation. Test both guards only through the plugin's temporary-home/fake-transport pytest cases:

```bash
HERMES_HOME="/tmp/chatcut-secure-guard-unit-home" ./venv/bin/python -m pytest -q \
  "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/tests/test_secure_import.py" \
  -k 'raw_import_guard or signed_secret_guard or internal_dispatch'
```

Expected: guard tests pass, raw dispatch counters remain zero, and the temporary unit home is removed by the test fixture. The long-lived `editing-agent/state.db` receives no synthetic marker.

- [ ] **Step 4: Recheck profile isolation**

Run the default and `video-studio` tool/plugin lists. Expected: neither exposes `chatcut_secure_import`; production `$HOME/.hermes` hashes remain unchanged.

### Task 11: Repeat the live import/timeline proof with zero-secret evidence

**Files:**
- Create: `/tmp/hermes-chatcut-secure-e2e/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/verification.md`
- Create: `/tmp/hermes-chatcut-secure-e2e/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/state-db-secret-scan.json`
- Preserve: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/state.db` — historical contaminated evidence; do not mutate, scan as a pass gate, or delete.

- [ ] **Step 1: Build the fixed fresh temporary profile**

Run:

```bash
./venv/bin/python "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/tests/prepare_temp_profile.py" prepare \
  --source-profile "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent" \
  --temp-root "/tmp/hermes-chatcut-secure-e2e" \
  --if-exists quarantine
```

Expected stdout: `PASS temp_profile_prepare root=/tmp/hermes-chatcut-secure-e2e state_files_copied=0 credentials_copied=0`; exit `0`. Confirm the clone has its marker file, copied code/SOUL, allow-listed config, an empty workspace, and no `state.db*`, OAuth/provider auth store, `.env`, log, cache, or historical session file.

The long-lived database and session `20260712_131108_018c19` remain read-only historical evidence. Do not insert synthetic markers into them and do not use them in the new pass/fail result.

- [ ] **Step 2: Complete separate OAuth and run only in the temporary home**

Select the smallest non-`.LRF` MP4/MOV from `/Users/ruoyu/Downloads/视频测试牛肉面` and record its SHA-256. Every Hermes command in this step sets the temporary home explicitly:

```bash
HERMES_HOME="/tmp/hermes-chatcut-secure-e2e/hermes-home" ./venv/bin/python -m hermes_cli.main -p editing-agent mcp login chatcut
HERMES_HOME="/tmp/hermes-chatcut-secure-e2e/hermes-home" ./venv/bin/python -m hermes_cli.main -p editing-agent mcp test chatcut
HERMES_HOME="/tmp/hermes-chatcut-secure-e2e/hermes-home" ./venv/bin/python -m hermes_cli.main -p editing-agent chat -q \
  "使用 chatcut-editing 和 chatcut_secure_import 在全新的临时 profile 中创建 Hermes-Editing-Agent-ChatCut-Secure-E2E-2026-07-12；导入选定的最小牛肉面原始视频，创建 1080x1920 时间线，插入素材并读回验证。只把无密钥证据写到 workspace/chatcut-smoke-test/verification.md，不导出，不改源文件。"
```

The OAuth browser flow must create credentials only under `/tmp/hermes-chatcut-secure-e2e/hermes-home`. Require `uploadState: complete`, `remoteReady: true`, a durable timeline item, and a clean `app.chatcut.io` editor URL with no token/query secret. No command in this step may use the long-lived Hermes Dev home.

- [ ] **Step 3: Prove source integrity and state zero-secret**

Record identical source hashes before/after. Run the fixed scanner only against the temporary profile database:

```bash
./venv/bin/python "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/tests/scan_state_db.py" \
  --db "/tmp/hermes-chatcut-secure-e2e/hermes-home/profiles/editing-agent/state.db" \
  --report "/tmp/hermes-chatcut-secure-e2e/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/state-db-secret-scan.json" \
  --require-zero
```

Expected stdout: `PASS state_db_scan total_findings=0 missing_sidecars_allowed=true`; exit `0`. Scanner scope is exactly the temporary `state.db` and its present `-wal`/`-shm` siblings. The report may mark a sidecar `missing-not-an-error`, but all present files must have zero counts. The long-lived contaminated database is explicitly outside scanner scope.

- [ ] **Step 4: Record exact live evidence**

Write temporary-home session ID, project/timeline/asset IDs, safe import result, read-back summary, source hashes, editor URL, zero-secret scan counts, and plugin test command/result to the temporary `verification.md`. Mark the old direct-MCP attempt as superseded and unsafe without reading/copying its database. Keep the temporary root alive for Task 12's multicam proof.

If any Task 11 command fails, stop and quarantine instead of deleting:

```bash
./venv/bin/python "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/tests/prepare_temp_profile.py" quarantine \
  --temp-root "/tmp/hermes-chatcut-secure-e2e"
```

Expected stdout begins `QUARANTINED temp_profile path_prefix=/tmp/hermes-chatcut-secure-e2e-quarantine/`. The quarantine is mode `0700`; report its path, do not print or copy its database.

### Task 12: Port specialist workflows and close the parity matrix

**Files:**
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-motion-graphics/SKILL.md`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-motion-graphics/evals/evals.json`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-export/SKILL.md`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-export/evals/evals.json`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-image-generation/SKILL.md`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-image-generation/evals/evals.json`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-known-errors/SKILL.md`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-known-errors/evals/evals.json`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-music/SKILL.md`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-music/evals/evals.json`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-product-help/SKILL.md`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-product-help/evals/evals.json`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-shader-generation/SKILL.md`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-shader-generation/evals/evals.json`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-talking-head/SKILL.md`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-talking-head/evals/evals.json`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-transcription/SKILL.md`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-transcription/evals/evals.json`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-verification/SKILL.md`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-verification/evals/evals.json`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-video-generation/SKILL.md`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-video-generation/evals/evals.json`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-voice/SKILL.md`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-voice/evals/evals.json`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-widget-forms/SKILL.md`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-widget-forms/evals/evals.json`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-editing/evals/run_routing_evals.py`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-image-generation/tests/test_fallback.py`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-multicam-sync/plugin.yaml`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-multicam-sync/README.md`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-multicam-sync/__init__.py`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-multicam-sync/adapter.py`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-multicam-sync/tests/test_multicam_sync.py`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/select_multicam_sources.py`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/run_multicam_e2e.py`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/parity-matrix.md`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/validate_parity_matrix.py`

- [ ] **Step 1: Inventory both surfaces**

Export only names, descriptions, and JSON schemas for all discovered `mcp_chatcut_*` tools in Hermes and the installed Codex ChatCut manifest. Build a matrix keyed by capability, not host-prefixed name. Include project/timeline editing, media import/download, transcription/captions, talking-head cleanup, Motion Graphics, shaders, music, voice, image/video generation, export, progress tracking, verification, product help/forms, and multicam.

- [ ] **Step 2: Create clean-room specialist skills**

Create exactly the 13 specialist directories and 26 `SKILL.md`/`evals/evals.json` files listed in this task's file list. Together with `chatcut-editing`, the runtime must discover exactly 14 profile-local ChatCut skills. Write original Hermes guidance, use current Hermes MCP schemas as the executable contract, and reference `chatcut_secure_import` for local assets. Do not copy Codex skill prose, helper source, or bundled binaries. Each skill records its permitted source basis and requires project read-back after mutation.

Each `evals/evals.json` contains exactly three cases: two prompts that must select that skill and one adjacent-domain prompt that must not. Implement `skills/chatcut-editing/evals/run_routing_evals.py` to run all 42 cases through `editing-agent`, inspect the selected skill event rather than the final prose, and write a non-secret JSON report. Run:

```bash
./venv/bin/python "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/tests/prepare_temp_profile.py" sync-code \
  --source-profile "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent" \
  --temp-root "/tmp/hermes-chatcut-secure-e2e"
HERMES_HOME="/tmp/hermes-chatcut-secure-e2e/hermes-home" ./venv/bin/python "/tmp/hermes-chatcut-secure-e2e/hermes-home/profiles/editing-agent/skills/chatcut-editing/evals/run_routing_evals.py" \
  --profile editing-agent \
  --skills-root "/tmp/hermes-chatcut-secure-e2e/hermes-home/profiles/editing-agent/skills" \
  --report "/tmp/hermes-chatcut-secure-e2e/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/routing-evals.json"
```

Expected setup stdout: `PASS temp_profile_sync state_files_copied=0 credentials_copied=0`; routing stdout: `PASS routing total=42 passed=42 failed=0`; exit `0`. Any wrong trigger, missed trigger, unlisted fifteenth ChatCut skill, or state/credential copy fails the task.

- [ ] **Step 3: Add and test image-generation fallback**

Prefer `mcp_chatcut_submit_image`. When it is missing or explicitly capability-unavailable, call the profile-configured `image_generate`, save the result in the isolated workspace, and pass it through `chatcut_secure_import`. Before any paid generation, disclose provider/model, size, count, and cost implications. A fallback is `PASS` only when the resulting ChatCut `assetId` is present in project read-back; otherwise record `PARTIAL` with the exact layer that failed.

Create `skills/chatcut-image-generation/tests/test_fallback.py` with exactly three deterministic tests: ChatCut-native preference, Hermes `image_generate` fallback followed by secure import/read-back, and refusal when cost/model/size/count disclosure is missing. Use fake provider results and a temporary image so the regression spends no credits. Run:

```bash
./venv/bin/python -m pytest -q "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-image-generation/tests/test_fallback.py"
```

Expected final pytest line: `3 passed`; exit `0`. A live paid generation is a separate user-authorized check and is recorded in the matrix, not silently executed by this regression.

- [ ] **Step 4: Implement and test the exact multicam adapter**

Create the five `plugins/chatcut-multicam-sync/` files listed above. Register `chatcut_multicam_sync` with required `projectId`, `editorUrl`, `itemIds` containing at least two item UUIDs, optional `referenceItemId`, and `additionalProperties: false`. The adapter must validate `https://app.chatcut.io/editor/`, require the URL project UUID to equal `projectId`, open/verify it through the Hermes browser tool, dispatch `mcp_chatcut_multicam_sync` internally, and read back through `mcp_chatcut_read_project`. It returns `UPSTREAM_MULTICAM_UNAVAILABLE` if the vendor tool is absent and never computes offsets itself.

Add only this profile-local configuration:

```yaml
plugins:
  enabled:
    - chatcut-secure-import
    - chatcut-multicam-sync
  entries:
    chatcut-multicam-sync:
      allowed_editor_hosts:
        - app.chatcut.io
      browser_tool: desktop_browser_navigate
      upstream_tool: mcp_chatcut_multicam_sync
      readback_tool: mcp_chatcut_read_project
```

Merge with existing `plugins` keys without removing other enabled plugins. Create exactly five unit tests: URL/project binding, browser-before-upstream order, upstream argument forwarding, durable read-back proving two items map to two different assets, and fail-closed upstream absence. Run:

```bash
./venv/bin/python -m pytest -q "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-multicam-sync/tests/test_multicam_sync.py"
./venv/bin/python "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/tests/prepare_temp_profile.py" sync-code \
  --source-profile "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent" \
  --temp-root "/tmp/hermes-chatcut-secure-e2e"
```

Expected pytest line: `5 passed`; sync line: `PASS temp_profile_sync state_files_copied=0 credentials_copied=0`; exit `0`. The temporary home now has the multicam adapter/config but retains its independently created OAuth and state.

Verify isolation:

```bash
./venv/bin/python -m hermes_cli.main -p editing-agent plugins list --plain | rg '^chatcut-multicam-sync\b'
if ./venv/bin/python -m hermes_cli.main plugins list --plain | rg -q '^chatcut-multicam-sync\b'; then exit 1; fi
for profile_dir in "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles"/*; do
  test -d "$profile_dir" || continue
  profile_name=$(basename "$profile_dir")
  test "$profile_name" = "editing-agent" && continue
  if ./venv/bin/python -m hermes_cli.main -p "$profile_name" plugins list --plain | rg -q '^chatcut-multicam-sync\b'; then exit 1; fi
done
echo 'PASS multicam_isolation editing_agent=true default=false other_profiles=false'
```

Expected final stdout line: `PASS multicam_isolation editing_agent=true default=false other_profiles=false`; exit `0`.

Select and confirm two honest multicam sources before import. `select_multicam_sources.py analyze` accepts only distinct resolved files with different SHA-256 hashes; uses timecode/creation metadata plus ffmpeg-extracted mono audio to require at least 10 seconds of overlap and normalized cross-correlation of at least `0.80`; and produces a contact sheet for angle review. Run:

```bash
./venv/bin/python "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/select_multicam_sources.py" analyze \
  --source-root "/Users/ruoyu/Downloads/视频测试牛肉面" \
  --selection "/tmp/hermes-chatcut-secure-e2e/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/multicam-sources.json" \
  --contact-sheet "/tmp/hermes-chatcut-secure-e2e/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/multicam-contact-sheet.jpg" \
  --min-overlap-seconds 10 \
  --min-audio-correlation 0.80
```

A candidate prints `CANDIDATE multicam_sources files=2 distinct_hashes=true same_take_audio=true review_required=true`. Inspect the contact sheet and confirm that the two files show visibly different camera framing of the same recorded moment, then run:

```bash
./venv/bin/python "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/select_multicam_sources.py" confirm \
  --selection "/tmp/hermes-chatcut-secure-e2e/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/multicam-sources.json" \
  --contact-sheet "/tmp/hermes-chatcut-secure-e2e/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/multicam-contact-sheet.jpg" \
  --distinct-angle-observed
```

Expected confirmation stdout: `PASS multicam_source_selection files=2 distinct_hashes=true same_take=true distinct_angles=true`; exit `0`. The script also provides a read-only `verify` subcommand that re-hashes both paths and requires the stored same-take metrics plus angle confirmation. If analysis finds no qualifying audio/timecode pair, or visual review does not show different angles, it prints `PARTIAL multicam_source_selection reason=no_suitable_same_take_angles`, records the multicam/parity row `PARTIAL`, and stops this path. Do not duplicate one file, reuse one ChatCut asset, or substitute unrelated shots to force a pass.

If no suitable confirmed same-take angle pair is available, the verdict is `PARTIAL`, never `PASS`.

For that honest `PARTIAL` outcome, skip both imports, item placement, `run_multicam_e2e.py`, and the resolved-parity validator. Export the partial analysis and remove the temporary OAuth home cleanly:

```bash
./venv/bin/python "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/tests/prepare_temp_profile.py" export-evidence --temp-root "/tmp/hermes-chatcut-secure-e2e" --destination "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test" --allow-partial-selection
./venv/bin/python "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/tests/prepare_temp_profile.py" teardown --temp-root "/tmp/hermes-chatcut-secure-e2e"
```

Expected lines: `PARTIAL temp_profile_evidence_export reason=no_suitable_same_take_angles` and `PASS temp_profile_teardown removed=true`. This is a completed honest audit with overall `PARTIAL`, not a parity `PASS`.

Import both confirmed files separately through the secure plugin and populate the asset evidence before placement:

```bash
HERMES_HOME="/tmp/hermes-chatcut-secure-e2e/hermes-home" ./venv/bin/python -m hermes_cli.main -p editing-agent chat -q \
  "读取 workspace/chatcut-smoke-test/multicam-sources.json。对其中两个不同的 sourcePath 分别调用一次 chatcut_secure_import，必须获得两个不同且 remoteReady 的 assetId，并按参考机位在前写入 verification.md 的 multicamAssetIds。读回项目确认两个 asset 均存在且各自 sourceSha256 与 selection 文件一致。任何重复 assetId、重复哈希、导入失败或读回不一致都停止；禁止把一个素材放两次冒充多机位。"
```

Then populate item evidence deterministically:

1. Require `multicamAssetIds` contains at least two unique UUIDs whose read-back source hashes match the two confirmed files.
2. Read the temporary project's timeline and retain the complete pre-insertion item-ID set.
3. Place one item from `multicamAssetIds[0]` as the primary reference and one item from `multicamAssetIds[1]` as the follower; split the follower first if it spans a reference cut.
4. Record the two mutation-returned item UUIDs in insertion order as `multicamItemIds` and set `referenceItemId` to `multicamItemIds[0]`.
5. If either mutation response omits its item UUID, read the project back and compute `afterItemIds - beforeItemIds`; then filter by the two distinct asset IDs, target track IDs, and requested start times. Require exactly two unique matches, order them to align with `multicamAssetIds`, and write them. Any zero/one/more-than-two or ambiguous match stops the test.
6. Read back again and require `multicamItemIds[i]` references `multicamAssetIds[i]` at both indexes; two items referencing one asset fail.

Run the placement/population turn only in the temporary home:

```bash
HERMES_HOME="/tmp/hermes-chatcut-secure-e2e/hermes-home" ./venv/bin/python -m hermes_cli.main -p editing-agent chat -q \
  "读取 workspace/chatcut-smoke-test/verification.md 指定的临时项目和两个不同 multicamAssetIds。保存插入前 item ID 集合；分别用第一个 asset 放参考片段、第二个 asset 放跟随片段；再次读回。把两个唯一 item UUID 按对应 asset 顺序写入 multicamItemIds，把第一个写入 referenceItemId。若工具未返回 ID，只能按新增集合、两个不同资产 ID、轨道 ID、起始时间做唯一匹配；不唯一或两个 item 指向同一 asset 就停止。不要写入任何令牌或 URL 查询参数。"
```

Then run the E2E script. It consumes all three required fields, checks equal array lengths, and refuses to guess timeline items or accept duplicate assets:

```bash
HERMES_HOME="/tmp/hermes-chatcut-secure-e2e/hermes-home" ./venv/bin/python "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/run_multicam_e2e.py" \
  --verification "/tmp/hermes-chatcut-secure-e2e/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/verification.md"
```

Completion output must be exactly `PASS multicam distinct_assets=true editor_connected=true durable_readback=true`; exit `0`. No suitable same-take angle pair, duplicate source/asset mapping, `UPSTREAM_MULTICAM_UNAVAILABLE`, or an editor connection failure leaves multicam and overall parity `PARTIAL`; no local offset algorithm or duplicated media is substituted.

- [ ] **Step 5: Audit licensing and distribution boundaries**

For every installed specialist skill and executable dependency, record source, version, license, whether content was copied or clean-room authored, and required notices. The installed Codex helper/skills remain reference-only unless a compatible license grant is documented. System ffmpeg is not bundled. Fail the audit if Hermes requires a GPL or license-unclear helper as the primary import route.

- [ ] **Step 6: Execute the parity audit and publish an honest verdict**

For non-costing mutations, run representative create/mutate/read-back tests. For paid generation/export, use schema/availability proof unless the user separately authorizes spend. Give every row `PASS`, `PARTIAL`, `BLOCKED`, or `UNTESTED`, with evidence and the next concrete adapter/test. The matrix must map the verified 53-tool Codex surface and all 14 skill groups.

Implement `workspace/chatcut-smoke-test/validate_parity_matrix.py` to require 53 unique Codex tool rows, 53 mapped Hermes tool/adapter rows, 14 unique skill rows, evidence for every row, and zero `PARTIAL`, `BLOCKED`, or `UNTESTED` statuses for a final pass. Run:

```bash
./venv/bin/python "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/validate_parity_matrix.py" \
  --matrix "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/parity-matrix.md" \
  --codex-tool-count 53 \
  --skill-count 14 \
  --require-resolved
```

Expected stdout: `PASS parity codex_tools=53 mapped=53 specialist_skills=14 unresolved=0`; exit `0`. Tool enumeration alone never qualifies.

- [ ] **Step 7: Run final regression and protected-state checks**

Run these commands from `/Users/ruoyu/Documents/diannao/hermes-agent` after the live secure import and multicam proof:

```bash
./venv/bin/python -m pytest -q "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/tests/test_secure_import.py"
./venv/bin/python -m pytest -q "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-image-generation/tests/test_fallback.py"
./venv/bin/python -m pytest -q "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-multicam-sync/tests/test_multicam_sync.py"
HERMES_HOME="/tmp/hermes-chatcut-secure-e2e/hermes-home" ./venv/bin/python "/tmp/hermes-chatcut-secure-e2e/hermes-home/profiles/editing-agent/skills/chatcut-editing/evals/run_routing_evals.py" --profile editing-agent --skills-root "/tmp/hermes-chatcut-secure-e2e/hermes-home/profiles/editing-agent/skills" --report "/tmp/hermes-chatcut-secure-e2e/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/routing-evals.json"
HERMES_HOME="/tmp/hermes-chatcut-secure-e2e/hermes-home" ./venv/bin/python -m hermes_cli.main -p editing-agent mcp test chatcut
./venv/bin/python "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/tests/scan_state_db.py" --db "/tmp/hermes-chatcut-secure-e2e/hermes-home/profiles/editing-agent/state.db" --report "/tmp/hermes-chatcut-secure-e2e/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/state-db-secret-scan.json" --require-zero
./venv/bin/python "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/select_multicam_sources.py" verify --selection "/tmp/hermes-chatcut-secure-e2e/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/multicam-sources.json" --require-confirmed
HERMES_HOME="/tmp/hermes-chatcut-secure-e2e/hermes-home" ./venv/bin/python "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/run_multicam_e2e.py" --verification "/tmp/hermes-chatcut-secure-e2e/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/verification.md"
./venv/bin/python "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/validate_parity_matrix.py" --matrix "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/parity-matrix.md" --codex-tool-count 53 --skill-count 14 --require-resolved
./venv/bin/python "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/tests/hash_protected_configs.py" verify --manifest "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/protected-config-hashes.json"
./venv/bin/python "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/tests/prepare_temp_profile.py" export-evidence --temp-root "/tmp/hermes-chatcut-secure-e2e" --destination "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test"
./venv/bin/python "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/tests/prepare_temp_profile.py" teardown --temp-root "/tmp/hermes-chatcut-secure-e2e"
git status --short
```

Required success lines are:

```text
3 passed
5 passed
PASS routing total=42 passed=42 failed=0
PASS state_db_scan total_findings=0 missing_sidecars_allowed=true
PASS multicam_source_selection files=2 distinct_hashes=true same_take=true distinct_angles=true
PASS multicam distinct_assets=true editor_connected=true durable_readback=true
PASS parity codex_tools=53 mapped=53 specialist_skills=14 unresolved=0
PASS protected_config_hashes action=verify changed=0 excluded_profile=editing-agent
PASS temp_profile_evidence_export files=4 secret_findings=0
PASS temp_profile_teardown removed=true
```

The secure-import pytest file must also end in `passed`, and the temporary-home `mcp test chatcut` must report a successful connection/tool discovery. `export-evidence` copies only the four allow-listed safe files and must run before teardown. `git status --short` must still show the pre-existing unrelated browser-pane changes and no new repository path. Any missing required line, changed protected hash, temporary-state secret finding, unresolved parity row, duplicate multicam file/hash/asset, item-to-asset mismatch, source hash mismatch, or attempt to scan the long-lived contaminated database keeps Task 12 incomplete. If source selection returns `PARTIAL`, do not run the `--require-resolved` parity validator as though success were possible; record overall `PARTIAL` and report the missing same-take angle source requirement.

At the first failure before teardown, stop and run:

```bash
./venv/bin/python "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/plugins/chatcut-secure-import/tests/prepare_temp_profile.py" quarantine --temp-root "/tmp/hermes-chatcut-secure-e2e"
```

Expected stdout begins `QUARANTINED temp_profile path_prefix=/tmp/hermes-chatcut-secure-e2e-quarantine/`. Do not export evidence from or delete that quarantine until the failure is diagnosed.
