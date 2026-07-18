# Hermes Douyin Lead Acquisition Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `executing-plans` to implement this plan task-by-task. Keep the user's existing `apps/desktop/src/app/lead-agent/*` changes out of every commit.

**Goal:** Deliver a tested Douyin lead-acquisition workspace that uses MediaCrawler for read-only keyword/comment collection, Hermes Agent for explainable lead scoring and knowledge-grounded reply drafts, and the Hermes embedded browser for live monitoring plus one approval-gated, idempotent reply.

**Architecture:** A repository plugin owns a profile-aware SQLite business store, MediaCrawler and Desktop Browser adapters, domain services, and authenticated dashboard API. Shared TypeScript contracts isolate the Desktop page from transport details. Collection, intelligence, live monitoring, and external reply execution are separate stages; the Agent never receives a send tool, and every external reply is target-bound, approval-bound, idempotent, and independently verified.

**Tech Stack:** Python 3.11+, FastAPI, Pydantic, SQLite WAL, httpx, pytest, TypeScript, React, TanStack Query, Vitest, Electron `<webview>`, Hermes plugin/dashboard APIs.

**Approved design:** `docs/superpowers/specs/2026-07-18-douyin-lead-acquisition-design.md`

**Branch and preservation rule:** Implement on `SaaS1-2`. Before each commit run `git diff --cached --name-only`; the four pre-existing `apps/desktop/src/app/lead-agent/*` modifications and `.superpowers/brainstorm/*` files must never be staged.

---

## Batch A — Contracts, storage, and a read-only API

### Task 1: Define shared domain contracts

**Files:**

- Create: `apps/shared/src/douyin-lead/types.ts`
- Create: `apps/shared/src/douyin-lead/states.ts`
- Create: `apps/shared/src/douyin-lead/errors.ts`
- Create: `apps/shared/src/douyin-lead/client.ts`
- Create: `apps/shared/src/douyin-lead/index.ts`
- Modify: `apps/shared/src/index.ts`
- Create: `apps/shared/src/douyin-lead/contracts.test.ts`

- [ ] **Step 1: Write failing state-transition and type-guard tests**

Cover these exact rules:

```ts
expect(canTransitionCollectionJob('draft', 'queued')).toBe(true)
expect(canTransitionCollectionJob('completed', 'running')).toBe(false)
expect(canTransitionReplyAction('dispatched', 'approved')).toBe(false)
expect(isTerminalReplyAction('unknown')).toBe(true)
expect(isRetryableReplyAction('unknown')).toBe(false)
```

Run:

```bash
node_modules/.bin/vitest run --environment jsdom --root apps shared/src/douyin-lead/contracts.test.ts
```

Expected: FAIL because the module does not exist.

- [ ] **Step 2: Implement stable union types and state helpers**

Use these public unions:

```ts
export type CollectionJobStatus =
  | 'draft' | 'queued' | 'running' | 'paused'
  | 'completed' | 'failed' | 'cancelled'

export type ReplyActionStatus =
  | 'pending_approval' | 'approved' | 'target_verified'
  | 'dispatched' | 'verified' | 'verification_failed' | 'unknown'
```

Define `DouyinLeadClient` with health/config/jobs/leads/live/reply methods. Every list method accepts an explicit pagination object and returns `{ items, nextCursor }`.

- [ ] **Step 3: Add stable error codes**

Include at least:

```text
COLLECTOR_UNAVAILABLE
LICENSE_NOT_AUTHORIZED
INVALID_STATE_TRANSITION
TARGET_CHANGED
APPROVAL_EXPIRED
ACTION_ALREADY_DISPATCHED
VERIFICATION_UNKNOWN
```

- [ ] **Step 4: Export through `@hermes/shared` and run checks**

Run:

```bash
npm run --workspace @hermes/shared typecheck
node_modules/.bin/vitest run --environment jsdom --root apps shared/src/douyin-lead/contracts.test.ts
```

Expected: typecheck passes and contract tests pass.

- [ ] **Step 5: Commit only shared contracts**

```bash
git add apps/shared/src/douyin-lead apps/shared/src/index.ts
git commit -m "feat(douyin-lead): add shared domain contracts"
```

### Task 2: Create the plugin package and profile-aware configuration

**Files:**

- Create: `plugins/douyin_lead/plugin.yaml`
- Create: `plugins/douyin_lead/__init__.py`
- Create: `plugins/douyin_lead/config.py`
- Create: `plugins/douyin_lead/domain/__init__.py`
- Create: `plugins/douyin_lead/storage/__init__.py`
- Create: `plugins/douyin_lead/adapters/__init__.py`
- Create: `plugins/douyin_lead/tests/test_config.py`

- [ ] **Step 1: Write failing path-isolation tests**

Use `monkeypatch.setenv("HERMES_HOME", str(tmp_path / "hermes-home"))` and assert:

```python
paths.database == hermes_home / "douyin-lead" / "douyin_lead.db"
paths.raw_root == hermes_home / "douyin-lead" / "raw"
paths.exports_root == hermes_home / "douyin-lead" / "exports"
```

Also assert no resolved path starts with the real `Path.home() / ".hermes"`.

Run:

```bash
scripts/run_tests.sh plugins/douyin_lead/tests/test_config.py
```

Expected: FAIL because `config.py` does not exist.

- [ ] **Step 2: Implement config without secrets**

`DouyinLeadConfig` contains:

