# Douyin Benchmark Data Truth P0

## Goal

Make the benchmark-account page distinguish a completed collector run from a
complete research snapshot. Public account metrics and work interaction metrics
must flow from the reviewed MediaCrawler output into the Hermes-owned snapshot,
with missing data reported as partial instead of silently marked complete.

## Constraints

- Keep the capability in `plugins/douyin_lead`; do not add a core model tool.
- Keep the non-commercial POC cap at three works and twenty first-level
  comments per collected work.
- Never persist or return `uid`, `sec_uid`, gender, avatar, signature, IP
  location, contact information, cookies, or browser credentials.
- The MediaCrawler patch may emit only an anonymized creator hash, masked
  nickname, and public aggregate counts.
- Preserve unrelated changes in the primary worktree.

## Tasks

### 1. Normalize the collector contract

- Add a public-only creator record to the collector contract.
- Read reviewed `creator_creators_*.json` output only for creator-mode runs.
- Match the creator record to the collected works by anonymized creator hash.
- Normalize MediaCrawler's flat work metric fields:
  `liked_count`, `comment_count`, `share_count`, and `collected_count`.
- Add a reviewed source patch and checkout marker for public aggregate creator
  output.

Acceptance:

- The adapter yields one matching creator record plus bounded works/comments.
- Forbidden creator fields never appear in the record or serialized API data.
- Flat work metrics reach the benchmark item snapshot.

### 2. Compute snapshot completeness

- Count expected and available account/work metrics.
- Store completeness and sampling limits in snapshot coverage.
- Mark the snapshot/account `partial` when works are absent or any expected
  public metric is missing.
- Mark it `completed` only when the bounded snapshot is complete.

Acceptance:

- A collector run with missing account metrics is no longer shown as completed.
- Coverage explains the missing fields and the requested POC limits.

### 3. Show honest coverage in Desktop

- Display collected works against the requested work limit.
- Display collected comments against the bounded per-collected-work capacity.
- Display data completeness and missing-field count.
- Format the snapshot timestamp for readers.

Acceptance:

- The current `3 works / 58 comments` example reads as `3 / 3` and `58 / 60`.
- Partial data uses the existing partial status label.

### 4. Verify the real path

- Add collector parsing tests using the reviewed upstream JSON field names.
- Add service-level tests from raw collector records through SQLite snapshots.
- Add UI tests for coverage and partial status.
- Run the focused backend suite, shared TypeScript typecheck, Desktop
  typecheck, and focused Desktop tests.

## Out of scope

- Increasing the licensed sample cap.
- Semantic clustering or LLM-generated benchmark analysis.
- Cross-account ranking.
- Background progress/cancel support.
- Modifying a user's active MediaCrawler checkout or Hermes profile.
