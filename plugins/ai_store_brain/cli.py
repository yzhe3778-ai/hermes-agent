"""Read-only operator CLI for the AI Store Brain plugin."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from plugins.ai_store_brain.domain.service import (
    StoreBrainService,
    StoreBrainServiceError,
)
from plugins.ai_store_brain.domain.peers import normalize_peer_price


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

    peer_samples = commands.add_parser(
        "peer-samples", help="List sanitized public peer samples"
    )
    peer_samples.add_argument("product_id")
    peer_samples.add_argument("--limit", type=int, default=20)

    peer_import = commands.add_parser(
        "peer-import", help="Import reviewed public peer summaries from JSON"
    )
    peer_import.add_argument("product_id")
    peer_import.add_argument("--input", required=True)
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


def _load_peer_import_file(file_path: str) -> list[dict[str, Any]]:
    path = Path(file_path).expanduser().resolve()
    if not path.is_file() or path.stat().st_size > 1_000_000:
        raise StoreBrainServiceError(
            "INVALID_REQUEST", "同行样本 JSON 不存在或超过 1 MB。", status=400
        )
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        raise StoreBrainServiceError(
            "INVALID_REQUEST", "同行样本 JSON 无法读取。", status=400
        ) from None
    if not isinstance(value, list) or not 1 <= len(value) <= 5:
        raise StoreBrainServiceError(
            "INVALID_REQUEST", "每次只能导入 1 到 5 个同行样本。", status=400
        )
    allowed_keys = {
        "captured_at",
        "city",
        "distance_meters",
        "price_kind",
        "price_fen",
        "price_max_fen",
        "price_min_fen",
        "price_unit",
        "source_label",
        "source_published_at",
        "source_url",
        "store_name",
        "summary",
        "tags",
        "title",
    }
    required_keys = {
        "captured_at",
        "source_label",
        "source_url",
        "store_name",
        "summary",
        "tags",
        "title",
    }
    samples: list[dict[str, Any]] = []
    for item in value:
        if (
            not isinstance(item, dict)
            or set(item) - allowed_keys
            or not required_keys.issubset(item)
        ):
            raise StoreBrainServiceError(
                "INVALID_REQUEST",
                "同行样本字段不完整或包含未允许字段。",
                status=400,
            )
        string_limits = {
            "captured_at": 80,
            "source_label": 120,
            "source_url": 2_000,
            "store_name": 120,
            "summary": 500,
            "title": 240,
        }
        if any(
            not isinstance(item[key], str)
            or not item[key].strip()
            or len(item[key]) > limit
            for key, limit in string_limits.items()
        ):
            raise StoreBrainServiceError(
                "INVALID_REQUEST", "同行样本文本字段不符合要求。", status=400
            )
        try:
            captured_at = datetime.fromisoformat(
                item["captured_at"].replace("Z", "+00:00")
            )
        except ValueError:
            captured_at = None
        if captured_at is None or captured_at.tzinfo is None:
            raise StoreBrainServiceError(
                "INVALID_REQUEST", "同行样本 captured_at 必须包含时区。", status=400
            )
        if item.get("source_published_at") is not None:
            if not isinstance(item["source_published_at"], str):
                raise StoreBrainServiceError(
                    "INVALID_REQUEST", "同行样本来源日期不符合要求。", status=400
                )
            try:
                source_published_at = datetime.fromisoformat(
                    item["source_published_at"].replace("Z", "+00:00")
                )
            except ValueError:
                source_published_at = None
            if source_published_at is None or source_published_at.tzinfo is None:
                raise StoreBrainServiceError(
                    "INVALID_REQUEST", "同行样本来源日期必须包含时区。", status=400
                )
        if item.get("city") is not None and (
            not isinstance(item["city"], str) or len(item["city"]) > 80
        ):
            raise StoreBrainServiceError(
                "INVALID_REQUEST", "同行样本城市不符合要求。", status=400
            )
        for key, maximum in (
            ("distance_meters", 1_000_000),
            ("price_fen", 1_000_000_000),
            ("price_min_fen", 1_000_000_000),
            ("price_max_fen", 1_000_000_000),
        ):
            number = item.get(key)
            if number is not None and (
                not isinstance(number, int)
                or isinstance(number, bool)
                or number < 0
                or number > maximum
            ):
                raise StoreBrainServiceError(
                    "INVALID_REQUEST", f"同行样本 {key} 不符合要求。", status=400
                )
        try:
            item = normalize_peer_price(item)
        except ValueError:
            raise StoreBrainServiceError(
                "INVALID_REQUEST", "同行价格口径与金额字段不匹配。", status=400
            ) from None
        if (
            not isinstance(item["tags"], list)
            or len(item["tags"]) > 20
            or any(
                not isinstance(tag, str) or not tag.strip() or len(tag) > 80
                for tag in item["tags"]
            )
        ):
            raise StoreBrainServiceError(
                "INVALID_REQUEST", "同行样本标签不符合要求。", status=400
            )
        samples.append(item)
    return samples


def ai_store_brain_command(args: argparse.Namespace) -> int:
    action = getattr(args, "store_brain_action", None)
    if not action:
        print(
            "Usage: hermes ai-store-brain "
            "{status|products|overview|diagnoses|diagnose|patrol|peer-samples|peer-import}"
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
        elif action == "peer-samples":
            _print(
                service.list_peer_samples(
                    workspace_id,
                    product_id=args.product_id,
                    cursor=None,
                    limit=max(1, min(int(args.limit), 100)),
                )
            )
        elif action == "peer-import":
            imported = []
            for sample in _load_peer_import_file(args.input):
                imported.append(
                    service.create_peer_sample(
                        workspace_id,
                        {**sample, "product_id": args.product_id},
                    )
                )
            _print({"items": imported, "imported": len(imported)})
        else:
            return 2
        return 0
    except StoreBrainServiceError as error:
        _print({"code": error.code, "message": str(error), "retryable": False})
        return 1