```python
collector_base_url: str | None
collector_checkout: Path | None
collector_data_dir: Path | None
commercial_use_authorized: bool = False
commercial_authorization_ref: str | None
operator_profile_id: str = "douyin-operator"
agent_profile_id: str = "douyin-lead-agent"
```

Reject non-loopback plain HTTP collector URLs. Do not accept Cookie, bearer-token, password, or raw CDP endpoint fields.

- [ ] **Step 3: Register only safe read tools in `__init__.py`**

The initial plugin may expose `douyin_lead_health`, `douyin_lead_list_jobs`, and `douyin_lead_list_leads`. Do not register any send/reply tool.

- [ ] **Step 4: Run test and plugin discovery smoke check**

Run:

```bash
scripts/run_tests.sh plugins/douyin_lead/tests/test_config.py
.venv/bin/python - <<'PY'
from hermes_cli.plugins import discover_plugins
discover_plugins()
print("PLUGIN_DISCOVERY_OK")
PY
```

Expected: test passes and output includes `PLUGIN_DISCOVERY_OK`.

- [ ] **Step 5: Commit plugin skeleton**

```bash
git add plugins/douyin_lead
git commit -m "feat(douyin-lead): add isolated plugin skeleton"
```

### Task 3: Add SQLite migrations and repositories

**Files:**

- Create: `plugins/douyin_lead/storage/migrations.py`
- Create: `plugins/douyin_lead/storage/database.py`
- Create: `plugins/douyin_lead/storage/repositories.py`
- Create: `plugins/douyin_lead/domain/models.py`
- Create: `plugins/douyin_lead/domain/state_machine.py`
- Create: `plugins/douyin_lead/tests/test_database.py`
- Create: `plugins/douyin_lead/tests/test_repositories.py`

- [ ] **Step 1: Write failing migration tests**

Assert a fresh DB enables `journal_mode=wal`, `foreign_keys=1`, records migration version `1`, and creates exactly the tables in the approved design plus `schema_migrations`.

- [ ] **Step 2: Write failing uniqueness and append-only tests**

Cover:

- duplicate `platform_comment_id` does not create a second comment;
- duplicate fallback `canonical_hash` does not create a second comment;
- duplicate `live_events.event_key` does not create a second event;
- duplicate `reply_actions.idempotency_key` is rejected;
- audit events have insert/list methods and no update/delete repository methods.

Run:

```bash
scripts/run_tests.sh plugins/douyin_lead/tests/test_database.py plugins/douyin_lead/tests/test_repositories.py
```

Expected: FAIL because storage is absent.

- [ ] **Step 3: Implement connection and transaction boundaries**

Every write uses a context-managed transaction. Set `busy_timeout`, `foreign_keys=ON`, and WAL on connection initialization. Store timestamps as UTC ISO-8601 strings.

- [ ] **Step 4: Implement state transitions in the repository layer**

Use compare-and-set SQL:

```sql
UPDATE collection_jobs
SET status = ?, updated_at = ?
WHERE id = ? AND status = ?
```

Zero updated rows returns `INVALID_STATE_TRANSITION`; never silently overwrite a concurrent status.

- [ ] **Step 5: Run focused tests and commit**

```bash
scripts/run_tests.sh plugins/douyin_lead/tests/test_database.py plugins/douyin_lead/tests/test_repositories.py
git add plugins/douyin_lead/storage plugins/douyin_lead/domain plugins/douyin_lead/tests
git commit -m "feat(douyin-lead): add business store and repositories"
```

### Task 4: Add the authenticated dashboard API

**Files:**

- Create: `plugins/douyin_lead/dashboard/manifest.json`
- Create: `plugins/douyin_lead/dashboard/plugin_api.py`
- Create: `plugins/douyin_lead/domain/service.py`
- Create: `plugins/douyin_lead/tests/test_plugin_api.py`
- Modify: `pyproject.toml` only if package-data discovery requires it
- Modify: `uv.lock` only if `pyproject.toml` changes

- [ ] **Step 1: Build a bare-FastAPI failing test harness**

Dynamically import `plugin_api.py`, mount it at `/api/plugins/douyin-lead`, set an isolated `HERMES_HOME`, and assert:

```text
GET  /health                 -> 200
POST /jobs                  -> 201
GET  /jobs                  -> created job
GET  /jobs/{id}             -> exact job
POST /jobs/{id}/start       -> draft to queued
POST /jobs/{id}/cancel      -> queued to cancelled
```

Invalid state transitions return HTTP 409 with a stable `code`.

- [ ] **Step 2: Implement Pydantic request/response models**

Reject unknown fields. Enforce keyword count, per-item comment limit, total item limit, and maximum string lengths at the boundary.

- [ ] **Step 3: Derive workspace scope server-side**

V1 local mode uses the fixed authenticated local workspace key `local-default`; keep scope resolution behind `resolve_workspace_id(request)` so multi-tenant auth can replace it. Ignore/reject body-supplied `workspace_id`.

- [ ] **Step 4: Add health readiness without secret leakage**

Return booleans and messages for database, collector, agent profile, operator browser, knowledge base, runner, and license. Do not return absolute Cookie paths, tokens, raw CDP endpoints, or browser partition storage paths.

- [ ] **Step 5: Verify plugin mounting and commit**

Run:

```bash
scripts/run_tests.sh plugins/douyin_lead/tests/test_plugin_api.py
scripts/run_tests.sh tests/test_project_metadata.py -k dashboard_plugin
```

Expected: all selected tests pass.

