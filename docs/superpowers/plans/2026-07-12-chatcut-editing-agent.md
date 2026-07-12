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
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-*/SKILL.md` — clean-room specialist guidance for the supported ChatCut domains.
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/parity-matrix.md` — Codex-to-Hermes capability evidence and limitations.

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
rg -n "codex|editor-boot-token|~/.hermes|TODO|TBD" "/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-editing"
```

Expected: only explicit prohibitions may mention Codex or boot tokens; no `TODO`, `TBD`, production-home dependency, or external Vault path.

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

### Task 6: Run the real editing-agent smoke test

**Files:**
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/verification.md`

- [ ] **Step 1: Select one small original video without mutating it**

Run:

```bash
find /Users/ruoyu/Downloads/视频测试牛肉面 -type f \( -iname '*.mov' -o -iname '*.mp4' \) -print0 |
  xargs -0 stat -f '%z %N' | sort -n | head -1
```

Expected: one `.MOV` or `.MP4` path is selected; `.LRF` files are excluded.

- [ ] **Step 2: Ask the real profile agent to execute the skill**

Run:

```bash
./venv/bin/python -m hermes_cli.main -p editing-agent chat -q \
  "使用 chatcut-editing 技能做冒烟测试：创建项目 Hermes-Editing-Agent-ChatCut-Smoke-2026-07-12，只导入指定的最小牛肉面原始视频，创建 1080x1920 时间线并把素材放入时间线。读回项目验证，返回干净编辑器链接，并把证据写入 workspace/chatcut-smoke-test/verification.md。不要导出，不要改动源文件。"
```

Expected: the agent calls ChatCut tools rather than claiming capability abstractly.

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

- [ ] **Step 1: Record the dependency and license basis before implementation**

Record in `plugin.yaml` and an adjacent README that the implementation is clean-room Python, requires Hermes' pinned `httpx`, and does not contain or require the installed Codex `upload-media.mjs`, `@chatcut/skill`, or bundled ffmpeg binaries. Query installed package metadata for the `httpx` license and record the exact version. Record `ffmpeg -version` configuration only if system ffmpeg is used. Do not copy upstream prose or source into the plugin.

- [ ] **Step 2: Define the model-facing schema**

Define `chatcut_secure_import` with required `projectId` and absolute `sourcePath`, plus bounded booleans/options for transcription and compatibility normalization. The schema must not accept `token`, `endpoint`, `url`, `headers`, or arbitrary request bodies. Test that additional properties are rejected.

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

- [ ] **Step 4: Add the state database canary test**

Run a minimal Hermes test session against a temporary `HERMES_HOME`, use a unique `CHATCUT_IMPORT_CANARY_<uuid>` token and signed URL, and finish the fake upload through the plugin. Scan `state.db`, `state.db-wal`, and `state.db-shm` as raw bytes without printing matched values. Assert that the canary, `Authorization: Bearer`, signature parameters, import endpoint, and raw secret-bearing response are absent.

- [ ] **Step 5: Prove the tests fail for the missing implementation**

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

Then ask the profile agent to call raw `import_media` and separately pass a synthetic signed URL to a harmless tool. Expected: both are blocked before dispatch, while a fake-backed `chatcut_secure_import` succeeds.

- [ ] **Step 4: Recheck profile isolation**

Run the default and `video-studio` tool/plugin lists. Expected: neither exposes `chatcut_secure_import`; production `$HOME/.hermes` hashes remain unchanged.

### Task 11: Repeat the live import/timeline proof with zero-secret evidence

