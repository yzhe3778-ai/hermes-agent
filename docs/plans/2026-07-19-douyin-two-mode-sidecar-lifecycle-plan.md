---
title: Douyin Two-Mode Accounts and Sidecar Lifecycle - Plan
type: feat
date: 2026-07-19
artifact_contract: ce-unified-plan/v1
artifact_readiness: implementation-ready
product_contract_source: ce-plan-bootstrap
execution: code
---

# Douyin Two-Mode Accounts and Sidecar Lifecycle - Plan

## Goal Capsule

Turn the existing Douyin lead workspace into two explicit operating modes: MediaCrawler-backed batch collection and Hermes internal-browser real-time interaction. Keep each mode's authenticated browser state isolated, add Hermes-owned MediaCrawler service lifecycle controls, and make an explicit collection action start the service on demand without ever auto-starting a crawl on page entry.

Authority order:

1. The user-approved decisions in this plan.
2. `docs/superpowers/specs/2026-07-18-douyin-lead-acquisition-design.md` and `docs/capabilities/douyin-lead-acquisition-runbook.md`.
3. Existing plugin, Desktop, and MediaCrawler adapter contracts.

Stop conditions:

- Do not export, copy, or store raw Douyin cookies in Hermes config or the business database.
- Do not bind the managed MediaCrawler API beyond loopback.
- Do not auto-start collection, open Douyin, or send a reply on page mount.
- Stop and report when the configured checkout is unreviewed, the profile is not isolated, a CAPTCHA/risk page appears, or the port belongs to an unowned process.
- Preserve unrelated working-tree changes outside the files listed by the implementation units.

Execution profile: behavior-bearing changes use focused failing tests before production changes where the seam is practical. Tail ownership remains with the current Codex task through local verification and review.

## Product Contract

### Summary

The workspace exposes two user-facing modes backed by separate browser identities. Batch collection uses MediaCrawler and a dedicated Chrome profile. Real-time monitoring and approved replies use the Hermes internal browser and its persistent Electron partition. A managed local service can be started, stopped, and restarted from the workspace, but a crawl begins only after an explicit collection action.

### Requirements

- **R1 — Two explicit modes.** The page presents “批量线索采集” and “实时互动与回复” as separate sections or tabs while keeping one shared lead and review workflow.
- **R2 — Separate browser state.** MediaCrawler authentication remains in its dedicated `userDataDir`; Hermes operator authentication remains in a `persist:` Electron partition. Hermes stores only non-secret status metadata.
- **R3 — Accurate service state.** The UI distinguishes `stopped`, `starting`, `ready/idle`, `running`, `stopping`, and `error`; `idle` is rendered as “服务已就绪，当前空闲.”
- **R4 — On-demand service startup.** Opening the page performs read-only status checks. Starting a collection job ensures the Sidecar is running, waits for health readiness, and only then queues the crawl.
- **R5 — Manual recovery controls.** A top-right service control offers start, restart, stop, refresh, and logs/status access without exposing the raw port as the primary UI.
- **R6 — Simple login entry.** The batch mode offers an “打开采集登录页” action using the dedicated MediaCrawler profile; the real-time mode offers an “打开操作浏览器” action using the Hermes operator session. Neither action sends a reply or starts a crawl.
- **R7 — Fail-closed ownership.** Hermes stops only the Sidecar process it started. An existing listener must pass health and checkout/profile verification or be reported as externally managed; it must never be killed by port number alone.
- **R8 — Lifecycle cleanup.** Hermes-owned Sidecars receive bounded graceful shutdown and forced termination only after timeout. Active collection state is preserved and not silently restarted.
- **R9 — POC and authorization boundaries.** Existing non-commercial POC caps, reviewed commit verification, and audit behavior remain enforced.
- **R10 — Testable business contracts.** Backend API, lifecycle manager, Desktop client, page state, and mode controls have focused tests covering success, duplicate start, unowned listener, invalid checkout, shutdown, and UI rendering.

### Actors and Flows

Batch flow:

