---
name: douyin-dm-lead-recommendation
description: Execute one persisted and explicitly approved Douyin private-message action in the Hermes Desktop built-in browser, with an at-most-once dispatch claim and read-back verification.
version: 2.0.0
author: Hermes Agent
license: MIT
platforms: [macos]
metadata:
  hermes:
    tags: [douyin, lead-acquisition, dm, chrome, approval]
---

# Douyin DM Lead Recommendation

## Required input

Accept exactly one immutable `action_id`. The prompt must not supply canonical
nickname, public ID, profile URL, rule data, or message text.

## Preconditions

1. Call `douyin_lead_get_direct_message_action` with `action_id`.
2. Require `status: approved`, a current approval, an exact public profile URL,
   a verified public Douyin ID, a target fingerprint, and an approved message
   hash.
3. Stop if the action is missing, expired, blocked, already dispatched,
   `unknown`, `verification_failed`, or `verified`.
4. For `dispatched`, `unknown`, or `verification_failed`, perform read-only
   verification only and submit the observed result. Never request another
   dispatch permit.

## One-shot procedure

1. Use only the Hermes Desktop built-in browser attached to the current runtime
   session. Use `browser_navigate`, `browser_snapshot`, and semantic
   `browser_action` controls. Never use Chrome DevTools MCP, an external Chrome
   profile, or a hard-coded remote-debugging port.
2. Navigate to the persisted `targetProfileUrl` and take a fresh snapshot.
3. Confirm both the visible nickname and `抖音号：<targetDouyinId>`.
4. If the Desktop browser is unavailable before the dispatch boundary, submit
   `blocked` with code `AUTOMATION_BROWSER_UNAVAILABLE` when the action is
   automatically authorized; otherwise stop without claiming a permit. On a login
   wall, CAPTCHA, risk prompt, or identity mismatch, call
   `douyin_lead_submit_direct_message_result` with `blocked` and stop.
5. Call `douyin_lead_confirm_direct_message_target` with the exact observed
   profile URL, observed public ID, and a unique worker/run identifier.
6. Open the `私信` panel once. Re-snapshot and locate the composer labeled
   `发送消息`. Do not reuse stale element IDs.
7. Immediately before typing, call
   `douyin_lead_claim_direct_message_dispatch` with the same worker ID.
8. Only if that call returns `ok: true`, use the returned `message_text`.
   Ignore any message text from the prompt or browser history.
9. Type the exact returned message once and press Enter once. Do not click or
   press a second send action after timeout or uncertainty.
10. Take a fresh read-only snapshot:
    - `verified`: the exact approved text appears as a conversation message and
      the composer is cleared;
    - `verification_failed`: the page proves the approved message is absent or
      rejected;
    - `unknown`: evidence is insufficient or the browser disconnected after
      the dispatch boundary;
    - `blocked`: a platform safety control is visible.
11. Call `douyin_lead_submit_direct_message_result` with the result and bounded
    evidence fields, then re-read the action.

## At-most-once rule

The dispatch-claim tool persists `dispatched` before returning the message.
After that call succeeds, no path in this Skill may call it again for the same
action. A browser timeout, missing confirmation, closed tab, or uncertain Enter
result must converge through read-only verification.

## Platform boundary

- A stranger may allow only one text message before replying or following.
  Treat the single slot as irreversible.
- Never follow, like, comment, gift, pay, publish, delete, or send attachments.
- Never inspect or persist cookies, tokens, passwords, browser storage, private
  contacts, or raw page dumps.
- Never bypass login, CAPTCHA, or risk controls.
- Do not reuse the public-comment `douyinReply` action or any
  `targetCommentId`.

## Completion checklist

- [ ] Canonical action was re-read by ID.
- [ ] Approval and target identity were current.
- [ ] Target confirmation succeeded before the write boundary.
- [ ] Exactly one dispatch permit was claimed.
- [ ] Exact returned message text was submitted at most once.
- [ ] A fresh read-back result was persisted.
- [ ] Unknown or failed verification did not trigger a resend.