```bash
git add plugins/douyin_lead/dashboard plugins/douyin_lead/domain plugins/douyin_lead/tests
git commit -m "feat(douyin-lead): expose read-only plugin API"
```

## Batch B — MediaCrawler collection and ingestion

### Task 5: Define collector adapters and a deterministic fake

**Files:**

- Create: `plugins/douyin_lead/adapters/collector.py`
- Create: `plugins/douyin_lead/adapters/fake_collector.py`
- Create: `plugins/douyin_lead/tests/fixtures/mediacrawler/douyin-search.jsonl`
- Create: `plugins/douyin_lead/tests/test_collector_contract.py`

- [ ] **Step 1: Write contract tests against `FakeCollectorAdapter`**

The fake must implement `health/start/status/logs/stop/iter_records`. It receives no browser credentials and reads only the fixture path passed by the test.

- [ ] **Step 2: Define normalized raw records**

Use explicit dataclasses/Pydantic models for `RawContentItem` and `RawComment`; preserve unknown upstream fields only in a bounded `source_metadata` dict.

- [ ] **Step 3: Test stop and cursor behavior**

Assert log cursors are monotonic and a stopped run cannot emit new records.

- [ ] **Step 4: Run and commit**

```bash
scripts/run_tests.sh plugins/douyin_lead/tests/test_collector_contract.py
git add plugins/douyin_lead/adapters plugins/douyin_lead/tests
git commit -m "feat(douyin-lead): define collector adapter contract"
```

### Task 6: Implement the MediaCrawler HTTP adapter

**Files:**

- Create: `plugins/douyin_lead/adapters/mediacrawler.py`
- Create: `plugins/douyin_lead/tests/test_mediacrawler_adapter.py`
- Create: `plugins/douyin_lead/THIRD_PARTY.md`

- [ ] **Step 1: Pin the upstream protocol from primary source**

Record the inspected MediaCrawler commit SHA, official repository URL, API paths, expected request/response fields, and `NON-COMMERCIAL LEARNING LICENSE 1.1` in `THIRD_PARTY.md`. Do not vendor source code.

- [ ] **Step 2: Write mocked-httpx tests**

Cover `/crawler/start`, `/crawler/status`, `/crawler/logs`, `/crawler/stop`, connection refusal, malformed JSON, timeout, unknown run, and redaction of query strings/headers in errors.

- [ ] **Step 3: Implement bounded HTTP calls**

Use Hermes' existing `httpx` dependency, explicit connect/read/write timeouts, redirects disabled, and an allow-list of loopback or configured HTTPS origins. Never log request headers or upstream raw responses.

- [ ] **Step 4: Enforce license mode**

When `commercial_use_authorized=false`, allow explicit `poc=true` jobs only and cap them at 3 works and 20 comments per work. Reject scheduled/batch mode with `LICENSE_NOT_AUTHORIZED`.

- [ ] **Step 5: Run and commit**

```bash
scripts/run_tests.sh plugins/douyin_lead/tests/test_mediacrawler_adapter.py
git add plugins/douyin_lead/adapters plugins/douyin_lead/tests plugins/douyin_lead/THIRD_PARTY.md
git commit -m "feat(douyin-lead): integrate MediaCrawler sidecar"
```

### Task 7: Normalize, persist, and deduplicate collector output

**Files:**

- Create: `plugins/douyin_lead/domain/normalization.py`
- Create: `plugins/douyin_lead/domain/ingestion.py`
- Create: `plugins/douyin_lead/storage/raw_evidence.py`
- Create: `plugins/douyin_lead/tests/test_ingestion.py`

- [ ] **Step 1: Write failing canonicalization tests**

Cover whitespace normalization without changing Chinese semantics, stable IDs, fallback hash, malformed records, missing text, duplicate IDs, duplicate hash, and same text from different authors.

- [ ] **Step 2: Write the raw evidence first**

Append each accepted upstream record as one JSON object per line under `$HERMES_HOME/douyin-lead/raw/<job_id>/`. Filenames are generated by the service, never from upstream input. Use mode `0600` where supported.

- [ ] **Step 3: Store `raw_ref`, normalized record, counters, and cursor atomically**

If a crash occurs after raw append but before DB commit, replay must converge through uniqueness constraints. Never delete raw evidence during cancellation.

- [ ] **Step 4: Verify idempotent replay**

In the same test, ingest the fixture twice and assert identical content/comment counts while the second run reports duplicates.

- [ ] **Step 5: Run and commit**

```bash
scripts/run_tests.sh plugins/douyin_lead/tests/test_ingestion.py
git add plugins/douyin_lead/domain plugins/douyin_lead/storage plugins/douyin_lead/tests
git commit -m "feat(douyin-lead): add idempotent comment ingestion"
```

### Task 8: Orchestrate collection jobs

**Files:**

- Create: `plugins/douyin_lead/domain/collection_runner.py`
- Modify: `plugins/douyin_lead/domain/service.py`
- Modify: `plugins/douyin_lead/dashboard/plugin_api.py`
- Create: `plugins/douyin_lead/tests/test_collection_runner.py`

- [ ] **Step 1: Write lifecycle tests with the fake adapter**

Assert `queued -> running -> completed`, pause/stop behavior, failure preservation, log cursor progression, and one active external run per local job.

- [ ] **Step 2: Implement a lease and recovery check**

Store `external_run_id`, heartbeat, and lease expiry. On process restart, reconcile `running` jobs with upstream status; never blindly start a second upstream run.

- [ ] **Step 3: Wire start/pause/cancel/events endpoints**

