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

The integration has two profile-local parts:

1. A `chatcut-editing` skill containing the editing workflow, supported operations, local import guidance, verification rules, and Hermes-specific editor handoff.
2. A profile-scoped remote MCP registration for `https://api.chatcut.io/api/external-mcp/mcp`, authenticated through Hermes' supported OAuth path.

The skill is the operating policy. The remote MCP provides structured project and timeline operations. Local media import uses the smallest supported ChatCut upload or CLI route available in the Hermes runtime. The editor opens through Hermes' browser surface or a clean external URL; Codex-only boot-token and in-app-browser conventions are excluded.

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
5. Media test: import one small source from `/Users/ruoyu/Downloads/视频测试牛肉面` without modifying it.
6. Timeline test: create a 9:16 timeline, insert the media, and read the project back.
7. Handoff: verify the returned editor URL opens or is directly usable.

The final report must separate verified successes from unsupported or untested features. A passing test requires durable project state, not only a successful command exit.

## Out of scope

- Full 39-file production import.
- Completion of the existing 60-second Codex edit.
- Cloud or local final export.
- Changes to Hermes core, global MCP catalogs, or production Hermes profiles.
- Sharing ChatCut access with other Hermes agents.
