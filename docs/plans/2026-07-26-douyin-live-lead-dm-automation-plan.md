---
title: Douyin Live Lead ID and Approved DM Automation - Plan
type: feat
date: 2026-07-26
artifact_contract: ce-unified-plan/v1
artifact_readiness: implementation-ready
product_contract_source: user-approved-design
execution: code
---

# Douyin Live Lead ID and Approved DM Automation - Plan

## Goal Capsule

Turn the existing “获客流程” page into a durable, restart-safe workflow:

```text
live comment
→ enabled keyword rule match
→ qualified lead
→ public Douyin ID lookup
→ knowledge-grounded editable draft
→ explicit per-message approval
→ at-most-once private-message dispatch
→ read-back verification
→ audit timeline
```

The plugin owns business truth. Profile-local Skills operate the isolated native
Chrome session and receive only immutable task identifiers. The Desktop page
reads and mutates state only through the authenticated plugin API.

Authority order:

1. The user's confirmed decisions in this task.
2. `docs/superpowers/specs/2026-07-26-douyin-live-lead-dm-automation-design.md`.
3. Existing `plugins/douyin_lead` persistence, approval, and audit contracts.
4. Existing profile-local `douyin-native-profile-id-handoff` and
   `douyin-dm-lead-recommendation` Skills.

Stop conditions:

- Never send without a persisted, unexpired approval during phase A.
- Never retry a private message after `dispatched`, `unknown`, or
  `verification_failed`; only read-only verification is allowed.
- Stop on login walls, CAPTCHA, risk controls, identity ambiguity, target
  mismatch, or missing verified public Douyin ID.
- Never store or expose cookies, tokens, browser storage, private contact
  details, or full page content.
- Do not treat Agent launch, DOM click, or a cleared input box as sent.
- Preserve unrelated working-tree changes.

Execution profile: use focused failing tests before behavior changes where the
existing seam is testable. Phase A must be complete and tested before any
phase-B automatic-approval switch can become available.

## Product Contract

### Requirements

- **R1 — Deterministic qualification.** Enabled keyword rules are persisted and
  matched in the backend using NFKC normalization, case folding, and collapsed
  whitespace. A matching live event creates one durable qualified lead.
- **R2 — Durable recovery.** Candidates, rule snapshots, ID lookup state,
  drafts, approvals, actions, results, and audit events survive refresh and
  restart.
- **R3 — Public ID verification.** Every qualified lead automatically receives
  one deduplicated lookup task. Only an exact public profile and public Douyin
  ID can become `verified`.
- **R4 — Knowledge-grounded draft.** A verified target receives an editable,
  versioned draft bound to the matched rule snapshot and content hash.
- **R5 — Explicit phase-A approval.** The page shows target, source comment,
  matched rule, and final message in a confirmation dialog. Approval is
  persisted before the Agent is launched.
- **R6 — At-most-once dispatch.** A private-message action is uniquely bounded
  by workspace, normalized Douyin ID, message rule, and local date. Concurrent
  execution grants at most one send permit.
- **R7 — Read-back verification.** Dispatch is successful only when the target
  conversation contains the exact approved message after the send boundary.
  Ambiguous outcomes remain non-retryable and visible.
- **R8 — Honest UI.** Opening an Agent is “任务已启动”; only persisted action
  state can show “已批准”, “已发送”, or “已验证”.
- **R9 — Phase-B gate.** Automatic approval stays unavailable until at least
  ten real, manually approved, verified sends exist with zero duplicate,
  unknown, verification-failed, or risk-control outcomes, and the user
  explicitly enables it.
- **R10 — Edge capability.** No Hermes core model tool is added. Plugin tools
  and profile-local Skills remain service-gated edge capability.

### Acceptance Examples

- A comment matching an enabled rule appears in the high-value list without a
  manual click, and appears only once after event replay or page refresh.
- A page refresh during ID lookup restores `queued` or `resolving` and does not
  enqueue a duplicate lookup.
- A failed lookup records a stable reason and requires an explicit retry.
- Editing a draft creates a new version; an approval for the old hash cannot
  send the new text.
- Clicking “确认并发送” first creates an approval, then launches one Agent task
  with only `action_id`.