API commands return quickly with the persisted local state. Background work writes append-only events that the UI polls in V1.

- [ ] **Step 4: Run and commit**

```bash
scripts/run_tests.sh plugins/douyin_lead/tests/test_collection_runner.py plugins/douyin_lead/tests/test_plugin_api.py
git add plugins/douyin_lead
git commit -m "feat(douyin-lead): orchestrate collection jobs"
```

## Batch C — Desktop workspace and intelligence

### Task 9: Add the Desktop API adapter

**Files:**

- Create: `apps/desktop/src/app/douyin-lead-agent/client.ts`
- Create: `apps/desktop/src/app/douyin-lead-agent/client.test.ts`

- [ ] **Step 1: Write a failing adapter contract test**

Stub `window.hermesDesktop.api`, call each implemented method, and assert paths begin with `/api/plugins/douyin-lead/`. Assert no request contains a literal `127.0.0.1` or collector URL.

- [ ] **Step 2: Implement `DesktopDouyinLeadClient`**

Use only:

```ts
window.hermesDesktop.api<T>({ path, method, body })
```

Normalize backend errors into `DouyinLeadApiError { code, status, message }`.

- [ ] **Step 3: Run and commit**

```bash
cd apps/desktop
npx vitest run --environment jsdom src/app/douyin-lead-agent/client.test.ts
git add src/app/douyin-lead-agent/client.ts src/app/douyin-lead-agent/client.test.ts
git commit -m "feat(douyin-lead): add desktop API adapter"
```

### Task 10: Add the isolated Agent profile template

**Files:**

- Create: `apps/desktop/src/app/douyin-lead-agent/profile.ts`
- Create: `apps/desktop/src/app/douyin-lead-agent/profile.test.ts`

- [ ] **Step 1: Write profile tests**

Assert profile ID `douyin-lead-agent`, clone-once behavior, Chinese metadata, and SOUL rules that prohibit direct sending, CAPTCHA bypass, ungrounded claims, and default off-platform diversion.

- [ ] **Step 2: Implement `ensureDouyinLeadProfile`**

Use the same public profile APIs as `lead-agent/profile.ts`; do not edit that existing file.

- [ ] **Step 3: Run and commit**

```bash
cd apps/desktop
npx vitest run --environment jsdom src/app/douyin-lead-agent/profile.test.ts
git add src/app/douyin-lead-agent/profile.ts src/app/douyin-lead-agent/profile.test.ts
git commit -m "feat(douyin-lead): add analysis agent profile"
```

### Task 11: Add the independent route and readiness page

**Files:**

- Modify: `apps/desktop/src/app/routes.ts`
- Modify: `apps/desktop/src/app/types.ts`
- Modify: `apps/desktop/src/app/desktop-controller.tsx`
- Modify: `apps/desktop/src/app/chat/sidebar/index.tsx`
- Create: `apps/desktop/src/app/routes.test.ts`
- Create: `apps/desktop/src/app/douyin-lead-agent/index.tsx`
- Create: `apps/desktop/src/app/douyin-lead-agent/readiness-panel.tsx`
- Create: `apps/desktop/src/app/douyin-lead-agent/index.test.tsx`

- [ ] **Step 1: Add failing route tests**

Assert `/douyin-lead-agent` maps to the distinct `douyin-lead-agent` view and is reserved from session ID parsing.

- [ ] **Step 2: Add failing readiness UI test**

Mock health with collector unavailable, operator logged out, knowledge ready, and license POC-only. Assert all four states render and no start API is called on mount.

- [ ] **Step 3: Wire route, lazy view, and sidebar item**

Use label “抖音获客” and a distinct icon. Add active-state handling. Do not replace or rename existing “企业获客”.

- [ ] **Step 4: Implement the page shell**

Render title, license banner, readiness cards, empty jobs/leads/live/reply sections, refresh, and “打开 Agent” action. Opening the page remains read-only.

- [ ] **Step 5: Run and commit**

```bash
cd apps/desktop
npx vitest run --environment jsdom src/app/routes.test.ts src/app/douyin-lead-agent/index.test.tsx
npm run typecheck
git add src/app/routes.ts src/app/types.ts src/app/desktop-controller.tsx src/app/chat/sidebar/index.tsx src/app/routes.test.ts src/app/douyin-lead-agent
git commit -m "feat(douyin-lead): add desktop workspace route"
```

### Task 12: Implement task creation, job progress, and lead evidence UI

**Files:**

- Create: `apps/desktop/src/app/douyin-lead-agent/task-builder.tsx`
- Create: `apps/desktop/src/app/douyin-lead-agent/jobs-table.tsx`
- Create: `apps/desktop/src/app/douyin-lead-agent/lead-table.tsx`
- Create: `apps/desktop/src/app/douyin-lead-agent/task-builder.test.tsx`
- Create: `apps/desktop/src/app/douyin-lead-agent/lead-table.test.tsx`
- Modify: `apps/desktop/src/app/douyin-lead-agent/index.tsx`

- [ ] **Step 1: Test POC limits and validation**

When unlicensed, the form caps works at 3 and comments per work at 20, marks the job `poc=true`, and does not offer scheduled mode. Empty keywords and duplicate normalized keywords are rejected client-side.

- [ ] **Step 2: Test evidence rendering**

Assert a lead row shows source comment, work URL, author display label, intent score, rationale, risk labels, and collection time. Raw local paths are never rendered.

- [ ] **Step 3: Implement TanStack Query hooks and mutations**