1. User opens the page; the page reads status only.
2. User opens the dedicated collection login page when needed; the profile persists browser state without exposing cookies.
3. User creates a bounded job and clicks “开始采集.”
4. The plugin ensures the Sidecar is ready, then queues the existing collection runner.
5. MediaCrawler returns public evidence; Hermes normalizes, deduplicates, and scores it.

Real-time flow:

1. User opens the operator browser and completes Douyin login in the persistent internal partition.
2. User starts read-only live monitoring.
3. Agent creates a knowledge-grounded draft.
4. User reviews and approves the draft.
5. The internal browser executes one target-bound reply and verifies the result.

### Acceptance Examples

- When the Sidecar is absent and the user opens the page, no process starts and the page shows “采集服务未启动.”
- When the Sidecar is absent and the user starts a valid job, Hermes starts the configured Sidecar, waits for `/api/health`, and then queues the job.
- When the Sidecar reports crawler status `idle`, the page shows “已就绪 / 当前空闲,” not “未运行.”
- When an unrelated process owns port `18080`, Hermes refuses to kill it and returns a stable ownership error.
- When the MediaCrawler profile is already logged in, the next crawl reuses it without copying a cookie into Hermes.
- When the user opens the operator browser, no collection or reply action is triggered.

### Success Criteria

- A fresh Desktop session can start the configured Sidecar from the page or implicitly from an explicit job-start action.
- The Sidecar remains loopback-only and the browser profiles remain distinct.
- Existing batch POC, live-monitor, draft-review, and reply safety tests remain green.
- Focused Desktop tests prove page mount is read-only and the two modes render truthful statuses.

### Scope Boundaries

In scope:

- Local configured MediaCrawler checkout lifecycle.
- Sidecar status and control API.
- Two-mode Desktop presentation and login entry actions.
- On-demand service readiness before collection.
- Profile-based login persistence without cookie export.

Out of scope:

- Installing or downloading MediaCrawler automatically.
- Sharing one cookie jar between MediaCrawler and Electron.
- Automatic CAPTCHA solving or account switching.
- Unattended scheduled collection.
- Removing the existing human approval and reply verification gates.
- Claiming commercial use rights not present in the recorded authorization state.

## Planning Contract

### Key Technical Decisions

- **KTD1 — session-settled:user-approved — two modes, one business pipeline.** Keep batch and real-time interaction visually distinct while sharing normalized evidence, leads, drafts, and audit records.
- **KTD2 — session-settled:user-approved — separate persistent profiles.** Browser runtimes persist their own session state. No raw cookie field is added to `DouyinLeadConfig`, SQLite, logs, or Agent tools.
- **KTD3 — session-settled:user-approved — intent-triggered startup.** Page mount remains read-only. An explicit job start may call `ensure_running`; a manual service control remains available for recovery.
- **KTD4 — session-settled:user-approved — service start is not crawl start.** Starting Uvicorn may result in crawler `idle`; only the existing job start API may begin a crawl.
- **KTD5 — Python plugin owns the Sidecar.** Add a profile-aware process manager beside the existing collection runtime. It uses the configured checkout, fixed checkout working directory, checkout-local virtual environment, loopback host, and port derived from the configured origin.
- **KTD6 — ownership before termination.** Track the spawned PID/process handle in memory and an owner record under the profile-aware Douyin lead state directory. A pre-existing healthy Sidecar is usable but “external”; stop/restart returns an ownership conflict instead of killing it.
- **KTD7 — login entry does not inspect secrets.** V1 opens the dedicated collection profile/browser and reports “待采集验证” until a successful MediaCrawler health/login-bound run confirms usability. Operator login readiness is limited to browser attachment/readiness unless the internal browser supplies an explicit non-secret login signal.

### High-Level Technical Design

```mermaid
flowchart LR
    UI[Douyin lead workspace] --> API[Plugin API]
    API --> SM[Sidecar process manager]
    SM --> MC[MediaCrawler API on loopback]
    API --> CR[Collection runner]
    CR --> MC
    MC --> CP[Dedicated Chrome profile]
    UI --> OB[Hermes operator browser]
    OB --> EP[Persistent Electron partition]
    CR --> DB[Evidence and business SQLite]
    DB --> AG[Hermes Agent]
    AG --> RV[Review and reply action]
    RV --> OB
```