- Two workers racing for the same action receive at most one dispatch permit.
- If the browser result is unknown, reopening the page offers “只读核验” and
  never “重新发送”.
- Reaching ten verified manual sends only unlocks the automatic-mode control;
  it does not enable it.

### Scope Boundaries

In scope:

- Backend keyword rules and qualification orchestration.
- Versioned lookup lifecycle and retry.
- Live-lead detail and grounded draft generation.
- Private-message action, approval, daily idempotency, result, and audit.
- Desktop page migration from temporary state to plugin state.
- Repository-packaged copies of the two Skills and manifest registration.
- Automated tests, build/typecheck, restart recovery, and one user-confirmed
  real target smoke test.

Out of scope:

- Whole-platform scraping or nickname-only identity search.
- Automatic following, likes, public comments, gifts, payments, or CAPTCHA
  solving.
- Automatic approval before the phase-B gate.
- Turning manual native-Chrome MCP operations into a Hermes core tool.
- Reusing the public-comment `douyinReply` action for private messages.

## Planning Contract

### Key Technical Decisions

- **KTD1 — plugin state is canonical.** Remove business truth from React local
  state and `localStorage`.
- **KTD2 — immutable task handoff.** Lookup Skills receive `lookup_id`; DM
  Skills receive `action_id`. They re-read all mutable target and message data
  through plugin tools.
- **KTD3 — dedicated private-message action.** Introduce
  `douyin_direct_message`; do not relax `douyinReply` target-comment
  invariants.
- **KTD4 — claim before external write.** Persist `dispatched` and its audit
  record before granting the one-time browser send permit.
- **KTD5 — uncertainty fails closed.** `unknown` and
  `verification_failed` are read-only verification states, never resend states.
- **KTD6 — migration owns lookup schema.** Move
  `native_profile_lookups` from lazy schema creation into an additive v12+
  migration that preserves existing rows.
- **KTD7 — phase A first.** Persist automatic-mode policy and eligibility
  evidence if needed, but keep the enable action locked until real acceptance
  evidence reaches the confirmed threshold.

### Allowed APIs

- Authenticated `/api/plugins/douyin-lead/*` APIs for Desktop reads and writes.
- `DouyinLeadClient` shared contracts and the Desktop
  `window.hermesDesktop.api` transport.
- Plugin-local tools registered with `toolset="douyin_lead"`.
- Profile-local isolated Chrome DevTools MCP for lookup and phase-A DM
  execution.
- Plugin SQLite, `BEGIN IMMEDIATE` transactions, append-only audit events, and
  existing repository compare-and-set patterns.

The following data may cross the Skill boundary: immutable lookup/action ID,
public nickname, public profile URL, public Douyin ID, source live-event
reference, approved message text/hash, stable structured status/error codes.

The following may not cross or be persisted: cookies, tokens, browser storage,
private contact information, raw page dumps, or unrestricted DOM content.

### Explicit Anti-Patterns

- No direct renderer `fetch()` to localhost and no renderer SQLite writes.
- No localStorage knowledge rules or temporary selected-user business state.
- No prompt-carried target/message/rule JSON as the source of truth.
- No `target_comment_id` requirement for private messages.
- No reuse of the current reply idempotency builder for daily DM dedupe.
- No implicit Chrome, lookup, Agent, or send action on GET/list/page mount.
- No in-place edit of an approved draft.
- No send success based only on Agent window launch, click success, cleared
  composer, or optimistic UI.
- No automatic retry after an external-write boundary.

## Implementation Units

### U1. Add canonical phase-A schema and records

**Goal:** make rules, live-qualified leads, lookup lifecycle, DM actions,
automation policy, and audit references versioned and restart-safe.

**Files:**

- Modify `plugins/douyin_lead/storage/migrations.py`.
- Modify `plugins/douyin_lead/domain/models.py`.
- Modify `plugins/douyin_lead/storage/repositories.py`.
- Modify `plugins/douyin_lead/domain/state_machine.py`.
- Modify `plugins/douyin_lead/tests/test_database.py`.
- Modify `plugins/douyin_lead/tests/test_repositories.py`.

**Schema approach:**