Invalidate health/jobs/leads keys after mutations. Disable double-submit while a mutation is pending. Status text must distinguish collection complete from lead scoring complete.

- [ ] **Step 4: Run and commit**

```bash
cd apps/desktop
npx vitest run --environment jsdom src/app/douyin-lead-agent/task-builder.test.tsx src/app/douyin-lead-agent/lead-table.test.tsx src/app/douyin-lead-agent/index.test.tsx
npm run typecheck
git add src/app/douyin-lead-agent
git commit -m "feat(douyin-lead): add collection and lead workspace UI"
```

### Task 13: Add deterministic lead scoring and knowledge-grounded drafts

**Files:**

- Create: `plugins/douyin_lead/domain/scoring.py`
- Create: `plugins/douyin_lead/domain/knowledge.py`
- Create: `plugins/douyin_lead/domain/drafts.py`
- Create: `plugins/douyin_lead/tools/read_tools.py`
- Create: `plugins/douyin_lead/skills/douyin-lead-analysis/SKILL.md`
- Modify: `plugins/douyin_lead/__init__.py`
- Modify: `plugins/douyin_lead/dashboard/plugin_api.py`
- Create: `plugins/douyin_lead/tests/test_scoring.py`
- Create: `plugins/douyin_lead/tests/test_drafts.py`

- [ ] **Step 1: Test schema validation before model integration**

Reject out-of-range scores, unknown labels, missing rationale, missing knowledge refs for factual claims, and drafts containing configured prohibited phrases.

- [ ] **Step 2: Implement a model-independent service boundary**

`LeadIntelligenceAdapter.analyze(input) -> LeadAnalysis` allows a fake in tests and a profile-backed Agent adapter in runtime. The adapter receives selected normalized evidence and bounded knowledge snippets, never browser cookies or full state DB.

- [ ] **Step 3: Persist knowledge snapshot refs and draft hash**

Saving a draft records model/provider reference, knowledge item IDs and versions, text SHA-256, policy findings, and `needs_review` status.

- [ ] **Step 4: Keep tools read-only**

Register tools for reading jobs/leads/evidence and submitting a typed analysis result to local storage. Do not register `reply`, `send`, `click`, or `press` under this plugin.

- [ ] **Step 5: Run and commit**

```bash
scripts/run_tests.sh plugins/douyin_lead/tests/test_scoring.py plugins/douyin_lead/tests/test_drafts.py
git add plugins/douyin_lead
git commit -m "feat(douyin-lead): add grounded lead intelligence"
```

### Task 14: Add reply draft review UI without execution

**Files:**

- Create: `apps/desktop/src/app/douyin-lead-agent/reply-review.tsx`
- Create: `apps/desktop/src/app/douyin-lead-agent/reply-review.test.tsx`
- Modify: `apps/desktop/src/app/douyin-lead-agent/index.tsx`

- [ ] **Step 1: Test the semantic distinctions**

Assert generated, needs-review, approved, rejected, dispatched, and verified labels are distinct. Generated drafts must not show an enabled send button.

- [ ] **Step 2: Render evidence and knowledge refs**

Show original comment, work URL, context, rationale, knowledge refs, policy warnings, editable draft, and hash-changing “new revision” behavior.

- [ ] **Step 3: Add approve/reject only**

Approval of draft content does not execute a browser action. External action approval is a later separate step.

- [ ] **Step 4: Run and commit**

```bash
cd apps/desktop
npx vitest run --environment jsdom src/app/douyin-lead-agent/reply-review.test.tsx
npm run typecheck
git add src/app/douyin-lead-agent
git commit -m "feat(douyin-lead): add reply draft review"
```

## Batch D — Browser safety and live monitoring

### Task 15: Harden every persistent browser guest session

**Files:**

- Create: `apps/desktop/electron/browser-session-policy.cjs`
- Create: `apps/desktop/electron/browser-session-policy.test.cjs`
- Modify: `apps/desktop/electron/main.cjs`
- Modify: `apps/desktop/electron/hardening.cjs`
- Modify: `apps/desktop/electron/hardening.test.cjs`

- [ ] **Step 1: Write failing permission-policy tests**

For `persist:hermes-browser*`, assert camera, microphone, geolocation, notifications, clipboard-read, display-capture, HID, USB, serial, Bluetooth, MIDI, and idle-detection are denied by default.

- [ ] **Step 2: Write failing `will-attach-webview` tests**

Assert the handler forces sandbox/context isolation/no Node, removes unknown preload, rejects non-Hermes partitions and `allowpopups`, and permits only `http`, `https`, and `about:blank` navigation.

- [ ] **Step 3: Implement one installer used for default and custom sessions**

Track configured session objects with a `WeakSet` so repeated calls are idempotent. Do not grant special device permissions to Douyin.

- [ ] **Step 4: Run and commit**

```bash
cd apps/desktop
node --test electron/browser-session-policy.test.cjs electron/hardening.test.cjs
git add electron/browser-session-policy.cjs electron/browser-session-policy.test.cjs electron/main.cjs electron/hardening.cjs electron/hardening.test.cjs
git commit -m "fix(browser): harden persistent guest sessions"
```

### Task 16: Fix browser target binding and idempotent result handling

**Files:**

