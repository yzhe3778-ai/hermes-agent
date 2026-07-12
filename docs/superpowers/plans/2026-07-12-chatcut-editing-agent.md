# ChatCut Editing Agent Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Install and prove a profile-local ChatCut editing capability for Hermes Dev's `editing-agent` without modifying Hermes core or production `~/.hermes`.

**Architecture:** Add one self-contained skill under the isolated profile and one OAuth HTTP MCP entry in that profile's `config.yaml`. Validate discovery and authentication through Hermes' real profile-aware CLI, then perform a small project/media/timeline smoke test and record durable evidence.

**Tech Stack:** Hermes profile skills, YAML configuration, Hermes MCP OAuth 2.1 client, ChatCut remote MCP, Node.js media uploader/ChatCut CLI where required, pytest/shell assertions.

---

## File map

- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-editing/SKILL.md` — Hermes-specific ChatCut operating policy.
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-editing/scripts/preflight.sh` — non-secret dependency and configuration checks.
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/skills/chatcut-editing/evals/evals.json` — profile skill routing examples.
- Modify: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/config.yaml` — profile-scoped ChatCut OAuth MCP registration.
- Create: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/workspace/chatcut-smoke-test/verification.md` — live test evidence and exact project/editor identifiers.
- Modify: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/editing-agent/SOUL.md` — one narrow capability pointer and completion rules.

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