- Add `message_rules` with immutable rule ID, enabled flag, normalized keyword
  set, template, version, and timestamps.
- Extend `leads` or add explicit live-lead relation fields for matched rule,
  rule version, source event, normalized author key, and qualification time.
- Rebuild `native_profile_lookups` into the migration with statuses
  `queued/resolving/verified/ambiguous/not_found/blocked/failed`, attempt count,
  stable failure code/message, lead/event references, and resolution times.
- Add a dedicated `direct_message_actions` table rather than overloading
  comment-specific target fields. Store draft ID/hash, rule reference,
  verified target binding, approval expiry, dispatch/verification states, and
  the daily dedupe key.
- Add automation-policy evidence fields needed to calculate eligibility; keep
  phase-A mode as the default.

**Tests:**

1. Fresh database reaches the new schema version.
2. A v11 database with and without the lazy lookup table upgrades without loss.
3. Rule, lead, lookup, draft, DM action, and audit foreign keys remain valid.
4. Duplicate event, lookup, and daily DM action inserts resolve to one record.
5. Verified and dispatched terminal invariants reject invalid transitions.

**Verification:** focused database and repository Pytest.

### U2. Persist rules and qualify live comments in the backend

**Goal:** enabled rules automatically turn matching comments into durable
qualified leads and lookup tasks.

**Files:**

- Create `plugins/douyin_lead/domain/live_lead_qualification.py`.
- Modify `plugins/douyin_lead/domain/live_monitor.py`.
- Modify `plugins/douyin_lead/domain/service.py`.
- Modify `plugins/douyin_lead/storage/repositories.py`.
- Modify `plugins/douyin_lead/dashboard/plugin_api.py`.
- Add `plugins/douyin_lead/tests/test_live_lead_qualification.py`.
- Modify `plugins/douyin_lead/tests/test_plugin_api.py`.

**Approach:** after a new live event is durably appended, run deterministic
matching in the same application flow. Normalize both rule keywords and
comment text with NFKC, case folding, and collapsed whitespace. In one
transaction, create the lead, bind a rule snapshot, enqueue one lookup, and
append qualification audit. Event replay must be idempotent.

**API:**

- `GET/POST/PATCH /message-rules`
- `GET /live-leads`
- `GET /live-leads/{leadId}`
- read-only restoration endpoints for live sessions/events as needed by the
  existing page

**Tests:** normalization, enabled/disabled rules, multi-rule deterministic
selection, event replay, duplicate nickname isolation, and restart recovery.

### U3. Complete public profile lookup lifecycle

**Goal:** a lookup worker can atomically claim one task, report exact public ID
or structured failure, and retry only after explicit user action.

**Files:**

- Refactor `plugins/douyin_lead/domain/native_chrome_handoff.py`.
- Modify `plugins/douyin_lead/tools/read_tools.py`.
- Modify `plugins/douyin_lead/dashboard/plugin_api.py`.
- Modify `plugins/douyin_lead/__init__.py`.
- Modify `plugins/douyin_lead/plugin.yaml`.
- Modify `plugins/douyin_lead/tests/test_read_tools.py`.
- Modify `plugins/douyin_lead/tests/test_plugin_api.py`.
- Modify `plugins/douyin_lead/tests/test_plugin_registration.py`.

**Plugin tools:**

- get one lookup by immutable ID
- atomically claim `queued → resolving`
- submit `verified/ambiguous/not_found/blocked/failed`
- read the resulting linked lead/draft state

**Page API:** get one lookup and explicitly retry
`blocked/failed/not_found → queued`.

**Tests:** two-worker claim race, nickname mismatch, invalid public URL/ID,
structured failure mapping, explicit retry, and no hidden failure as
`INTERNAL_ERROR`.

### U4. Generate and revise live-lead drafts

**Goal:** verified live leads receive grounded, editable, versioned message
drafts tied to the matched rule snapshot.

**Files:**

- Modify `plugins/douyin_lead/domain/service.py`.
- Modify `plugins/douyin_lead/storage/repositories.py`.
- Modify `plugins/douyin_lead/dashboard/plugin_api.py`.
- Modify `plugins/douyin_lead/tests/test_drafts.py`.
- Modify `plugins/douyin_lead/tests/test_plugin_api.py`.