- Modify: `apps/desktop/src/app/session/hooks/use-preview-routing.ts`
- Modify: `apps/desktop/src/app/session/hooks/use-preview-routing.test.tsx`
- Modify: `apps/desktop/src/app/chat/right-rail/browser-pane.tsx`
- Modify: `apps/desktop/src/app/chat/right-rail/browser-pane.test.tsx`
- Modify: `tools/desktop_browser_tool.py`
- Modify: `tools/desktop_browser_safety.py`
- Modify: `tests/tools/test_desktop_browser_tool.py`
- Modify: `tests/tools/test_desktop_browser_safety.py`

- [ ] **Step 1: Add a failing `hermesRef` routing test**

Assert a valid Desktop browser action preserves `hermesRef`, current URL, snapshot version, element fingerprint, and action ID through renderer routing. Reject unknown extra fields rather than dropping target identity silently.

- [ ] **Step 2: Add failing dispatched-vs-snapshot tests**

Simulate a successful Enter/click followed by snapshot timeout. The result must retain `dispatched=true`, move to verification-required, and never cause a second press on retry.

- [ ] **Step 3: Bind Enter/Return to a verified input target**

`browser_press` with Enter/Return requires target ref/fingerprint/current URL/current snapshot. Non-submitting navigation keys keep their existing lower-risk behavior.

- [ ] **Step 4: Make upload a separate approval action**

Classify file selection/upload independently from `type`, include domain/file name/size/MIME in approval, and keep full local path out of model-visible approval text.

- [ ] **Step 5: Run all affected regressions and commit**

```bash
cd apps/desktop
npx vitest run --environment jsdom src/app/session/hooks/use-preview-routing.test.tsx src/app/chat/right-rail/browser-pane.test.tsx
cd ../..
scripts/run_tests.sh tests/tools/test_desktop_browser_tool.py tests/tools/test_desktop_browser_safety.py
git add apps/desktop/src/app/session/hooks/use-preview-routing.ts apps/desktop/src/app/session/hooks/use-preview-routing.test.tsx apps/desktop/src/app/chat/right-rail/browser-pane.tsx apps/desktop/src/app/chat/right-rail/browser-pane.test.tsx tools/desktop_browser_tool.py tools/desktop_browser_safety.py tests/tools/test_desktop_browser_tool.py tests/tools/test_desktop_browser_safety.py
git commit -m "fix(browser): bind write actions to verified targets"
```

### Task 17: Extract the Douyin site adapter and deduplicate scripts

**Files:**

- Create: `apps/desktop/src/app/chat/right-rail/site-adapters/douyin/types.ts`
- Create: `apps/desktop/src/app/chat/right-rail/site-adapters/douyin/snapshot.ts`
- Create: `apps/desktop/src/app/chat/right-rail/site-adapters/douyin/live-events.ts`
- Create: `apps/desktop/src/app/chat/right-rail/site-adapters/douyin/reply-target.ts`
- Create: `apps/desktop/src/app/chat/right-rail/site-adapters/douyin/fixtures/live-room.html`
- Create: `apps/desktop/src/app/chat/right-rail/site-adapters/douyin/live-events.test.ts`
- Create: `apps/desktop/src/app/chat/right-rail/site-adapters/douyin/reply-target.test.ts`
- Modify: `apps/desktop/src/app/chat/right-rail/browser-pane.tsx`
- Modify: `apps/desktop/src/app/chat/right-rail/browser-pane-scripts.ts`

- [ ] **Step 1: Lock existing behavior with fixtures**

Test comment, enter, follow, gift, system, duplicate mutation, page navigation, and missing stable ID cases. Reply target tests cover changed author/text and ambiguous matches.

- [ ] **Step 2: Move script generation to one source of truth**

`browser-pane.tsx` imports script builders; it must not retain a second literal copy. Add a regression that generated script contains the expected adapter version marker.

- [ ] **Step 3: Add stable event keys**

Prefer platform IDs; fallback to room + type + author stable ID + normalized text + bounded time bucket. Treat gift/payment events as non-replyable.

- [ ] **Step 4: Run and commit**

```bash
cd apps/desktop
npx vitest run --environment jsdom src/app/chat/right-rail/site-adapters/douyin/*.test.ts src/app/chat/right-rail/browser-pane.test.tsx
npm run typecheck
git add src/app/chat/right-rail/site-adapters/douyin src/app/chat/right-rail/browser-pane.tsx src/app/chat/right-rail/browser-pane-scripts.ts
git commit -m "refactor(browser): extract douyin site adapter"
```

### Task 18: Add read-only live session storage, API, and UI

**Files:**

- Create: `plugins/douyin_lead/adapters/desktop_browser.py`
- Create: `plugins/douyin_lead/domain/live_monitor.py`
- Modify: `plugins/douyin_lead/dashboard/plugin_api.py`
- Create: `plugins/douyin_lead/tests/test_live_monitor.py`
- Create: `apps/desktop/src/app/douyin-lead-agent/live-monitor.tsx`
- Create: `apps/desktop/src/app/douyin-lead-agent/live-monitor.test.tsx`
- Modify: `apps/desktop/src/app/douyin-lead-agent/index.tsx`

- [ ] **Step 1: Test callback-only Desktop browser boundary**

The Python adapter requires an active Desktop session callback and rejects headless/remote fallback for authenticated Douyin live monitoring. It may request navigation, snapshot, and watch events only; no write action is exposed.

- [ ] **Step 2: Test event persistence and dedupe**

Replay the same batch twice, reconnect, and navigate away. Assert one event per key and stopped session state after page mismatch.

- [ ] **Step 3: Implement live API and UI**

Start requires an HTTPS Douyin live-room URL and an attached operator browser. UI shows connection, last event, duplicates dropped, matched keywords, and stop control.