**Files:**
- Modify: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/verification.md`

- [ ] **Step 1: Start a fresh isolated Hermes session**

Select the smallest non-`.LRF` MP4/MOV from `/Users/ruoyu/Downloads/视频测试牛肉面`, record its SHA-256, and start a new `editing-agent` session. Do not reuse the session that previously persisted an expired import credential.

- [ ] **Step 2: Import through the secure tool and mutate the timeline**

Have the real profile call `chatcut_secure_import`, create or reuse the named smoke project, create a 1080x1920 timeline, insert the returned `assetId`, and read the project back. Require `uploadState: complete`, `remoteReady: true`, a durable timeline item, and a clean `app.chatcut.io` editor URL with no token/query secret.

- [ ] **Step 3: Prove source integrity and state zero-secret**

Record identical source hashes before/after. With a local script that reports only pattern name and count, scan the new session's `state.db`, `state.db-wal`, and `state.db-shm` for bearer headers, signed-query keys, import endpoint fragments, raw `create_session` payload fields, and known expired-test canaries. Expected: zero findings. Do not print surrounding database bytes.

- [ ] **Step 4: Record exact live evidence**

Append session ID, project/timeline/asset IDs, safe import result, read-back summary, source hashes, editor URL, zero-secret scan counts, and plugin test command/result to `verification.md`. Mark the old direct-MCP import attempt as superseded and unsafe; do not delete its historical evidence.

### Task 12: Port specialist workflows and close the parity matrix

**Files:**
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-*/SKILL.md`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-*/evals/evals.json`
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/parity-matrix.md`

- [ ] **Step 1: Inventory both surfaces**

Export only names, descriptions, and JSON schemas for all discovered `mcp_chatcut_*` tools in Hermes and the installed Codex ChatCut manifest. Build a matrix keyed by capability, not host-prefixed name. Include project/timeline editing, media import/download, transcription/captions, talking-head cleanup, Motion Graphics, shaders, music, voice, image/video generation, export, progress tracking, verification, product help/forms, and multicam.

- [ ] **Step 2: Create clean-room specialist skills**

Write original Hermes guidance and routing evals for each capability group that needs more than the base skill. Use current Hermes MCP schemas as the executable contract and reference `chatcut_secure_import` for local assets. Do not copy Codex skill prose, helper source, or bundled binaries. Each skill records its permitted source basis and requires project read-back after mutation.

- [ ] **Step 3: Add and test image-generation fallback**

Prefer `mcp_chatcut_submit_image`. When it is missing or explicitly capability-unavailable, call the profile-configured `image_generate`, save the result in the isolated workspace, and pass it through `chatcut_secure_import`. Before any paid generation, disclose provider/model, size, count, and cost implications. A fallback is `PASS` only when the resulting ChatCut `assetId` is present in project read-back; otherwise record `PARTIAL` with the exact layer that failed.

- [ ] **Step 4: Test multicam and implement the narrow adapter if needed**

Open the clean smoke-project URL in the Hermes browser surface, place two same-take clips with shared audio, split any follower spanning a reference cut, and call discovered `mcp_chatcut_multicam_sync`. If the model-facing tool is absent but the vendor tool exists in the registry, register a profile-local `chatcut_multicam_sync` wrapper that uses `PluginContext.dispatch_tool()` and verifies the open project before/after. Never synthesize manual source offsets. Mark `PASS` only after durable positions and audio/lip-sync are verified in the open editor; otherwise keep `PARTIAL` and name the editor-local/vendor dependency.

- [ ] **Step 5: Audit licensing and distribution boundaries**

For every installed specialist skill and executable dependency, record source, version, license, whether content was copied or clean-room authored, and required notices. The installed Codex helper/skills remain reference-only unless a compatible license grant is documented. System ffmpeg is not bundled. Fail the audit if Hermes requires a GPL or license-unclear helper as the primary import route.

- [ ] **Step 6: Execute the parity audit and publish an honest verdict**

For non-costing mutations, run representative create/mutate/read-back tests. For paid generation/export, use schema/availability proof unless the user separately authorizes spend. Give every row `PASS`, `PARTIAL`, `BLOCKED`, or `UNTESTED`, with evidence and the next concrete adapter/test. Overall parity is `PASS` only when every Codex capability is `PASS` or has a user-approved equivalent whose differences are disclosed; tool enumeration alone never qualifies.

- [ ] **Step 7: Run final regression and protected-state checks**

Run the secure plugin tests, profile skill routing evals, ChatCut MCP test, secure one-file import, project read-back, state zero-secret scan, and source/profile isolation hashes again. Confirm repository status still preserves the unrelated browser-pane changes and no production `$HOME/.hermes` file changed.
