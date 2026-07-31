---
name: douyin-native-profile-id-handoff
description: Resolve one persisted Douyin live-room lead lookup to an exact public profile URL and visible public Douyin ID in isolated native Chrome.
version: 2.0.0
author: Hermes Agent
license: MIT
platforms: [macos]
metadata:
  hermes:
    tags: [douyin, lead-acquisition, chrome, profile-id]
---

# Douyin Native Profile ID Handoff

## Required input

Accept exactly one immutable `lookup_id`. Do not accept nickname, room URL,
profile URL, or Douyin ID from the prompt as canonical data.

## Procedure

1. Call `douyin_lead_get_profile_lookup` with the provided `lookup_id`.
2. Require `status: queued` or `resolving`, a public source URL, and a non-empty public
   nickname. If `profile_url` is already present, treat it as the immutable
   public-profile link collected with the comment; do not search by nickname.
   If the record is already terminal, report it without browser work.
3. If the status is `queued`, call `douyin_lead_claim_profile_lookup`. If it is
   already `resolving`, continue only for the automatic worker that was handed
   this immutable lookup ID; never reclaim a terminal task.
4. Use the isolated native Chrome profile connected through the configured
   Chrome DevTools MCP endpoint. Never use the normal Chrome profile.
5. When the lookup has `profile_url`, navigate to that exact persisted public
   profile and take a fresh snapshot. Otherwise navigate to the persisted
   source URL, locate the exact public nickname using current visible page
   evidence, and open the candidate profile. Do not infer identity from
   nickname alone when duplicate names exist.
6. Take a fresh snapshot of the candidate public profile.
7. Accept only when:
   - the URL starts with `https://www.douyin.com/user/`;
   - the page visibly contains `抖音号：<public id>`;
   - the visible nickname and source evidence identify the selected target.
8. Call `douyin_lead_submit_profile_lookup_result`:
   - `verified` with the public profile URL and visible Douyin ID;
   - `ambiguous` for duplicate or insufficient identity evidence;
   - `not_found` after one bounded read-only search;
   - `blocked` for login wall, CAPTCHA, risk control, or platform warning;
   - `failed` for a concrete browser/tool failure.
9. Re-read the same lookup and report its persisted terminal state.

## Safety boundary

- This Skill is read-only in Douyin.
- Never follow, like, comment, message, gift, pay, publish, or delete.
- Never inspect or persist cookies, tokens, passwords, browser storage,
  private contacts, or raw page dumps.
- Never bypass login, CAPTCHA, or risk controls.
- Never guess a public ID.
- A verified public ID is not permission to contact the person.
- Do not start the private-message Skill as a side effect. The page creates a
  separate draft and requires an explicit approval first.

## Failure handling

Every claimed lookup must finish with one structured result. Do not leave a
known failure in `resolving`. Do not retry automatically; the user-facing page
owns explicit retry.

## Completion checklist

- [ ] Canonical lookup was re-read by ID.
- [ ] `queued → resolving` claim succeeded.
- [ ] Current native-Chrome snapshot was used.
- [ ] Public profile URL and visible Douyin ID agree with the exact target.
- [ ] A structured terminal result was persisted and read back.
- [ ] No external write or private data access occurred.