- [ ] **Step 4: Run and commit**

```bash
scripts/run_tests.sh plugins/douyin_lead/tests/test_live_monitor.py
cd apps/desktop
npx vitest run --environment jsdom src/app/douyin-lead-agent/live-monitor.test.tsx
npm run typecheck
git add ../../plugins/douyin_lead src/app/douyin-lead-agent
git commit -m "feat(douyin-lead): add read-only live monitoring"
```

## Batch E — Approval-gated reply and end-to-end proof

### Task 19: Implement approval-bound reply actions in the domain

**Files:**

- Create: `plugins/douyin_lead/domain/approvals.py`
- Create: `plugins/douyin_lead/domain/reply_actions.py`
- Modify: `plugins/douyin_lead/storage/repositories.py`
- Modify: `plugins/douyin_lead/dashboard/plugin_api.py`
- Create: `plugins/douyin_lead/tests/test_reply_actions.py`
- Create: `plugins/douyin_lead/tests/test_reply_action_api.py`

- [ ] **Step 1: Write exhaustive failing state tests**

Cover missing approval, expired approval, wrong task/run, changed URL, changed comment fingerprint, changed reply hash, duplicate action ID, concurrent execute calls, dispatched-but-unverified retry, and successful independent verify.

- [ ] **Step 2: Implement target fingerprint and idempotency key**

Canonical input includes task/run/action IDs, normalized target URL, comment ID or fallback fingerprint, author ID, comment text digest, reply digest, and expiry. Hash with SHA-256 and compare constant-time where applicable.

- [ ] **Step 3: Split dispatch from verification**

Persist `dispatched` in the same protected sequence as handing the one-shot command to Desktop. Every subsequent call checks state first; `dispatched` can only call verify.

- [ ] **Step 4: Append audit events for every decision**

Record actor, action, target digest, result, error code, and timestamps. Redact comment/reply bodies from generic logs; authorized detail API may read the stored business object.

- [ ] **Step 5: Run and commit**

```bash
scripts/run_tests.sh plugins/douyin_lead/tests/test_reply_actions.py plugins/douyin_lead/tests/test_reply_action_api.py
git add plugins/douyin_lead
git commit -m "feat(douyin-lead): add approved idempotent reply actions"
```

### Task 20: Connect reply execution to the verified Desktop webview

**Files:**

- Modify: `plugins/douyin_lead/adapters/desktop_browser.py`
- Modify: `apps/desktop/src/app/chat/right-rail/site-adapters/douyin/reply-target.ts`
- Modify: `apps/desktop/src/app/chat/right-rail/browser-pane.tsx`
- Create: `plugins/douyin_lead/tests/test_desktop_reply_adapter.py`
- Modify: `apps/desktop/src/app/chat/right-rail/site-adapters/douyin/reply-target.test.ts`

- [ ] **Step 1: Test exact one-shot ordering**

Expected order:

```text
fresh snapshot
-> target resolve
-> target verify
-> input set
-> input read-back
-> dispatch marker
-> one send action
-> verification snapshots
```

Failure before dispatch sends zero actions. Failure after dispatch sends exactly one and returns `unknown` or `verification_failed`.

- [ ] **Step 2: Implement the one-shot renderer operation**

Keep target resolution and DOM mutation in the same webview. Return structured fields `targetVerified`, `inputVerified`, `dispatched`, `verification`, `finalUrl`, and `snapshotVersion`.

- [ ] **Step 3: Prohibit CAPTCHA/login/risk continuation**

Detect page classes for login wall, CAPTCHA, account restriction, rate limit, and unsupported layout. Stop with stable errors before mutation.

- [ ] **Step 4: Run and commit**

```bash
scripts/run_tests.sh plugins/douyin_lead/tests/test_desktop_reply_adapter.py
cd apps/desktop
npx vitest run --environment jsdom src/app/chat/right-rail/site-adapters/douyin/reply-target.test.ts src/app/chat/right-rail/browser-pane.test.tsx
git add ../../plugins/douyin_lead src/app/chat/right-rail/site-adapters/douyin/reply-target.ts src/app/chat/right-rail/site-adapters/douyin/reply-target.test.ts src/app/chat/right-rail/browser-pane.tsx
git commit -m "feat(douyin-lead): execute one verified browser reply"
```

### Task 21: Finish the reply queue UI

**Files:**

- Modify: `apps/desktop/src/app/douyin-lead-agent/reply-review.tsx`
- Modify: `apps/desktop/src/app/douyin-lead-agent/reply-review.test.tsx`
- Modify: `apps/desktop/src/app/douyin-lead-agent/index.tsx`
- Modify: `apps/desktop/src/app/douyin-lead-agent/client.ts`

- [ ] **Step 1: Test two separate approvals**

Draft approval and external-action approval are separate buttons and records. “Execute” is disabled until target readiness and unexpired external approval are both true.

- [ ] **Step 2: Test unknown-state behavior**

For `dispatched`, `verification_failed`, or `unknown`, the primary action is “只核验，不重发”. No UI path calls execute again with the same action ID.

- [ ] **Step 3: Render audit timeline**

Show action creation, draft review, approval, target verification, dispatch, and platform verification as separate timestamped events.

- [ ] **Step 4: Run and commit**

```bash
cd apps/desktop
npx vitest run --environment jsdom src/app/douyin-lead-agent/reply-review.test.tsx src/app/douyin-lead-agent/index.test.tsx
npm run typecheck
git add src/app/douyin-lead-agent
git commit -m "feat(douyin-lead): complete approved reply workflow UI"
```

