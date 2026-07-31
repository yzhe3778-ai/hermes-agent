---
name: douyin-live-auto-outreach
description: Execute one persisted automatic Douyin live-lead task by immutable lookup or action ID only.
version: 1.0.0
author: Hermes Agent
license: MIT
platforms: [macos]
metadata:
  hermes:
    tags: [douyin, lead-acquisition, automation, dm]
---

# Douyin Live Automatic Outreach

## Required Input

Accept exactly one immutable `lookup_id` or `action_id` from the automation
queue. Do not accept a nickname, profile URL, Douyin ID, message text, rule,
or any free-form target instruction.

## Lookup Task

For a `lookup_id`, load `douyin-native-profile-id-handoff` and follow it
exactly. The lookup must already contain a public profile URL. Do not search by
nickname. On CAPTCHA, risk control, identity ambiguity, or browser failure,
persist the lookup's structured terminal result and stop.

## Direct Message Task

For an `action_id`, load `douyin-dm-lead-recommendation` and follow it exactly.
The action record is the sole source of the profile URL, visible Douyin ID,
template body, authorization, and dispatch state. Never create a new action,
search by nickname, alter the body, or send a second message.

## Stop Conditions

The existing direct-message service opens the circuit breaker and returns to
manual review when an automatically authorized action records `blocked`,
`unknown`, or `verification_failed`. Do not retry a stopped task. Re-read the
persisted task and report only its final stored state.
