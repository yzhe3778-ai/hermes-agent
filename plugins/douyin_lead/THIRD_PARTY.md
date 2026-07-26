# Third-party integration record

## MediaCrawler

- Official repository: <https://github.com/NanmiCoder/MediaCrawler>
- Reviewed commit: `0625e01a6bc717a3fc9c96d3dac7fb8957043838`
- Commit date: 2026-07-16
- Contract review date: 2026-07-18
- License: [NON-COMMERCIAL LEARNING LICENSE 1.1](https://github.com/NanmiCoder/MediaCrawler/blob/0625e01a6bc717a3fc9c96d3dac7fb8957043838/LICENSE)

Hermes does not vendor, link, or redistribute MediaCrawler source. The
`mediacrawler.py` adapter sends bounded requests to a separately installed
sidecar and converts its public output into Hermes-owned domain records. For
the non-commercial 3 × 20 POC only, Hermes ships a small reviewed source patch
at [`patches/mediacrawler-poc-cap-v1.patch`](./patches/mediacrawler-poc-cap-v1.patch).
The upstream Douyin search implementation otherwise raises every limit below
10 to a full search page and can persist more works than the requested POC.
Hermes also ships
[`patches/mediacrawler-process-status-v1.patch`](./patches/mediacrawler-process-status-v1.patch)
so a non-zero crawler exit remains `error` instead of being collapsed to `idle`.
The adapter additionally recognizes the reviewed legacy exit log, so failures
remain fail-closed while an older sidecar is being upgraded.
Douyin changed its logged-in web search from the legacy `single` endpoint to a
chunk-framed `stream` endpoint. The reviewed
[`patches/mediacrawler-douyin-search-stream-v1.patch`](./patches/mediacrawler-douyin-search-stream-v1.patch)
lets the dedicated authenticated browser issue that request and decodes only
the returned public search records. Without it, the reviewed upstream commit
can exit successfully while returning zero works for common keywords.
The reviewed
[`patches/mediacrawler-persistent-profile-v1.patch`](./patches/mediacrawler-persistent-profile-v1.patch)
routes CDP and fallback browser launches to the same Hermes-owned profile.
This keeps login state outside a replaceable or temporary MediaCrawler
checkout, without putting cookie values in Hermes config or business data.
The reviewed
[`patches/mediacrawler-douyin-navigation-v1.patch`](./patches/mediacrawler-douyin-navigation-v1.patch)
continues after the Douyin main document is committed instead of waiting for
the page's long-lived resources or script-driven DOM lifecycle to settle.
The reviewed
[`patches/mediacrawler-douyin-creator-cap-v1.patch`](./patches/mediacrawler-douyin-creator-cap-v1.patch)
applies the requested work limit to creator pagination and detail callbacks.
Without it, upstream creator mode can fetch every public work before Hermes
truncates imported results, exceeding the non-commercial POC request budget.
The reviewed
[`patches/mediacrawler-public-creator-metrics-v1.patch`](./patches/mediacrawler-public-creator-metrics-v1.patch)
replaces the upstream teaching edition's creator-storage no-op with a strict
public aggregate projection. It stores only an anonymized creator hash, masked
nickname, follower/following/favorited/work counts, and a timestamp. Gender,
avatar, signature, IP location, contact fields, raw `uid`, and raw `sec_uid`
remain excluded.
The reviewed
[`patches/mediacrawler-public-comment-identity-v1.patch`](./patches/mediacrawler-public-comment-identity-v1.patch)
adds only the public Douyin ID already shown on the commenter's profile and the
canonical public profile URL derived from `sec_uid`. The raw `uid`, cookies,
contact fields, full raw response, avatar, and unmasked nickname remain
excluded.

Hermes may start the separately installed WebUI with its checkout-local Python
environment and bind it to the configured loopback port. Process ownership is
tracked separately from crawler state: an existing healthy listener is usable
but external, and Hermes refuses to stop or restart it. The managed command and
browser profile path are never returned by the public API.

### Reviewed WebUI API contract

The following upstream files define the contract:

- [`api/main.py`](https://github.com/NanmiCoder/MediaCrawler/blob/0625e01a6bc717a3fc9c96d3dac7fb8957043838/api/main.py)
- [`api/schemas/crawler.py`](https://github.com/NanmiCoder/MediaCrawler/blob/0625e01a6bc717a3fc9c96d3dac7fb8957043838/api/schemas/crawler.py)
- [`api/routers/crawler.py`](https://github.com/NanmiCoder/MediaCrawler/blob/0625e01a6bc717a3fc9c96d3dac7fb8957043838/api/routers/crawler.py)
- [`api/routers/data.py`](https://github.com/NanmiCoder/MediaCrawler/blob/0625e01a6bc717a3fc9c96d3dac7fb8957043838/api/routers/data.py)
- [`api/services/crawler_manager.py`](https://github.com/NanmiCoder/MediaCrawler/blob/0625e01a6bc717a3fc9c96d3dac7fb8957043838/api/services/crawler_manager.py)
- [`store/douyin/__init__.py`](https://github.com/NanmiCoder/MediaCrawler/blob/0625e01a6bc717a3fc9c96d3dac7fb8957043838/store/douyin/__init__.py)

Used endpoints:

| Method | Path | Adapter use |
| --- | --- | --- |
| `GET` | `/api/health` | Sidecar reachability |
| `POST` | `/api/crawler/start` | One bounded Douyin search run |
| `GET` | `/api/crawler/status` | Global process state |
| `GET` | `/api/crawler/logs?limit=500` | Redacted incremental logs |
| `POST` | `/api/crawler/stop` | Stop the active singleton process |
| `GET` | `/api/data/files` | Snapshot JSON record counts |
| `GET` | `/api/data/files/{path}` | Read only records appended after the snapshot |

### Upstream limitations handled by the adapter

1. The API controls one global process and returns no external run ID. Hermes
   synthesizes one local ID and permits only one active run per sidecar.
2. JSON output is appended to daily files. Hermes snapshots record counts before
   start and imports only the appended slice.
3. `/api/data/files` does not list JSONL files, so the adapter explicitly requests
   `save_option=json` for the small POC.
4. The start request accepts a `cookies` field. Hermes never sends it; login state
   remains inside MediaCrawler's dedicated browser profile. The Desktop login
   action opens that reviewed profile directly and returns only a non-secret
   state such as `awaiting_user` or `verified_by_run`.
5. The reviewed upstream default is `CDP_CONNECT_EXISTING = True`, which could
   attach to a user's daily Chrome. Hermes refuses to start unless the reviewed
   checkout sets it to `False` and retains a platform-specific `USER_DATA_DIR`.
6. The Douyin store emits anonymized creator hashes and masked nicknames.
   After the reviewed public-comment-identity patch is applied, it also emits
   only the public Douyin ID shown on the profile and the canonical public
   profile URL. Internal `uid` remains excluded. Hermes refuses collection when
   the patch marker is absent.
7. The reviewed upstream search loop forces `CRAWLER_MAX_NOTES_COUNT` to at
   least 10. An unlicensed Hermes adapter therefore refuses to start unless the
   reviewed POC cap patch is present. The adapter independently truncates
   imported works and comments as a second boundary.
8. The reviewed upstream process manager resets every finished child to `idle`,
   including exit code 1. Apply the reviewed process-status patch so non-zero
   exits return `error`; the Hermes adapter also detects the terminal exit log
   for compatibility with an unpatched local sidecar.
9. Douyin's current web search response is emitted by
   `/aweme/v1/web/general/search/stream/` as multiple chunk-framed JSON
   documents. Apply the reviewed search-stream patch so the request is made by
   the dedicated logged-in browser and the bounded documents are combined.
   Hermes rejects a checkout without this marker, and a terminal crawler run
   with zero importable records is reported as `COLLECTOR_EMPTY_RESULT` rather
   than “completed 0”.
10. Apply the persistent-profile patch so both browser launch paths honor the
    Hermes-owned `HERMES_DOUYIN_PROFILE_DIR`. Hermes supplies this variable
    itself and never accepts it from the ambient process environment.
11. Apply the navigation patch so the initial Douyin page uses
    `wait_until="commit"`; waiting for the full `load` or `domcontentloaded`
    event can time out even after Douyin has returned a valid HTTP 200 page.
12. Apply the creator-cap patch so creator pagination and detail fetching stop
    at `CRAWLER_MAX_NOTES_COUNT`; import-time truncation remains a second
    boundary, not the primary request limit.
13. Apply the public-creator-metrics patch before creator research. The adapter
    requires its marker for creator mode and reads the resulting creator record
    only after matching its anonymized hash to a collected work.
14. Apply the public-comment-identity patch before comment collection. The
    adapter requires its marker for every collection mode and accepts only the
    resulting `visible_douyin_id` and public HTTPS `profile_url`; it never
    imports raw `uid` or `sec_uid` as a separate identifier.

### Commercial gate

The reviewed license permits non-commercial learning and research, prohibits
large-scale crawling, and requires written consent for commercial use. Until a
separate written authorization is recorded, the adapter accepts only explicit
POC jobs capped at 3 works and 20 first-level comments per work.
