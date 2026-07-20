"""Read-only operator CLI for the AI Store Brain plugin."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime, timedelta
from typing import Any

from plugins.ai_store_brain.domain.service import (
    StoreBrainService,
    StoreBrainServiceError,
)


def register_cli(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--workspace", default="local-default", help=argparse.SUPPRESS)
    commands = parser.add_subparsers(dest="store_brain_action")
    commands.add_parser("status", help="Show the sanitized connection summary")

    products = commands.add_parser("products", help="List synchronized products")
    products.add_argument("--store-id", default="")
    products.add_argument("--limit", type=int, default=50)

    overview = commands.add_parser("overview", help="Show aggregate authorized KPIs")
    overview.add_argument("--store-id", default="")
    overview.add_argument("--days", type=int, default=7)

    diagnoses = commands.add_parser("diagnoses", help="List the latest diagnoses")
    diagnoses.add_argument("product_id")

    diagnose = commands.add_parser("diagnose", help="Regenerate local diagnoses")
    diagnose.add_argument("product_id")

    patrol = commands.add_parser("patrol", help="Run a local read-only patrol")
    patrol.add_argument("--store-id", default="")
    parser.set_defaults(func=ai_store_brain_command)


def _selected_store_id(service: StoreBrainService, workspace_id: str) -> str:
    connection = service.connection(workspace_id)
    selected = connection.get("selectedStore")
    if not selected:
        raise StoreBrainServiceError(
            "NOT_FOUND", "尚未同步并选择抖音来客门店。", status=404
        )
    return str(selected["id"])


def _print(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True))


def ai_store_brain_command(args: argparse.Namespace) -> int:
    action = getattr(args, "store_brain_action", None)
    if not action:
        print(
            "Usage: hermes ai-store-brain "
            "{status|products|overview|diagnoses|diagnose|patrol}"
        )
        return 2

    service = StoreBrainService()
    workspace_id = str(getattr(args, "workspace", "local-default"))
    try:
        if action == "status":
            _print(service.connection(workspace_id))
        elif action == "products":
            store_id = str(getattr(args, "store_id", "")) or _selected_store_id(
                service, workspace_id
            )
            _print(
                service.list_products(
                    workspace_id,
                    store_id=store_id,
                    cursor=None,
                    limit=max(1, min(int(args.limit), 100)),
                )
            )
        elif action == "overview":
            store_id = str(getattr(args, "store_id", "")) or _selected_store_id(
                service, workspace_id
            )
            days = max(1, min(int(args.days), 90))
            range_to = datetime.now(UTC)
            range_from = range_to - timedelta(days=days)
            _print(
                service.overview(
                    workspace_id,
                    store_id=store_id,
                    range_value={
                        "from": range_from.isoformat().replace("+00:00", "Z"),
                        "timezone": "Asia/Shanghai",
                        "to": range_to.isoformat().replace("+00:00", "Z"),
                    },
                )
            )
        elif action == "diagnoses":
            _print(
                service.list_diagnoses(
                    workspace_id, args.product_id, cursor=None, limit=100
                )
            )
        elif action == "diagnose":
            _print(service.regenerate_diagnoses(workspace_id, args.product_id))
        elif action == "patrol":
            store_id = str(getattr(args, "store_id", "")) or _selected_store_id(
                service, workspace_id
            )
            _print(service.start_patrol(workspace_id, store_id))
        else:
            return 2
        return 0
    except StoreBrainServiceError as error:
        _print({"code": error.code, "message": str(error), "retryable": False})
        return 1