### Task 22: Add isolated end-to-end harness and run the release gates

**Files:**

- Create: `scripts/douyin_lead_e2e.py`
- Create: `tests/e2e/test_douyin_lead_fixture_flow.py`
- Create: `docs/capabilities/douyin-lead-acquisition-runbook.md`
- Create: `docs/capabilities/douyin-lead-acquisition-evidence.schema.json`

- [ ] **Step 1: Implement fixture E2E**

Use a temporary `HERMES_HOME`, fake collector, fake Agent analysis, and fake Desktop browser. Execute create job -> ingest -> dedupe replay -> score -> draft -> approve -> target verify -> one dispatch -> verify. Assert the database and audit events at every stage.

- [ ] **Step 2: Prove ambiguous post-dispatch behavior**

Run a second scenario where dispatch succeeds and verification times out. Assert state `unknown`, exactly one dispatch call, and repeated user “retry” calls only verification.

- [ ] **Step 3: Write the real POC runbook**

The runbook must require:

- test accounts and isolated `HERMES_HOME`/Electron `userData`;
- MediaCrawler POC cap of 3 works × 20 comments;
- manual stop on CAPTCHA/login wall/risk control;
- 30-minute read-only live soak test;
- a separate fresh user confirmation before one real reply;
- evidence output with no Cookie/token/raw CDP endpoint.

- [ ] **Step 4: Run focused and broad release gates**

Run:

```bash
git diff --check
scripts/run_tests.sh plugins/douyin_lead/tests tests/e2e/test_douyin_lead_fixture_flow.py tests/tools/test_desktop_browser_tool.py tests/tools/test_desktop_browser_safety.py
npm run --workspace @hermes/shared typecheck
cd apps/desktop
npm run typecheck
npx vitest run --environment jsdom src/app/douyin-lead-agent src/app/chat/right-rail/site-adapters/douyin src/app/chat/right-rail/browser-pane.test.tsx src/app/session/hooks/use-preview-routing.test.tsx
node --test electron/browser-session-policy.test.cjs electron/hardening.test.cjs
```

Expected: all commands exit 0.

- [ ] **Step 5: Run the fixture E2E and inspect evidence**

```bash
.venv/bin/python scripts/douyin_lead_e2e.py --mode fixture --output /tmp/douyin-lead-fixture-evidence.json
.venv/bin/python -m json.tool /tmp/douyin-lead-fixture-evidence.json >/dev/null
```

Expected: verdict `PASS`, dispatch count `1`, verification status `verified`, and no secret-pattern scan hits.

- [ ] **Step 6: Commit the harness and runbook**

```bash
git add scripts/douyin_lead_e2e.py tests/e2e/test_douyin_lead_fixture_flow.py docs/capabilities/douyin-lead-acquisition-runbook.md docs/capabilities/douyin-lead-acquisition-evidence.schema.json
git commit -m "test(douyin-lead): add isolated end-to-end proof"
```

### Task 23: Perform the real small-sample POC

**Files:**

- Create at runtime only: an evidence JSON under the isolated test workspace
- Do not commit: Cookie stores, MediaCrawler data profile, local authorization documents, raw public comments, or real account identifiers

- [ ] **Step 1: Prepare isolated runtime**

Use an explicit temporary POC `HERMES_HOME` and Electron `userData`; verify both resolved paths before starting. Do not use production `~/.hermes`.

- [ ] **Step 2: Verify readiness and license mode**

Confirm MediaCrawler commit/license record, POC cap, `douyin-crawler` profile, `douyin-operator` partition, Agent profile, and knowledge snapshot.

- [ ] **Step 3: Collect one low-risk keyword sample**

Collect at most 3 works and 20 comments per work. Re-run the same import and prove zero duplicate growth.

- [ ] **Step 4: Generate and review three drafts**

Manually compare each factual claim to its knowledge references. Reject any ungrounded or policy-risk draft.

- [ ] **Step 5: Run the live soak test without replies**

Monitor one test live room for 30 minutes. Evidence must show event count, duplicate drops, reconnects, navigation stops, and zero write actions.

- [ ] **Step 6: Stop for fresh user approval before the real reply**

Present target summary, exact draft, account, expiry, and safety status. Do not send until the user explicitly approves this one action.

- [ ] **Step 7: Execute once and verify**

After approval, perform one reply and read it back. If platform confirmation is ambiguous, record `unknown` and do not resend.

- [ ] **Step 8: Produce final verified report**

Separate automated test evidence, real read-only POC evidence, real reply evidence, skipped capabilities, MediaCrawler commercial-license blocker, and any remaining platform-risk caveats.

---

## Final completion checklist

- [ ] `git status --short` shows the user's pre-existing Lead Agent changes untouched.
- [ ] No commit contains `.superpowers/brainstorm/*` or account/runtime data.
- [ ] No page contains a hard-coded localhost port.
- [ ] No Douyin business table exists in Hermes `state.db`.
- [ ] The Agent profile has no send-capable tool.
- [ ] Collection replay is idempotent.
- [ ] Live events are deduplicated and read-only.
- [ ] Reply execution is approval-bound, target-bound, expiry-bound, and idempotent.
- [ ] `dispatched` and `verified` are distinct states.
- [ ] An ambiguous result cannot resend the same action.
- [ ] Commercial use remains visibly blocked until MediaCrawler authorization is recorded.
- [ ] Focused Python, TypeScript, Electron, and fixture E2E suites all pass.
