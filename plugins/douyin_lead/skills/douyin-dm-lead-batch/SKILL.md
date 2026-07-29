---
name: douyin-dm-lead-batch
description: Execute up to ten persisted and explicitly approved Douyin private-message actions sequentially in the Hermes Desktop built-in browser, with per-target verification, an at-most-once dispatch claim, and read-back verification.
version: 1.0.0
author: Hermes Agent
license: MIT
platforms: [macos]
metadata:
  hermes:
    tags: [douyin, lead-acquisition, dm, batch, approval]
---

# Douyin DM Lead Batch

## Required input

Accept only an ordered `action_ids` list containing at most 10 immutable action
IDs, with at least one ID. The prompt must not supply canonical nicknames,
public IDs, profile URLs, or message text.

## Batch rules

1. Use only the Hermes Desktop built-in browser attached to the current runtime
   session. Use `browser_navigate`, `browser_snapshot`, and semantic
   `browser_action` controls. Never use Chrome DevTools MCP, an external Chrome
   profile, or a hard-coded remote-debugging port.
2. Before reading the first action, take a fresh `browser_snapshot`. If the
   Desktop browser is unavailable, stop the whole batch. Because no target has
   been inspected and no dispatch boundary has been crossed, do not submit a
   terminal result for any action.
3. Process action IDs in the provided order and never add another target.
4. For each ID, call `douyin_lead_get_direct_message_action` and use only the
   canonical target and message binding returned by the tool.
5. Skip terminal actions (`verified`, `verification_failed`, `unknown`,
   `blocked`) and actions already past the dispatch boundary. Never request a second dispatch permit.
6. Require a current `approved` action before opening its target profile.
7. Navigate to the persisted profile URL, refresh the page snapshot, and match
   both the visible profile and public Douyin ID.
8. On a target mismatch, persist `blocked` for that action and continue to the
   next action. On login wall, CAPTCHA, platform risk control, or browser
   disconnection after a target has been inspected, persist a bounded result
   only when the observed page proves a terminal target/platform condition.
   For infrastructure disconnection before dispatch, do not submit a terminal
   result; stop the whole batch and leave unstarted actions untouched.
9. Call `douyin_lead_confirm_direct_message_target` before opening the write
   boundary.
10. Open the private-message composer once, then immediately call
   `douyin_lead_claim_direct_message_dispatch` using a unique worker ID that
   stays stable for that action.
11. Type the exact `message_text` returned by the dispatch permit and send it
   once. Do not edit, append, personalize, or send a follow-up.
12. Take a fresh read-only snapshot and call
    `douyin_lead_submit_direct_message_result` with `verified`,
    `verification_failed`, `unknown`, or `blocked`.
13. Re-read the action before moving to the next ID.

## Safety boundary

- One approved action equals at most one external message.
- A timeout or uncertain result converges to read-only verification, never a
  retry.
- Never follow, like, comment, gift, pay, publish, delete, or send attachments.
- Never inspect or persist cookies, tokens, passwords, browser storage, private
  contacts, or raw page dumps.
- Do not bypass login, CAPTCHA, one-message limits, or platform risk controls.

## Completion report

Return only aggregate counts and action IDs grouped by result:
`verified`, `blocked`, `unknown`, `verification_failed`, and `skipped`.
Do not include private browser content or credentials.