**Approach:** allow live-event leads in detail/draft services, resolve the exact
rule version, render the approved template with only public verified fields,
hash the final text, and reuse the existing revision/supersede pattern. Editing
an approved draft creates a new version and invalidates the old approval.

**Tests:** verified-ID gate, missing/disabled rule behavior, deterministic
render/hash, edit revision, stale approval rejection, and sensitive-field
exclusion.

### U5. Add dedicated approval and at-most-once DM action

**Goal:** persist explicit approval and expose a safe Skill protocol for one
private-message dispatch plus read-only verification.

**Files:**

- Create `plugins/douyin_lead/domain/direct_message_actions.py`.
- Modify `plugins/douyin_lead/domain/approvals.py` only for shared primitives;
  keep public-reply bindings unchanged.
- Modify `plugins/douyin_lead/domain/models.py`.
- Modify `plugins/douyin_lead/storage/repositories.py`.
- Modify `plugins/douyin_lead/tools/read_tools.py`.
- Modify `plugins/douyin_lead/dashboard/plugin_api.py`.
- Add `plugins/douyin_lead/tests/test_direct_message_actions.py`.
- Add `plugins/douyin_lead/tests/test_direct_message_action_api.py`.
- Modify `plugins/douyin_lead/tests/test_read_tools.py`.

**State flow:**

```text
pending_approval
→ approved
→ target_verified
→ dispatched
→ verified | verification_failed | unknown | blocked
```

**DM tools:**

- get action by immutable ID and re-read target/message binding
- inspect/confirm verified target
- atomically claim and receive one dispatch permit
- report dispatch result
- submit read-back verification

The dispatch claim, `dispatched` state, and audit event must share one database
transaction. A daily unique key covers workspace, normalized verified Douyin
ID, rule ID, and local date.

**Tests:** approval expiry, draft hash mismatch, target mismatch, concurrent
claim, duplicate daily action, failure before dispatch, exception after
dispatch, unknown read-only convergence, no resend, and append-only audit.

### U6. Replace temporary Desktop workflow with persistent API state

**Goal:** the page automatically displays the real workflow and requires one
clear confirmation before every phase-A send.

**Files:**

- Modify `apps/shared/src/douyin-lead/types.ts`.
- Modify `apps/shared/src/douyin-lead/client.ts`.
- Modify `apps/shared/src/douyin-lead/contracts.test.ts`.
- Modify `apps/desktop/src/app/douyin-lead-agent/client.ts`.
- Modify `apps/desktop/src/app/douyin-lead-agent/lead-gen-flow.tsx`.
- Modify `apps/desktop/src/app/douyin-lead-agent/live-room-monitor.tsx`.
- Modify `apps/desktop/src/app/douyin-lead-agent/lead-id-list.tsx`.
- Modify `apps/desktop/src/app/douyin-lead-agent/dm-sender.tsx`.
- Modify `apps/desktop/src/app/douyin-lead-agent/knowledge-base.tsx`.
- Reuse `apps/desktop/src/components/ui/confirm-dialog.tsx`.
- Add focused component/client tests beside the affected Desktop files.

**Approach:** use TanStack Query/mutations and invalidation patterns from
`reply-review-page.tsx`. Merge the stronger live-monitor restoration/error
logic instead of keeping parallel implementations. The send button opens a
confirmation dialog; confirmation persists approval/action first, receives
`actionId`, then launches the Agent with only that ID. Launch failure leaves a
truthful approved action that can be resumed.

**UI states:** qualification reason, lookup queue/progress/failure/retry,
verified public ID, draft/edit/revision, approval expiry, Agent task started,
dispatched, verified, unknown/read-only verify, and blocked.

**Tests:** automatic candidate appearance, refresh restoration, no page-mount
side effect, approval-before-launch ordering, launch failure, exact prompt ID,
unknown no-resend UI, and knowledge-rule edit regression.

### U7. Package and harden the two Skills

**Goal:** make lookup and DM execution reproducible from the repository and
aligned with the new immutable-ID plugin protocol.

**Files:**

- Add repository-local plugin Skill directories for
  `douyin-native-profile-id-handoff` and
  `douyin-dm-lead-recommendation`.
