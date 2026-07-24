"""Agent-facing, local CLI for Hermes enterprise lead workflow callbacks.

This module deliberately bypasses the Desktop HTTP session-token boundary.
It is invoked by a Hermes agent through its existing terminal tool and writes
only to the active ``HERMES_HOME`` lead-agent state directory.
"""

from __future__ import annotations

import argparse
import json
from typing import Any

from .service import (
    feishu_payload,
    get_job,
    record_feishu_agent_sync,
    record_outreach_event,
    record_research_event,
)


def _json(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)

    show = subcommands.add_parser("show", help="Show one lead job")
    show.add_argument("job_id")

    event = subcommands.add_parser("record-research", help="Record an Agent research event")
    event.add_argument("job_id")
    event.add_argument("--type", dest="event_type", choices=("started", "progress", "completed", "failed"), required=True)
    event.add_argument("--detail", default="")
    event.add_argument("--dataset-path", default="")

    outreach = subcommands.add_parser("record-outreach", help="Record a verified Gmail outreach event")
    outreach.add_argument("job_id")
    outreach.add_argument("--company", required=True)
    outreach.add_argument("--type", dest="event_type", choices=("sent", "replied", "bounced", "opted_out", "no_reply"), required=True)
    outreach.add_argument("--detail", required=True)
    outreach.add_argument("--thread-url", default="")

    payload = subcommands.add_parser("feishu-payload", help="Print approved lead payload for Feishu sync")
    payload.add_argument("job_id")

    sync = subcommands.add_parser("record-feishu-sync", help="Persist Feishu sync results from JSON")
    sync.add_argument("job_id")
    sync.add_argument("--records-json", required=True, help="JSON array of company sync records")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)

    if args.command == "show":
        _json(get_job(args.job_id))
        return 0
    if args.command == "record-research":
        _json(
            record_research_event(
                args.job_id,
                event_type=args.event_type,
                detail=args.detail,
                dataset_path=args.dataset_path,
            )
        )
        return 0
    if args.command == "record-outreach":
        _json(
            record_outreach_event(
                args.job_id,
                company_name=args.company,
                event_type=args.event_type,
                detail=args.detail,
                thread_url=args.thread_url,
            )
        )
        return 0
    if args.command == "feishu-payload":
        _json(feishu_payload(args.job_id))
        return 0
    if args.command == "record-feishu-sync":
        records = json.loads(args.records_json)
        if not isinstance(records, list):
            raise ValueError("--records-json 必须是 JSON 数组")
        _json(record_feishu_agent_sync(args.job_id, [item for item in records if isinstance(item, dict)]))
        return 0
    raise AssertionError(f"unknown command: {args.command}")


if __name__ == "__main__":
    raise SystemExit(main())