The Sidecar manager exposes a compact status record containing service state, crawler state, ownership, PID when owned, origin, login confidence, and a redacted message. The plugin health endpoint consumes that record instead of treating configuration as readiness.

The API adds dedicated service endpoints. `POST /jobs/{id}/start` calls the same manager's `ensure_running` before queueing so the normal workflow needs only one primary action.

The Desktop client consumes the shared contract and presents two mode cards/tabs. Service controls are secondary to the normal “开始采集” action. Raw origins and paths stay in an advanced detail, not the primary status label.

### System-Wide Impact

- Sidecar lifecycle becomes profile-aware persistent runtime state and must be reset between isolated tests.
- Service health now performs real I/O and needs bounded timeouts.
- Job start crosses process management and collection orchestration; failures must leave the job in `draft` or return a stable problem response rather than queueing an impossible run.
- Desktop page tests must preserve the existing guarantee that mount, refresh, Agent launch, draft creation, and approval never start a crawl.
- Packaged runtimes need the configured checkout-local Python path; no new Python dependency is added to Hermes core.

### Risks and Dependencies

- MediaCrawler exposes a global singleton crawler and no durable upstream run ID; ambiguous recovery remains fail-closed.
- A configured checkout may be temporary or deleted; lifecycle start must surface this as a stable configuration error.
- MediaCrawler's public license remains non-commercial without written authorization.
- Cross-platform browser login launch may need platform-specific executable discovery; V1 must return an explicit unsupported-platform error instead of falling back to a default Chrome profile.
- Electron/application shutdown events are not guaranteed on every OS shutdown path; orphan detection and ownership checks remain necessary at next start.

## Implementation Units

### U1. Add Sidecar process ownership and lifecycle API

**Goal:** Hermes can truthfully inspect, start, stop, restart, and clean up a configured MediaCrawler service without touching unowned processes.

**Requirements:** R2, R3, R5, R7, R8, R9.

**Files:**

- Create `plugins/douyin_lead/domain/sidecar_runtime.py`.
- Modify `plugins/douyin_lead/config.py` only if a non-secret lifecycle setting is required.
- Modify `plugins/douyin_lead/dashboard/plugin_api.py`.
- Modify `plugins/douyin_lead/domain/service.py`.
- Modify `plugins/douyin_lead/domain/runner_runtime.py`.
- Add `plugins/douyin_lead/tests/test_sidecar_runtime.py`.
- Modify `plugins/douyin_lead/tests/test_plugin_api.py`.

**Patterns to follow:** `capabilities/moneyprinter/adapter.py` for bounded process start/readiness/stop and `apps/desktop/electron/main.cjs` backend ownership semantics. Preserve `MediaCrawlerAdapter.health()` checkout/profile verification.

**Approach:** Implement an injectable process/runtime abstraction so tests use fake processes and HTTP probes. Parse only loopback origins, derive the port, select the checkout-local `.venv`/`venv` Python, spawn Uvicorn with a fixed `cwd`, poll bounded health, and classify pre-existing healthy listeners as external. Register shutdown through the plugin/API process lifecycle where a reliable hook exists; otherwise expose explicit cleanup and orphan reconciliation.

**Execution note:** Start with failing unit and API tests for read-only status, owned start/stop, duplicate start, unowned listener refusal, readiness timeout, and job-start ensure behavior.

**Test scenarios:**

1. A configured but stopped service reports `stopped` rather than `ready`.
2. Start spawns one loopback-only process, waits for health, and returns `ready/idle`.
3. Repeated start is idempotent and does not spawn a second process.
4. Stop terminates only an owned process; an external listener returns `SIDECAR_NOT_OWNED`.
5. Invalid checkout, missing virtual environment, version mismatch, and health timeout return stable redacted errors.
6. Explicit job start ensures the service first and does not queue the job after readiness failure.