- Modify `plugins/douyin_lead/__init__.py`.
- Modify `plugins/douyin_lead/plugin.yaml`.
- Add or modify `plugins/douyin_lead/tests/test_plugin_registration.py`.

**Skill contracts:**

- Read the immutable task ID from the user message.
- Fetch canonical action data through plugin tools.
- Claim before browser work.
- Use the isolated native Chrome profile only.
- Stop on login/risk/identity ambiguity.
- Report structured results through plugin tools.
- After the send boundary, never click send again; only inspect and verify.

Copy operational knowledge from the current profile-local Skills and references,
but remove profile-specific history, mutable target data, and temporary JSONL
approval as canonical truth.

**Tests:** registration/discovery, manifest parity with registered tools, and
static checks that required stop rules and immutable-ID handoff are present.

### U8. Add automatic-mode eligibility without enabling it

**Goal:** calculate and display whether phase B may be considered while keeping
the current run in manual approval mode.

**Files:**

- Modify the phase-A policy repository/service/API.
- Modify the Desktop policy/status panel.
- Add backend and Desktop tests.

**Eligibility:** at least ten distinct real manually approved `verified`
actions, zero duplicate dispatch, zero unresolved unknown, zero verification
failure, zero risk-control block, configured daily cap and enabled rule allow
list. Eligibility only unlocks an explicit user control; it never flips mode.

**Tests:** nine vs ten verified actions, disqualifying outcomes, explicit
enable requirement, daily cap, circuit-breaker behavior, and manual recovery.

## Verification Contract

### Automated verification

Run focused suites after each unit, then the combined regression set:

```text
plugins/douyin_lead/tests/test_database.py
plugins/douyin_lead/tests/test_repositories.py
plugins/douyin_lead/tests/test_live_lead_qualification.py
plugins/douyin_lead/tests/test_read_tools.py
plugins/douyin_lead/tests/test_drafts.py
plugins/douyin_lead/tests/test_direct_message_actions.py
plugins/douyin_lead/tests/test_direct_message_action_api.py
plugins/douyin_lead/tests/test_reply_actions.py
plugins/douyin_lead/tests/test_reply_action_api.py
plugins/douyin_lead/tests/test_plugin_registration.py
```

Then run:

- affected shared/Desktop Vitest suites
- Desktop typecheck and build
- plugin integration tests
- existing public-comment reply regressions

### Recovery verification

1. Qualify a fixture event, stop the process, reopen the database, and confirm
   the same lead/lookup/draft/action IDs.
2. Race two lookup claims and two DM claims; prove a single winner.
3. Inject an exception after the dispatch marker; prove no resend path exists.
4. Reopen the Desktop page with `approved`, `resolving`, `unknown`, and
   `verified` fixtures; confirm truthful controls.

### Real end-to-end verification

After automated tests are green:

1. Use a user-authorized test live room and one benign keyword.
2. Confirm one real comment becomes a qualified candidate automatically.
3. Run the ID Skill and verify the public profile/Douyin ID on screen.
4. Review and edit the generated message if needed.
5. Show the exact target and final message in the page confirmation dialog.
6. Only after the user's explicit click, run one real private-message action.
7. Read back the same target conversation and verify the exact message.
8. Restart the app and confirm the verified action and audit timeline remain.

The real test sends at most one message. CAPTCHA, risk control, wrong identity,
or ambiguous read-back stops the test without retry.

## Definition of Done

- High-value users are created automatically from persisted enabled rules.
- Public ID lookup has claim, success, structured failure, retry, and recovery.
- Live leads generate editable, versioned, knowledge-grounded drafts.
- Every phase-A message requires an explicit persisted approval.
- Private-message dispatch is target-bound, daily-deduplicated, at-most-once,
  and independently verified.
- Page refresh/restart never loses or fabricates workflow state.
- Agent launch receives only immutable task IDs.
- Repository-packaged Skills and plugin manifest match runtime registration.
- Focused backend, shared, Desktop, build, and regression tests pass.
- One user-confirmed real flow is executed or a concrete external blocker is
  recorded without unsafe retry.
- Automatic approval remains disabled until the real ten-flow gate is met and
  the user explicitly enables it.
