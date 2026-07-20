"""Ingest one compiled Electron snapshot into a caller-owned isolated database."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from plugins.ai_store_brain.dashboard.plugin_api import ReadSnapshot, _snapshot_payload
from plugins.ai_store_brain.domain.service import StoreBrainService
from plugins.ai_store_brain.storage.database import StoreBrainDatabase


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", required=True, type=Path)
    parser.add_argument("--snapshot", required=True, type=Path)
    args = parser.parse_args()

    snapshot = ReadSnapshot.model_validate(
        json.loads(args.snapshot.read_text(encoding="utf-8"))
    )
    payload = _snapshot_payload(snapshot)
    store_id = payload["selected_store_id"]
    metric_range = (
        payload["store_metrics"][0]["range"]
        if payload["store_metrics"]
        else {
            "from": payload["captured_at"],
            "timezone": "Asia/Shanghai",
            "to": payload["captured_at"],
        }
    )
    service = StoreBrainService(StoreBrainDatabase(args.database))
    run = service.create_sync_run(
        "real-e2e",
        store_id=store_id,
        range_from=metric_range["from"],
        range_to=metric_range["to"],
        timezone=metric_range["timezone"],
        resources=["account", "stores", "products", "business_metrics"],
    )
    completed = service.ingest_snapshot("real-e2e", run["id"], payload)
    connection = service.connection("real-e2e")
    overview = service.overview(
        "real-e2e", store_id=store_id, range_value=metric_range
    )
    print(
        json.dumps(
            {
                "businessMetricsCapability": connection["capabilities"][
                    "canReadBusinessMetrics"
                ],
                "databaseExists": args.database.is_file(),
                "evidenceCount": len(
                    overview["grossMerchandiseValueFen"]["evidenceIds"]
                ),
                "overview": {
                    "grossMerchandiseValueFen": overview[
                        "grossMerchandiseValueFen"
                    ]["value"],
                    "orders": overview["orders"]["value"],
                    "refundAmountFen": overview["refundAmountFen"]["value"],
                    "verifiedAmountFen": overview["verifiedAmountFen"]["value"],
                    "verifiedOrders": overview["verifiedOrders"]["value"],
                    "visitors": overview["visitors"]["value"],
                },
                "productCount": len(payload["products"]),
                "status": completed["status"],
                "storeLabel": connection["selectedStore"]["name"],
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