**Verification:** Focused Pytest for Sidecar runtime, plugin API, runner runtime, and existing MediaCrawler adapter tests.

### U2. Add collection-login entry without cookie export

**Goal:** A user can open the dedicated MediaCrawler browser profile for QR/web login without starting a crawl or storing raw cookie data in Hermes.

**Requirements:** R2, R6, R7, R9.

**Files:**

- Modify `plugins/douyin_lead/domain/sidecar_runtime.py`.
- Modify `plugins/douyin_lead/dashboard/plugin_api.py`.
- Add or modify `plugins/douyin_lead/tests/test_sidecar_runtime.py`.
- Modify `plugins/douyin_lead/tests/test_plugin_api.py`.
- Modify `plugins/douyin_lead/THIRD_PARTY.md` and `docs/capabilities/douyin-lead-acquisition-runbook.md`.

**Patterns to follow:** MediaCrawler's reviewed `tools/cdp_browser.py` profile derivation and the adapter's `inspect_mediacrawler_checkout()` result. Do not use the upstream `cookies` request field.

**Approach:** Resolve the verified dedicated profile path and launch the supported local browser with that profile and the Douyin login page. Refuse while the crawler is running or the profile is locked. Return only non-secret state: `opened`, `awaiting_user`, `verified_by_run`, or `error`. Treat successful collection as the strong login verification signal for V1.

**Execution note:** Prove command construction, profile isolation, running-crawler refusal, and secret-free responses with fake launcher tests before adding production launch behavior.

**Test scenarios:**

1. Login launch uses the reviewed dedicated profile and Douyin HTTPS origin.
2. No cookie, token, local-storage value, or full command is returned or logged.
3. Login launch is refused while a crawl is running.
4. Unsupported platforms and missing browsers return stable errors.
5. A successful collection can update non-secret `verified_by_run` metadata without reading cookies.

**Verification:** Focused Sidecar runtime and API tests plus a manual macOS QR-login smoke check using the dedicated test profile.

### U3. Expose shared client contracts and two-mode Desktop UI

**Goal:** The workspace communicates the two capability modes and their truthful service/browser/login states, with one-action batch startup and manual recovery controls.

**Requirements:** R1, R3, R4, R5, R6, R10.

**Files:**

- Modify `apps/shared/src/douyin-lead/types.ts`.
- Modify `apps/shared/src/douyin-lead/client.ts`.
- Modify `apps/desktop/src/app/douyin-lead-agent/client.ts`.
- Modify `apps/desktop/src/app/douyin-lead-agent/index.tsx`.
- Modify `apps/desktop/src/app/douyin-lead-agent/readiness-panel.tsx` or replace it with mode-specific status components.
- Add `apps/desktop/src/app/douyin-lead-agent/mode-switcher.tsx` if separation keeps the page simpler.
- Modify `apps/desktop/src/app/douyin-lead-agent/client.test.ts`.
- Modify `apps/desktop/src/app/douyin-lead-agent/index.test.tsx`.

**Patterns to follow:** Existing TanStack Query mutations in `index.tsx`, existing Card/Button/Badge components, and Video Studio's explicit service controls. Reuse `onLaunchAgent` for the operator-browser entry rather than creating a second chat surface.

**Approach:** Add typed service-status and lifecycle methods. Present a mode switch or two primary cards with concise beginner-facing descriptions. Keep shared leads/review visible without duplicating state. Make `startJob` the primary batch action; backend ensure-start removes the need for a separate mandatory service step. Add a secondary top-right control menu and a batch login action. Operator entry launches the existing Agent profile with a safe login/navigation prompt and no reply instruction.

**Execution note:** Update existing page/client tests first and observe failures for missing modes, truthful `idle` text, read-only mount, and lifecycle request paths.

**Test scenarios:**

1. Page renders both “批量线索采集” and “实时互动与回复.”
2. `idle` renders “服务已就绪 / 当前空闲”; stopped and error states are distinct.
3. Page mount and refresh never call service start, login launch, job start, live start, or reply execution.
4. Clicking start/restart/stop calls only the typed lifecycle endpoint and refreshes health.
5. Clicking batch login calls only the login-open endpoint.
6. Clicking operator-browser entry launches the existing Agent profile with a login-only prompt.
7. Existing job, lead, draft review, live monitoring, and reply controls still render and operate.
8. Layout remains usable at narrow and desktop widths without clipped controls.

**Verification:** Focused Vitest tests for client, page, and affected components; Desktop TypeScript check; browser smoke at desktop and narrow widths.

### U4. Integrate startup, shutdown, documentation, and end-to-end proof

**Goal:** The two-mode workflow survives real process lifecycle and preserves all prior collection and reply safety guarantees.

**Requirements:** R3, R4, R7, R8, R9, R10.

**Files:**

- Modify the runtime owner selected in U1 for application shutdown integration.
- Modify `docs/capabilities/douyin-lead-acquisition-runbook.md`.
- Modify relevant plugin/Desktop integration tests discovered during implementation.

**Patterns to follow:** Existing Desktop backend graceful termination and the current Douyin stop-policy runbook.

**Approach:** Validate a real configured checkout: page read-only status, manual start, explicit-job lazy start, idle rendering, one bounded POC run, stop/restart ownership, and shutdown cleanup. Preserve raw evidence and SQLite deduplication checks. Do not send any external reply during E2E.

**Execution note:** Use an isolated Hermes home and isolated Electron user data. Capture runtime evidence from listeners, `/api/health`, `/api/crawler/status`, raw JSON counts, and SQLite counts.

**Test scenarios:**

1. Manual service start reaches healthy `idle` on loopback and exposes no secrets.
2. Stopping an owned idle service removes the listener; restarting produces a new owned process.
3. Explicit job start starts a missing service and completes the existing 3 works × 20 comments POC.
4. Replaying the result remains idempotent.
5. Internal browser entry and live-monitor readiness do not share MediaCrawler cookies.
6. No external reply is sent.

**Verification:** Plugin Pytest suite, focused Desktop Vitest suite, Desktop type check, real Sidecar listener/health checks, bounded collection counts, and manual UI smoke screenshots.

## Verification Contract

Backend gates:

- Run focused `plugins/douyin_lead/tests/test_sidecar_runtime.py` first.
- Run `plugins/douyin_lead/tests/test_plugin_api.py`, `test_mediacrawler_adapter.py`, `test_collection_runner.py`, and `test_runner_runtime.py` after lifecycle integration.
- Run the full `plugins/douyin_lead/tests` suite before completion.

Desktop gates:

- Run focused `apps/desktop/src/app/douyin-lead-agent/client.test.ts` and `index.test.tsx` during U3.
- Run all `apps/desktop/src/app/douyin-lead-agent/*.test.ts*` tests before completion.
- Run the Desktop TypeScript check and report unrelated pre-existing failures separately.

Runtime gates:

- Verify the listener is loopback-only.
- Verify service `idle` and crawl `running` are represented as distinct states.
- Verify a missing service starts only after an explicit user action.
- Verify shutdown never kills an unowned listener.
- Verify no logs, API responses, config, SQLite row, or Agent tool output contains cookie/token material.
- Use an isolated Hermes home and browser profile for real POC evidence.

Review gates:

- Run a non-mechanical code review against this plan.
- Resolve applicable findings and rerun focused and full affected tests.

## Definition of Done

- U1–U4 behavior and verification criteria are satisfied.
- The page exposes two understandable modes and truthful service/login/browser states.
- Page mount remains read-only.
- Explicit batch start can bring up a configured missing Sidecar without a separate mandatory setup step.
- Manual service controls are available and ownership-safe.
- MediaCrawler and Hermes operator authentication remain in separate persistent browser stores.
- No raw cookie storage or transport is introduced.
- Existing POC caps, deduplication, audit, approval, target binding, and reply verification remain intact.
- Real runtime evidence proves start, idle, bounded collection, stop, and restart without external replies.
- Abandoned experiments, debug output, temporary fixtures, and dead code are removed from the final diff.
