"""M0 connection, sync, product and overview service."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import secrets
import sqlite3
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import perf_counter
from typing import Any, Callable

from hermes_constants import get_hermes_home

from plugins.ai_store_brain.adapters.dreamina import (
    DreaminaAdapterError,
    DreaminaCliAdapter,
)
from plugins.ai_store_brain.adapters.image_provider import (
    ImageGenerationResult,
    ImageProvider,
    ImageProviderError,
)
from plugins.ai_store_brain.adapters.yunwu import YunwuImageProvider
from plugins.ai_store_brain.adapters.cron import HermesCronAdapter
from plugins.ai_store_brain.domain.diagnostics import diagnose_product
from plugins.ai_store_brain.domain.peers import (
    is_public_https_url,
    normalize_peer_price,
    quality_score,
    synthesize_comparison,
)
from plugins.ai_store_brain.domain.plans import validate_changes
from plugins.ai_store_brain.storage.database import StoreBrainDatabase


SYNC_RESOURCES = ("account", "stores", "products", "business_metrics")
STRATEGY_DEFAULTS: dict[str, Any] = {
    "expected_direction": "increase",
    "risk_note": "先验证单一变量，异常时进入回滚审批",
    "rollback_point": "恢复执行前已验证线上快照",
    "stop_condition": "转化或订单连续两天下降且毛利恶化时停止",
    "suggested_experiment_days": 7,
    "target_metric": "conversion_rate",
}
OWNED_ASSET_MAX_BYTES = 8 * 1024 * 1024
GENERATED_ASSET_MAX_BYTES = 8 * 1024 * 1024
IMAGE_PROMPT_FACT_TERMS = (
    "龙虾",
    "海鲜",
    "牛排",
    "无限",
    "免费",
    "赠送",
    "第一",
    "百分百",
)


class StoreBrainServiceError(RuntimeError):
    def __init__(
        self, code: str, message: str, *, status: int, retryable: bool = False
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status = status
        self.retryable = retryable


def _iso_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _product_id(store_id: str, platform_product_id: str) -> str:
    digest = hashlib.sha256(f"{store_id}:{platform_product_id}".encode()).hexdigest()
    return f"product_{digest[:24]}"


def _content_fingerprint(content: dict[str, Any]) -> str:
    canonical = json.dumps(
        content, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def _stored_product_content_to_api(content: dict[str, Any]) -> dict[str, Any]:
    """Normalize legacy sync snapshots and newer execution snapshots at the API boundary."""
    return {
        "benefits": content.get("benefits", []),
        "coverImageUrl": content.get("coverImageUrl", content.get("cover_image_url")),
        "description": content.get("description", ""),
        "priceFen": content.get("priceFen", content.get("price_fen")),
        "tags": content.get("tags", []),
        "title": content.get("title", ""),
    }


def _evidence_id(kind: str, *parts: str) -> str:
    digest = hashlib.sha256(":".join((kind, *parts)).encode()).hexdigest()
    return f"evidence_{digest[:24]}"


def _parse_datetime(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _image_format(payload: bytes) -> tuple[str, str] | None:
    if payload.startswith(b"\x89PNG\r\n\x1a\n"):
        return ("image/png", ".png")
    if payload.startswith(b"\xff\xd8\xff"):
        return ("image/jpeg", ".jpg")
    if len(payload) >= 12 and payload[:4] == b"RIFF" and payload[8:12] == b"WEBP":
        return ("image/webp", ".webp")
    return None


def _normalized_strategy(
    value: dict[str, Any] | None, base: dict[str, Any] | None = None
) -> dict[str, Any]:
    strategy = {**STRATEGY_DEFAULTS, **(base or {}), **(value or {})}
    if strategy["target_metric"] not in {
        "gmv",
        "orders",
        "conversion_rate",
        "unit_price",
    }:
        raise StoreBrainServiceError(
            "INVALID_REQUEST", "目标指标不受支持。", status=400
        )
    if strategy["expected_direction"] not in {"decrease", "increase", "maintain"}:
        raise StoreBrainServiceError(
            "INVALID_REQUEST", "预期方向不受支持。", status=400
        )
    days = int(strategy["suggested_experiment_days"])
    if days < 1 or days > 90:
        raise StoreBrainServiceError(
            "INVALID_REQUEST", "建议实验周期必须在 1 到 90 天之间。", status=400
        )
    strategy["suggested_experiment_days"] = days
    for field in ("risk_note", "rollback_point", "stop_condition"):
        strategy[field] = str(strategy[field]).strip()
        if not strategy[field]:
            raise StoreBrainServiceError(
                "INVALID_REQUEST", "方案策略说明不能为空。", status=400
            )
    return strategy


def default_database() -> StoreBrainDatabase:
    return StoreBrainDatabase(
        get_hermes_home() / "ai-store-brain" / "ai_store_brain.db"
    )


class StoreBrainService:
    def __init__(
        self,
        database: StoreBrainDatabase | None = None,
        *,
        dreamina: DreaminaCliAdapter | None = None,
        image_provider: ImageProvider | None = None,
        cron: HermesCronAdapter | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.database = database or default_database()
        self.dreamina = dreamina or DreaminaCliAdapter()
        self.image_provider = image_provider or YunwuImageProvider()
        self.cron = cron or HermesCronAdapter()
        self.clock = clock

    def initialize(self) -> None:
        self.database.initialize()

    def health(self) -> dict[str, Any]:
        try:
            self.initialize()
            database = "ready"
        except Exception:
            database = "blocked"
        overall = "ready" if database == "ready" else "blocked"
        return {
            "connection": "degraded",
            "database": database,
            "dreamina": self.dreamina.health(),
            "imageProvider": self.image_provider.health(),
            "overall": overall,
            "version": "0.1.0",
        }

    def connection(self, workspace_id: str) -> dict[str, Any]:
        self.initialize()
        with self.database.connection() as conn:
            row = conn.execute(
                """
                SELECT a.id account_id, a.display_name, a.masked_identity,
                       s.id store_id, s.name store_name, s.city, s.status, s.freshness_at,
                       EXISTS(
                           SELECT 1 FROM product_metrics pm
                           JOIN products p
                             ON p.workspace_id = pm.workspace_id AND p.id = pm.product_id
                           WHERE pm.workspace_id = s.workspace_id AND p.store_id = s.id
                       ) OR EXISTS(
                           SELECT 1 FROM store_metrics sm
                           WHERE sm.workspace_id = s.workspace_id AND sm.store_id = s.id
                       ) metrics_available
                FROM stores s
                JOIN accounts a ON a.workspace_id = s.workspace_id AND a.id = s.account_id
                WHERE s.workspace_id = ? AND s.selected = 1
                LIMIT 1
                """,
                (workspace_id,),
            ).fetchone()
        if row is None:
            return {
                "account": None,
                "capabilities": self._capabilities(False),
                "connectedAt": None,
                "lastVerifiedAt": None,
                "selectedStore": None,
                "state": "disconnected",
                "statusMessage": "尚未同步抖音来客账号与门店。",
            }
        return {
            "account": {
                "displayName": row["display_name"],
                "id": row["account_id"],
                "maskedIdentity": row["masked_identity"],
            },
            "capabilities": self._capabilities(
                True, business_metrics=bool(row["metrics_available"])
            ),
            "connectedAt": row["freshness_at"],
            "lastVerifiedAt": row["freshness_at"],
            "selectedStore": {
                "accountId": row["account_id"],
                "city": row["city"],
                "id": row["store_id"],
                "name": row["store_name"],
                "status": row["status"],
            },
            "state": "connected",
            "statusMessage": "账号、门店和商品只读数据已验证。",
        }

    def create_sync_run(
        self,
        workspace_id: str,
        *,
        store_id: str,
        range_from: str,
        range_to: str,
        timezone: str,
        resources: list[str],
    ) -> dict[str, Any]:
        self.initialize()
        if not resources or any(
            resource not in SYNC_RESOURCES for resource in resources
        ):
            raise StoreBrainServiceError(
                "INVALID_REQUEST", "同步资源不受支持。", status=400
            )
        sync_run_id = f"sync_{uuid.uuid4().hex}"
        created_at = _iso_now()
        with self.database.transaction() as conn:
            active = conn.execute(
                "SELECT id FROM sync_runs WHERE workspace_id = ? AND status IN ('queued', 'running')",
                (workspace_id,),
            ).fetchone()
            if active:
                raise StoreBrainServiceError(
                    "SYNC_ALREADY_RUNNING", "当前门店已有同步任务。", status=409
                )
            conn.execute(
                """
                INSERT INTO sync_runs(
                    id, workspace_id, store_id, range_from, range_to, timezone,
                    resources_json, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'queued', ?)
                """,
                (
                    sync_run_id,
                    workspace_id,
                    store_id,
                    range_from,
                    range_to,
                    timezone,
                    json.dumps(resources),
                    created_at,
                ),
            )
            conn.executemany(
                "INSERT INTO sync_resource_results(sync_run_id, resource, status) VALUES (?, ?, 'pending')",
                [(sync_run_id, resource) for resource in resources],
            )
        return self.get_sync_run(workspace_id, sync_run_id)

    def ingest_snapshot(
        self, workspace_id: str, sync_run_id: str, snapshot: dict[str, Any]
    ) -> dict[str, Any]:
        self.initialize()
        with self.database.transaction() as conn:
            run = self._sync_row(conn, workspace_id, sync_run_id)
            if run["status"] in {"succeeded", "partial"}:
                return self._sync_to_dict(conn, run)
            if run["status"] not in {"queued", "running"}:
                raise StoreBrainServiceError(
                    "INVALID_STATE_TRANSITION", "当前同步任务不能接收数据。", status=409
                )

            started_at = run["started_at"] or _iso_now()
            conn.execute(
                "UPDATE sync_runs SET status = 'running', started_at = ? WHERE id = ?",
                (started_at, sync_run_id),
            )
            captured_at = snapshot["captured_at"]
            account = snapshot["account"]
            conn.execute(
                """
                INSERT INTO accounts(workspace_id, id, display_name, masked_identity, freshness_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(workspace_id, id) DO UPDATE SET
                    display_name = excluded.display_name,
                    masked_identity = excluded.masked_identity,
                    freshness_at = excluded.freshness_at
                """,
                (
                    workspace_id,
                    account["id"],
                    account["display_name"],
                    account.get("masked_identity"),
                    captured_at,
                ),
            )

            for store in snapshot["stores"]:
                conn.execute(
                    """
                    INSERT INTO stores(
                        workspace_id, id, account_id, name, city, status, selected, freshness_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(workspace_id, id) DO UPDATE SET
                        account_id = excluded.account_id,
                        name = excluded.name,
                        city = excluded.city,
                        status = excluded.status,
                        selected = excluded.selected,
                        freshness_at = excluded.freshness_at
                    """,
                    (
                        workspace_id,
                        store["id"],
                        account["id"],
                        store["name"],
                        store.get("city"),
                        store["status"],
                        1 if store["id"] == snapshot["selected_store_id"] else 0,
                        captured_at,
                    ),
                )
            conn.execute(
                "UPDATE stores SET selected = 0 WHERE workspace_id = ? AND id != ?",
                (workspace_id, snapshot["selected_store_id"]),
            )

            products_written = 0
            for product in snapshot["products"]:
                content = product["content"]
                fingerprint = _content_fingerprint(content)
                product_id = _product_id(
                    product["store_id"], product["platform_product_id"]
                )
                conn.execute(
                    """
                    INSERT INTO products(
                        workspace_id, id, store_id, platform_product_id, title, description,
                        cover_image_url, tags_json, benefits_json, price_fen,
                        platform_displayed_sales, status, content_fingerprint,
                        freshness_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(workspace_id, store_id, platform_product_id) DO UPDATE SET
                        title = excluded.title,
                        description = excluded.description,
                        cover_image_url = excluded.cover_image_url,
                        tags_json = excluded.tags_json,
                        benefits_json = excluded.benefits_json,
                        price_fen = excluded.price_fen,
                        platform_displayed_sales = excluded.platform_displayed_sales,
                        status = excluded.status,
                        content_fingerprint = excluded.content_fingerprint,
                        freshness_at = excluded.freshness_at,
                        updated_at = excluded.updated_at
                    """,
                    (
                        workspace_id,
                        product_id,
                        product["store_id"],
                        product["platform_product_id"],
                        content["title"],
                        content["description"],
                        content.get("cover_image_url"),
                        json.dumps(content["tags"], ensure_ascii=False),
                        json.dumps(content["benefits"], ensure_ascii=False),
                        content["price_fen"],
                        product.get("platform_displayed_sales"),
                        product["status"],
                        fingerprint,
                        captured_at,
                        captured_at,
                    ),
                )
                conn.execute(
                    """
                    INSERT OR IGNORE INTO product_versions(
                        id, workspace_id, product_id, fingerprint, content_json, captured_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        f"version_{uuid.uuid4().hex}",
                        workspace_id,
                        product_id,
                        fingerprint,
                        json.dumps(content, ensure_ascii=False, sort_keys=True),
                        captured_at,
                    ),
                )
                product_evidence_id = _evidence_id(
                    "product", workspace_id, product_id, fingerprint
                )
                conn.execute(
                    """
                    INSERT OR REPLACE INTO evidence_refs(
                        id, workspace_id, entity_type, entity_id, source,
                        label, captured_at, payload_json
                    ) VALUES (?, ?, 'product', ?, 'douyin_life', ?, ?, ?)
                    """,
                    (
                        product_evidence_id,
                        workspace_id,
                        product_id,
                        f"商品快照：{content['title']}",
                        captured_at,
                        json.dumps(
                            {
                                "contentFingerprint": fingerprint,
                                "platformDisplayedSales": product.get(
                                    "platform_displayed_sales"
                                ),
                                "platformProductId": product["platform_product_id"],
                                "priceFen": content["price_fen"],
                                "status": product["status"],
                            },
                            ensure_ascii=False,
                            sort_keys=True,
                        ),
                    ),
                )
                products_written += 1

            metrics_written = 0
            for metric in snapshot["metrics"]:
                product_id = _product_id(
                    metric["store_id"], metric["platform_product_id"]
                )
                product_exists = conn.execute(
                    """
                    SELECT 1 FROM products
                    WHERE workspace_id = ? AND id = ? AND store_id = ?
                    """,
                    (workspace_id, product_id, metric["store_id"]),
                ).fetchone()
                if product_exists is None:
                    continue
                range_value = metric["range"]
                conn.execute(
                    """
                    INSERT INTO product_metrics(
                        workspace_id, product_id, range_from, range_to, timezone,
                        gmv_fen, orders, visitors, impressions, refunds,
                        unit_price_fen, conversion_rate, freshness_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(workspace_id, product_id, range_from, range_to) DO UPDATE SET
                        timezone = excluded.timezone,
                        gmv_fen = excluded.gmv_fen,
                        orders = excluded.orders,
                        visitors = excluded.visitors,
                        impressions = excluded.impressions,
                        refunds = excluded.refunds,
                        unit_price_fen = excluded.unit_price_fen,
                        conversion_rate = excluded.conversion_rate,
                        freshness_at = excluded.freshness_at
                    """,
                    (
                        workspace_id,
                        product_id,
                        range_value["from"],
                        range_value["to"],
                        range_value["timezone"],
                        metric.get("gross_merchandise_value_fen"),
                        metric.get("orders"),
                        metric.get("visitors"),
                        metric.get("impressions"),
                        metric.get("refunds"),
                        metric.get("unit_price_fen"),
                        metric.get("conversion_rate"),
                        captured_at,
                    ),
                )
                metric_evidence_id = _evidence_id(
                    "metric",
                    workspace_id,
                    product_id,
                    range_value["from"],
                    range_value["to"],
                )
                conn.execute(
                    """
                    INSERT OR REPLACE INTO evidence_refs(
                        id, workspace_id, entity_type, entity_id, source,
                        label, captured_at, payload_json
                    ) VALUES (?, ?, 'product_metric', ?, 'douyin_life', ?, ?, ?)
                    """,
                    (
                        metric_evidence_id,
                        workspace_id,
                        product_id,
                        "生意经商品经营指标",
                        captured_at,
                        json.dumps(
                            {
                                "range": range_value,
                                "values": {
                                    "conversionRate": metric.get("conversion_rate"),
                                    "grossMerchandiseValueFen": metric.get(
                                        "gross_merchandise_value_fen"
                                    ),
                                    "impressions": metric.get("impressions"),
                                    "orders": metric.get("orders"),
                                    "refunds": metric.get("refunds"),
                                    "unitPriceFen": metric.get("unit_price_fen"),
                                    "visitors": metric.get("visitors"),
                                },
                            },
                            ensure_ascii=False,
                            sort_keys=True,
                        ),
                    ),
                )
                metrics_written += 1

            for metric in snapshot.get("store_metrics", []):
                range_value = metric["range"]
                conn.execute(
                    """
                    INSERT INTO store_metrics(
                        workspace_id, store_id, range_from, range_to, timezone,
                        source_range_label, gmv_fen, gmv_change_rate, orders,
                        orders_change_rate, verified_amount_fen,
                        verified_amount_change_rate, verified_orders,
                        verified_orders_change_rate, refund_amount_fen,
                        refund_amount_change_rate, visitors, platform_updated_label,
                        freshness_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(workspace_id, store_id, range_from, range_to) DO UPDATE SET
                        timezone = excluded.timezone,
                        source_range_label = excluded.source_range_label,
                        gmv_fen = excluded.gmv_fen,
                        gmv_change_rate = excluded.gmv_change_rate,
                        orders = excluded.orders,
                        orders_change_rate = excluded.orders_change_rate,
                        verified_amount_fen = excluded.verified_amount_fen,
                        verified_amount_change_rate = excluded.verified_amount_change_rate,
                        verified_orders = excluded.verified_orders,
                        verified_orders_change_rate = excluded.verified_orders_change_rate,
                        refund_amount_fen = excluded.refund_amount_fen,
                        refund_amount_change_rate = excluded.refund_amount_change_rate,
                        visitors = excluded.visitors,
                        platform_updated_label = excluded.platform_updated_label,
                        freshness_at = excluded.freshness_at
                    """,
                    (
                        workspace_id,
                        metric["store_id"],
                        range_value["from"],
                        range_value["to"],
                        range_value["timezone"],
                        metric["source_range_label"],
                        metric.get("gross_merchandise_value_fen"),
                        metric.get("gross_merchandise_value_change_rate"),
                        metric.get("orders"),
                        metric.get("orders_change_rate"),
                        metric.get("verified_amount_fen"),
                        metric.get("verified_amount_change_rate"),
                        metric.get("verified_orders"),
                        metric.get("verified_orders_change_rate"),
                        metric.get("refund_amount_fen"),
                        metric.get("refund_amount_change_rate"),
                        metric.get("visitors"),
                        metric.get("platform_updated_label"),
                        captured_at,
                    ),
                )
                metric_evidence_id = _evidence_id(
                    "store_metric",
                    workspace_id,
                    metric["store_id"],
                    range_value["from"],
                    range_value["to"],
                )
                conn.execute(
                    """
                    INSERT OR REPLACE INTO evidence_refs(
                        id, workspace_id, entity_type, entity_id, source,
                        label, captured_at, payload_json
                    ) VALUES (?, ?, 'store_metric', ?, 'douyin_life', ?, ?, ?)
                    """,
                    (
                        metric_evidence_id,
                        workspace_id,
                        metric["store_id"],
                        "抖音来客门店经营指标",
                        captured_at,
                        json.dumps(
                            {
                                "platformUpdatedLabel": metric.get(
                                    "platform_updated_label"
                                ),
                                "range": range_value,
                                "sourceRangeLabel": metric["source_range_label"],
                                "values": {
                                    "grossMerchandiseValueFen": metric.get(
                                        "gross_merchandise_value_fen"
                                    ),
                                    "orders": metric.get("orders"),
                                    "refundAmountFen": metric.get("refund_amount_fen"),
                                    "verifiedAmountFen": metric.get(
                                        "verified_amount_fen"
                                    ),
                                    "verifiedOrders": metric.get("verified_orders"),
                                    "visitors": metric.get("visitors"),
                                },
                            },
                            ensure_ascii=False,
                            sort_keys=True,
                        ),
                    ),
                )
                metrics_written += 1

            resources = json.loads(run["resources_json"])
            counts = {
                "account": (1, 1),
                "stores": (len(snapshot["stores"]), len(snapshot["stores"])),
                "products": (len(snapshot["products"]), products_written),
                "business_metrics": (
                    len(snapshot["metrics"]) + len(snapshot.get("store_metrics", [])),
                    metrics_written,
                ),
            }
            partial = False
            for resource in resources:
                read_count, write_count = counts[resource]
                resource_status = "succeeded"
                error_code = None
                error_message = None
                if resource == "business_metrics" and read_count == 0:
                    partial = True
                    metric_state = snapshot.get("business_metrics_status", {}).get(
                        "state", "not_authorized"
                    )
                    if metric_state == "unavailable":
                        resource_status = "failed"
                        error_code = "PLATFORM_READ_FAILED"
                        error_message = "抖音来客经营数据暂时读取失败，可稍后重试。"
                    else:
                        resource_status = "skipped"
                        error_code = "CAPABILITY_NOT_ALLOWED"
                        error_message = "生意经尚未授权登录，未同步经营指标。"
                conn.execute(
                    """
                    UPDATE sync_resource_results
                    SET status = ?, records_read = ?, records_written = ?,
                        error_code = ?, error_message = ?
                    WHERE sync_run_id = ? AND resource = ?
                    """,
                    (
                        resource_status,
                        read_count,
                        write_count,
                        error_code,
                        error_message,
                        sync_run_id,
                        resource,
                    ),
                )

            completed_at = _iso_now()
            final_status = "partial" if partial else "succeeded"
            conn.execute(
                "UPDATE sync_runs SET status = ?, completed_at = ? WHERE id = ?",
                (final_status, completed_at, sync_run_id),
            )
            conn.execute(
                """
                INSERT INTO audit_events(
                    id, workspace_id, action, entity_type, entity_id,
                    outcome, summary, created_at
                ) VALUES (?, ?, 'sync.ingest', 'sync_run', ?, 'success', ?, ?)
                """,
                (
                    f"audit_{uuid.uuid4().hex}",
                    workspace_id,
                    sync_run_id,
                    f"只读同步 {products_written} 个商品、{metrics_written} 组经营指标。",
                    completed_at,
                ),
            )
            run = self._sync_row(conn, workspace_id, sync_run_id)
            return self._sync_to_dict(conn, run)

    def get_sync_run(self, workspace_id: str, sync_run_id: str) -> dict[str, Any]:
        self.initialize()
        with self.database.connection() as conn:
            return self._sync_to_dict(
                conn, self._sync_row(conn, workspace_id, sync_run_id)
            )

    def list_stores(self, workspace_id: str) -> list[dict[str, Any]]:
        self.initialize()
        with self.database.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM stores WHERE workspace_id = ? ORDER BY selected DESC, name",
                (workspace_id,),
            ).fetchall()
        return [
            {
                "accountId": row["account_id"],
                "city": row["city"],
                "id": row["id"],
                "name": row["name"],
                "status": row["status"],
            }
            for row in rows
        ]

    def select_store(self, workspace_id: str, store_id: str) -> dict[str, Any]:
        self.initialize()
        with self.database.transaction() as conn:
            row = conn.execute(
                "SELECT id FROM stores WHERE workspace_id = ? AND id = ?",
                (workspace_id, store_id),
            ).fetchone()
            if row is None:
                raise StoreBrainServiceError("NOT_FOUND", "门店不存在。", status=404)
            conn.execute(
                "UPDATE stores SET selected = CASE WHEN id = ? THEN 1 ELSE 0 END WHERE workspace_id = ?",
                (store_id, workspace_id),
            )
        return self.connection(workspace_id)

    def list_products(
        self,
        workspace_id: str,
        *,
        store_id: str,
        limit: int,
        cursor: str | None = None,
        query: str | None = None,
        status: str | None = None,
    ) -> dict[str, Any]:
        self.initialize()
        clauses = ["workspace_id = ?", "store_id = ?"]
        params: list[Any] = [workspace_id, store_id]
        if cursor:
            clauses.append("id > ?")
            params.append(cursor)
        if query:
            clauses.append("(title LIKE ? OR platform_product_id LIKE ?)")
            params.extend([f"%{query}%", f"%{query}%"])
        if status:
            clauses.append("status = ?")
            params.append(status)
        params.append(limit + 1)
        with self.database.connection() as conn:
            rows = conn.execute(
                f"SELECT * FROM products WHERE {' AND '.join(clauses)} ORDER BY id LIMIT ?",
                params,
            ).fetchall()
            items = [
                self._product_to_dict(
                    row, self._latest_metric_row(conn, workspace_id, row["id"])
                )
                for row in rows[:limit]
            ]
        has_more = len(rows) > limit
        return {
            "items": items,
            "nextCursor": items[-1]["id"] if has_more and items else None,
        }

    def get_product(self, workspace_id: str, product_id: str) -> dict[str, Any]:
        self.initialize()
        with self.database.connection() as conn:
            row = conn.execute(
                "SELECT * FROM products WHERE workspace_id = ? AND id = ?",
                (workspace_id, product_id),
            ).fetchone()
            metric = (
                self._latest_metric_row(conn, workspace_id, product_id)
                if row is not None
                else None
            )
        if row is None:
            raise StoreBrainServiceError("NOT_FOUND", "商品不存在。", status=404)
        return self._product_to_dict(row, metric)

    def overview(
        self, workspace_id: str, *, store_id: str, range_value: dict[str, str]
    ) -> dict[str, Any]:
        self.initialize()

        def metric_rows(
            conn: sqlite3.Connection, range_from: str, range_to: str
        ) -> list[sqlite3.Row]:
            return conn.execute(
                """
                SELECT * FROM (
                    SELECT pm.*, p.store_id,
                           ROW_NUMBER() OVER (
                               PARTITION BY pm.product_id
                               ORDER BY pm.freshness_at DESC, pm.range_to DESC
                           ) rank
                    FROM product_metrics pm
                    JOIN products p
                      ON p.workspace_id = pm.workspace_id AND p.id = pm.product_id
                    WHERE pm.workspace_id = ? AND p.store_id = ?
                      AND pm.range_from >= ? AND pm.range_to <= ?
                ) WHERE rank = 1
                """,
                (workspace_id, store_id, range_from, range_to),
            ).fetchall()

        def summarize(rows: list[sqlite3.Row], product_count: int) -> dict[str, Any]:
            evidence_ids = [
                _evidence_id(
                    "metric",
                    workspace_id,
                    row["product_id"],
                    row["range_from"],
                    row["range_to"],
                )
                for row in rows
            ]

            def total(column: str) -> int | None:
                values = [row[column] for row in rows if row[column] is not None]
                return sum(values) if values else None

            gmv = total("gmv_fen")
            orders = total("orders")
            visitors = total("visitors")
            unit_price = (
                round(gmv / orders)
                if gmv is not None and orders is not None and orders > 0
                else None
            )
            conversion_rate = (
                round(orders / visitors, 6)
                if orders is not None and visitors is not None and visitors > 0
                else None
            )
            completeness = (
                "unavailable"
                if not rows
                else "complete"
                if len(rows) >= product_count
                else "partial"
            )
            return {
                "completeness": completeness,
                "conversion_rate": conversion_rate,
                "evidence_ids": evidence_ids,
                "gmv": gmv,
                "orders": orders,
                "unit_price": unit_price,
                "visitors": visitors,
            }

        def change(current: int | None, previous: int | None) -> float | None:
            if current is None or previous is None or previous == 0:
                return None
            return round((current - previous) / previous, 6)

        range_from = _parse_datetime(range_value["from"])
        range_to = _parse_datetime(range_value["to"])
        duration = range_to - range_from
        previous_to = range_from
        previous_from = previous_to - duration
        direct_changes: dict[str, float | None] = {}
        with self.database.connection() as conn:
            freshness = conn.execute(
                "SELECT MAX(freshness_at) value FROM products WHERE workspace_id = ? AND store_id = ?",
                (workspace_id, store_id),
            ).fetchone()["value"]
            product_count = conn.execute(
                """
                SELECT COUNT(*) value FROM products
                WHERE workspace_id = ? AND store_id = ? AND status = 'active'
                """,
                (workspace_id, store_id),
            ).fetchone()["value"]
            current = summarize(
                metric_rows(conn, range_value["from"], range_value["to"]),
                product_count,
            )
            previous = summarize(
                metric_rows(
                    conn,
                    previous_from.isoformat().replace("+00:00", "Z"),
                    previous_to.isoformat().replace("+00:00", "Z"),
                ),
                product_count,
            )
            store_metric = conn.execute(
                """
                SELECT * FROM store_metrics
                WHERE workspace_id = ? AND store_id = ?
                  AND range_from = ? AND range_to = ?
                ORDER BY freshness_at DESC, range_to DESC
                LIMIT 1
                """,
                (workspace_id, store_id, range_value["from"], range_value["to"]),
            ).fetchone()
            if store_metric is not None:
                evidence_id = _evidence_id(
                    "store_metric",
                    workspace_id,
                    store_id,
                    store_metric["range_from"],
                    store_metric["range_to"],
                )
                gmv = store_metric["gmv_fen"]
                orders = store_metric["orders"]
                current = {
                    "completeness": "complete",
                    "conversion_rate": (
                        round(orders / store_metric["visitors"], 6)
                        if orders is not None
                        and store_metric["visitors"] is not None
                        and store_metric["visitors"] > 0
                        else None
                    ),
                    "evidence_ids": [evidence_id],
                    "gmv": gmv,
                    "orders": orders,
                    "refund_amount": store_metric["refund_amount_fen"],
                    "unit_price": (
                        round(gmv / orders)
                        if gmv is not None and orders is not None and orders > 0
                        else None
                    ),
                    "verified_amount": store_metric["verified_amount_fen"],
                    "verified_orders": store_metric["verified_orders"],
                    "visitors": store_metric["visitors"],
                }
                previous = {key: None for key in current}
                direct_changes = {
                    "gmv": store_metric["gmv_change_rate"],
                    "orders": store_metric["orders_change_rate"],
                    "refund_amount": store_metric["refund_amount_change_rate"],
                    "verified_amount": store_metric["verified_amount_change_rate"],
                    "verified_orders": store_metric["verified_orders_change_rate"],
                }
                gmv_rate = store_metric["gmv_change_rate"]
                orders_rate = store_metric["orders_change_rate"]
                if (
                    gmv_rate is not None
                    and orders_rate is not None
                    and orders_rate != -1
                ):
                    direct_changes["unit_price"] = round(
                        (1 + gmv_rate) / (1 + orders_rate) - 1, 6
                    )
                freshness = store_metric["freshness_at"]

        def kpi(key: str) -> dict[str, Any]:
            value = current.get(key)
            return {
                "changeRate": direct_changes.get(
                    key, change(current.get(key), previous.get(key))
                ),
                "completeness": (
                    current["completeness"] if value is not None else "unavailable"
                ),
                "evidenceIds": current["evidence_ids"],
                "value": value,
            }

        return {
            "conversionRate": kpi("conversion_rate"),
            "freshnessAt": freshness or _iso_now(),
            "grossMerchandiseValueFen": kpi("gmv"),
            "orders": kpi("orders"),
            "range": range_value,
            "refundAmountFen": kpi("refund_amount"),
            "storeId": store_id,
            "unitPriceFen": kpi("unit_price"),
            "verifiedAmountFen": kpi("verified_amount"),
            "verifiedOrders": kpi("verified_orders"),
            "visitors": kpi("visitors"),
        }

    def list_product_versions(
        self, workspace_id: str, product_id: str
    ) -> list[dict[str, Any]]:
        self.initialize()
        with self.database.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM product_versions
                WHERE workspace_id = ? AND product_id = ?
                ORDER BY captured_at DESC
                """,
                (workspace_id, product_id),
            ).fetchall()
        return [
            {
                "capturedAt": row["captured_at"],
                "content": _stored_product_content_to_api(
                    json.loads(row["content_json"])
                ),
                "fingerprint": row["fingerprint"],
                "id": row["id"],
                "productId": row["product_id"],
            }
            for row in rows
        ]

    def regenerate_diagnoses(
        self, workspace_id: str, product_id: str
    ) -> dict[str, Any]:
        self.initialize()
        created_at = _iso_now()
        run_id = f"diagnosis_run_{uuid.uuid4().hex}"
        with self.database.transaction() as conn:
            product = conn.execute(
                "SELECT * FROM products WHERE workspace_id = ? AND id = ?",
                (workspace_id, product_id),
            ).fetchone()
            if product is None:
                raise StoreBrainServiceError("NOT_FOUND", "商品不存在。", status=404)
            metric = self._latest_metric_row(conn, workspace_id, product_id)
            evidence = conn.execute(
                """
                SELECT id FROM evidence_refs
                WHERE workspace_id = ? AND entity_id = ?
                  AND entity_type IN ('product', 'product_metric')
                ORDER BY captured_at DESC
                """,
                (workspace_id, product_id),
            ).fetchall()
            evidence_ids = [row["id"] for row in evidence]
            product_payload = dict(product)
            product_payload["tags"] = json.loads(product["tags_json"])
            product_payload["metric"] = dict(metric) if metric is not None else None
            diagnoses = diagnose_product(product_payload, evidence_ids=evidence_ids)
            conn.execute(
                """
                INSERT INTO diagnosis_runs(id, workspace_id, product_id, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (run_id, workspace_id, product_id, created_at),
            )
            conn.executemany(
                """
                INSERT OR REPLACE INTO product_diagnoses(
                    id, workspace_id, run_id, product_id, dimension, severity,
                    opportunity_score, rationale, recommendation,
                    evidence_ids_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        finding["id"],
                        workspace_id,
                        run_id,
                        product_id,
                        finding["dimension"],
                        finding["severity"],
                        finding["opportunity_score"],
                        finding["rationale"],
                        finding["recommendation"],
                        json.dumps(finding["evidence_ids"]),
                        created_at,
                    )
                    for finding in diagnoses
                ],
            )
            conn.execute(
                """
                INSERT INTO audit_events(
                    id, workspace_id, action, entity_type, entity_id,
                    outcome, summary, created_at
                ) VALUES (?, ?, 'diagnosis.generate', 'product', ?, 'success', ?, ?)
                """,
                (
                    f"audit_{uuid.uuid4().hex}",
                    workspace_id,
                    product_id,
                    f"生成 {len(diagnoses)} 条证据化诊断。",
                    created_at,
                ),
            )
        return self.list_diagnoses(workspace_id, product_id, cursor=None, limit=100)

    def list_diagnoses(
        self,
        workspace_id: str,
        product_id: str,
        *,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        self.initialize()
        params: list[Any] = [workspace_id, product_id]
        cursor_clause = ""
        if cursor:
            cursor_clause = "AND d.id > ?"
            params.append(cursor)
        params.append(limit + 1)
        with self.database.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT d.* FROM product_diagnoses d
                WHERE d.workspace_id = ? AND d.product_id = ?
                  AND d.run_id = (
                      SELECT id FROM diagnosis_runs
                      WHERE workspace_id = ? AND product_id = ?
                      ORDER BY created_at DESC LIMIT 1
                  )
                  {cursor_clause}
                ORDER BY d.opportunity_score DESC, d.id
                LIMIT ?
                """,
                [workspace_id, product_id, workspace_id, product_id, *params[2:]],
            ).fetchall()
        has_more = len(rows) > limit
        items = [self._diagnosis_to_dict(row) for row in rows[:limit]]
        return {
            "items": items,
            "nextCursor": items[-1]["id"] if has_more and items else None,
        }

    def get_evidence(self, workspace_id: str, evidence_id: str) -> dict[str, Any]:
        self.initialize()
        with self.database.connection() as conn:
            row = conn.execute(
                "SELECT * FROM evidence_refs WHERE workspace_id = ? AND id = ?",
                (workspace_id, evidence_id),
            ).fetchone()
        if row is None:
            raise StoreBrainServiceError("NOT_FOUND", "证据不存在。", status=404)
        return {
            "capturedAt": row["captured_at"],
            "id": row["id"],
            "label": row["label"],
            "source": row["source"],
        }

    def create_peer_sample(
        self, workspace_id: str, sample: dict[str, Any]
    ) -> dict[str, Any]:
        self.initialize()
        try:
            sample = normalize_peer_price(sample)
        except ValueError:
            raise StoreBrainServiceError(
                "INVALID_REQUEST", "同行价格口径与金额字段不匹配。", status=400
            ) from None
        if not is_public_https_url(sample["source_url"]):
            raise StoreBrainServiceError(
                "INVALID_REQUEST", "同行来源必须是公开 HTTPS 地址。", status=400
            )
        created_at = _iso_now()
        fingerprint_input = (
            f"{workspace_id}:{sample['product_id']}:{sample['source_url']}"
        )
        sample_id = (
            f"peer_{hashlib.sha256(fingerprint_input.encode()).hexdigest()[:24]}"
        )
        score = quality_score(sample)
        with self.database.transaction() as conn:
            product = conn.execute(
                "SELECT id FROM products WHERE workspace_id = ? AND id = ?",
                (workspace_id, sample["product_id"]),
            ).fetchone()
            if product is None:
                raise StoreBrainServiceError("NOT_FOUND", "商品不存在。", status=404)
            conn.execute(
                """
                INSERT INTO peer_samples(
                    id, workspace_id, product_id, source_label, source_url,
                    store_name, title, summary, price_kind, price_fen,
                    price_min_fen, price_max_fen, price_unit, city,
                    source_published_at,
                    distance_meters, tags_json, quality_score, captured_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(workspace_id, product_id, source_url) DO UPDATE SET
                    source_label = excluded.source_label,
                    store_name = excluded.store_name,
                    title = excluded.title,
                    summary = excluded.summary,
                    price_kind = excluded.price_kind,
                    price_fen = excluded.price_fen,
                    price_min_fen = excluded.price_min_fen,
                    price_max_fen = excluded.price_max_fen,
                    price_unit = excluded.price_unit,
                    city = excluded.city,
                    source_published_at = excluded.source_published_at,
                    distance_meters = excluded.distance_meters,
                    tags_json = excluded.tags_json,
                    quality_score = excluded.quality_score,
                    captured_at = excluded.captured_at
                """,
                (
                    sample_id,
                    workspace_id,
                    sample["product_id"],
                    sample["source_label"],
                    sample["source_url"],
                    sample["store_name"],
                    sample["title"],
                    sample["summary"],
                    sample["price_kind"],
                    sample.get("price_fen"),
                    sample.get("price_min_fen"),
                    sample.get("price_max_fen"),
                    sample["price_unit"],
                    sample.get("city"),
                    sample.get("source_published_at"),
                    sample.get("distance_meters"),
                    json.dumps(sample["tags"], ensure_ascii=False),
                    score,
                    sample["captured_at"],
                    created_at,
                ),
            )
            row = conn.execute(
                "SELECT * FROM peer_samples WHERE workspace_id = ? AND id = ?",
                (workspace_id, sample_id),
            ).fetchone()
        return self._peer_sample_to_dict(row)

    def list_peer_samples(
        self,
        workspace_id: str,
        *,
        product_id: str,
        cursor: str | None,
        limit: int,
        city: str | None = None,
        max_distance_meters: int | None = None,
        max_price_fen: int | None = None,
        min_price_fen: int | None = None,
        query: str | None = None,
    ) -> dict[str, Any]:
        self.initialize()
        clauses = ["workspace_id = ?", "product_id = ?"]
        params: list[Any] = [workspace_id, product_id]
        if cursor:
            clauses.append("id > ?")
            params.append(cursor)
        if city:
            clauses.append("city = ?")
            params.append(city)
        if max_distance_meters is not None:
            clauses.append("distance_meters <= ?")
            params.append(max_distance_meters)
        if max_price_fen is not None:
            clauses.append("price_fen <= ?")
            params.append(max_price_fen)
        if min_price_fen is not None:
            clauses.append("price_fen >= ?")
            params.append(min_price_fen)
        if query:
            clauses.append("(store_name LIKE ? OR title LIKE ? OR summary LIKE ?)")
            params.extend([f"%{query}%"] * 3)
        params.append(limit + 1)
        with self.database.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM peer_samples
                WHERE {" AND ".join(clauses)}
                ORDER BY quality_score DESC, id LIMIT ?
                """,
                params,
            ).fetchall()
        has_more = len(rows) > limit
        items = [self._peer_sample_to_dict(row) for row in rows[:limit]]
        return {
            "items": items,
            "nextCursor": items[-1]["id"] if has_more and items else None,
        }

    def save_peer_group(
        self,
        workspace_id: str,
        *,
        product_id: str,
        name: str,
        sample_ids: list[str],
    ) -> dict[str, Any]:
        self.initialize()
        unique_ids = list(dict.fromkeys(sample_ids))
        if not 2 <= len(unique_ids) <= 5:
            raise StoreBrainServiceError(
                "INVALID_REQUEST", "同行样本组必须选择 2 到 5 个样本。", status=400
            )
        now = _iso_now()
        group_id = f"peer_group_{uuid.uuid4().hex}"
        placeholders = ",".join("?" for _ in unique_ids)
        with self.database.transaction() as conn:
            rows = conn.execute(
                f"""
                SELECT id FROM peer_samples
                WHERE workspace_id = ? AND product_id = ? AND id IN ({placeholders})
                """,
                [workspace_id, product_id, *unique_ids],
            ).fetchall()
            if len(rows) != len(unique_ids):
                raise StoreBrainServiceError(
                    "INVALID_REQUEST", "同行样本不属于当前商品。", status=400
                )
            conn.execute(
                """
                INSERT INTO peer_groups(
                    id, workspace_id, product_id, name, sample_ids_json,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    group_id,
                    workspace_id,
                    product_id,
                    name,
                    json.dumps(unique_ids),
                    now,
                    now,
                ),
            )
        return {
            "createdAt": now,
            "id": group_id,
            "name": name,
            "productId": product_id,
            "sampleIds": unique_ids,
            "updatedAt": now,
        }

    def generate_peer_comparison(
        self, workspace_id: str, peer_group_id: str
    ) -> dict[str, Any]:
        self.initialize()
        created_at = _iso_now()
        with self.database.transaction() as conn:
            group = conn.execute(
                "SELECT * FROM peer_groups WHERE workspace_id = ? AND id = ?",
                (workspace_id, peer_group_id),
            ).fetchone()
            if group is None:
                raise StoreBrainServiceError(
                    "NOT_FOUND", "同行样本组不存在。", status=404
                )
            sample_ids = json.loads(group["sample_ids_json"])
            if not 2 <= len(sample_ids) <= 5:
                raise StoreBrainServiceError(
                    "INVALID_STATE_TRANSITION",
                    "同行样本组必须包含 2 到 5 个样本。",
                    status=409,
                )
            placeholders = ",".join("?" for _ in sample_ids)
            samples = conn.execute(
                f"SELECT * FROM peer_samples WHERE workspace_id = ? AND id IN ({placeholders})",
                [workspace_id, *sample_ids],
            ).fetchall()
            product = conn.execute(
                "SELECT * FROM products WHERE workspace_id = ? AND id = ?",
                (workspace_id, group["product_id"]),
            ).fetchone()
            if product is None or len(samples) != len(sample_ids):
                raise StoreBrainServiceError(
                    "INVALID_STATE_TRANSITION", "同行样本组数据不完整。", status=409
                )
            sample_payloads = [
                {**dict(row), "tags": json.loads(row["tags_json"])} for row in samples
            ]
            synthesized = synthesize_comparison(dict(product), sample_payloads)
            comparison_id = f"peer_comparison_{uuid.uuid4().hex}"
            conn.execute(
                """
                INSERT INTO peer_comparisons(
                    id, workspace_id, peer_group_id, product_id, sample_count,
                    median_peer_price_fen, common_tags_json, gap_summary_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    comparison_id,
                    workspace_id,
                    peer_group_id,
                    group["product_id"],
                    len(samples),
                    synthesized["median_peer_price_fen"],
                    json.dumps(synthesized["common_tags"], ensure_ascii=False),
                    json.dumps(synthesized["gap_summary"], ensure_ascii=False),
                    created_at,
                ),
            )
        return {
            "commonTags": synthesized["common_tags"],
            "createdAt": created_at,
            "gapSummary": synthesized["gap_summary"],
            "id": comparison_id,
            "medianPeerPriceFen": synthesized["median_peer_price_fen"],
            "peerGroupId": peer_group_id,
            "productId": group["product_id"],
            "sampleCount": len(samples),
        }

    def create_optimization_plan(
        self,
        workspace_id: str,
        *,
        product_id: str,
        fields: list[str],
        diagnosis_ids: list[str],
        peer_group_id: str | None,
        cost_fen: int | None,
        min_margin_rate: float,
        strategy: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Create a draft against an immutable snapshot of the current product."""
        self.initialize()
        now = _iso_now()
        plan_id = f"plan_{uuid.uuid4().hex}"
        strategy_value = _normalized_strategy(strategy)
        with self.database.transaction() as conn:
            product = conn.execute(
                "SELECT * FROM products WHERE workspace_id = ? AND id = ?",
                (workspace_id, product_id),
            ).fetchone()
            if product is None:
                raise StoreBrainServiceError("NOT_FOUND", "商品不存在。", status=404)
            if diagnosis_ids:
                placeholders = ",".join("?" for _ in diagnosis_ids)
                count = conn.execute(
                    f"""
                    SELECT COUNT(*) FROM product_diagnoses
                    WHERE workspace_id = ? AND product_id = ?
                      AND id IN ({placeholders})
                    """,
                    [workspace_id, product_id, *diagnosis_ids],
                ).fetchone()[0]
                if count != len(set(diagnosis_ids)):
                    raise StoreBrainServiceError(
                        "INVALID_REQUEST", "诊断依据与当前商品不匹配。", status=400
                    )
            if peer_group_id:
                peer_group = conn.execute(
                    """
                    SELECT 1 FROM peer_groups
                    WHERE workspace_id = ? AND id = ? AND product_id = ?
                    """,
                    (workspace_id, peer_group_id, product_id),
                ).fetchone()
                if peer_group is None:
                    raise StoreBrainServiceError(
                        "INVALID_REQUEST", "同行样本组与当前商品不匹配。", status=400
                    )

            baseline_content = self._product_to_dict(product)["content"]
            baseline_values = {
                "benefits": baseline_content["benefits"],
                "cover": baseline_content["coverImageUrl"],
                "description": baseline_content["description"],
                "price": baseline_content["priceFen"],
                "tags": baseline_content["tags"],
                "title": baseline_content["title"],
            }
            changes = [
                {
                    "field": field,
                    "proposed_value": baseline_values[field],
                    "rationale": "",
                    "source_evidence_ids": [],
                }
                for field in fields
            ]
            conn.execute(
                """
                INSERT INTO optimization_plans(
                    id, workspace_id, product_id, peer_group_id, status,
                    baseline_fingerprint, baseline_captured_at, baseline_content_json,
                    changes_json, validation_json, cost_fen, min_margin_rate,
                    target_metric, expected_direction, suggested_experiment_days,
                    stop_condition, rollback_point, risk_note,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, 'draft', ?, ?, ?, ?, '[]', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    plan_id,
                    workspace_id,
                    product_id,
                    peer_group_id,
                    product["content_fingerprint"],
                    product["freshness_at"],
                    json.dumps(baseline_content, ensure_ascii=False, sort_keys=True),
                    json.dumps(changes, ensure_ascii=False, sort_keys=True),
                    cost_fen,
                    min_margin_rate,
                    strategy_value["target_metric"],
                    strategy_value["expected_direction"],
                    strategy_value["suggested_experiment_days"],
                    strategy_value["stop_condition"],
                    strategy_value["rollback_point"],
                    strategy_value["risk_note"],
                    now,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO audit_events(
                    id, workspace_id, action, entity_type, entity_id,
                    outcome, summary, created_at
                ) VALUES (?, ?, 'plan.create', 'optimization_plan', ?, 'success', ?, ?)
                """,
                (
                    f"audit_{uuid.uuid4().hex}",
                    workspace_id,
                    plan_id,
                    f"创建包含 {len(fields)} 个字段的优化草稿。",
                    now,
                ),
            )
            row = self._plan_row(conn, workspace_id, plan_id)
        return self._plan_to_dict(row)

    def get_optimization_plan(self, workspace_id: str, plan_id: str) -> dict[str, Any]:
        self.initialize()
        with self.database.connection() as conn:
            return self._plan_to_dict(self._plan_row(conn, workspace_id, plan_id))

    def update_optimization_plan(
        self,
        workspace_id: str,
        plan_id: str,
        *,
        changes: list[dict[str, Any]],
        expected_updated_at: str,
        cost_fen: int | None,
        min_margin_rate: float | None,
        cost_supplied: bool,
        strategy: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self.initialize()
        now = _iso_now()
        with self.database.transaction() as conn:
            row = self._plan_row(conn, workspace_id, plan_id)
            if row["updated_at"] != expected_updated_at:
                raise StoreBrainServiceError(
                    "BASELINE_CONFLICT",
                    "方案已被其他操作更新，请刷新后重试。",
                    status=409,
                )
            if row["status"] not in {"draft", "needs_revision", "ready_for_approval"}:
                raise StoreBrainServiceError(
                    "INVALID_STATE_TRANSITION", "当前方案不能再编辑。", status=409
                )
            next_cost = cost_fen if cost_supplied else row["cost_fen"]
            next_margin = (
                min_margin_rate
                if min_margin_rate is not None
                else row["min_margin_rate"]
            )
            current_strategy = {
                "expected_direction": row["expected_direction"],
                "risk_note": row["risk_note"],
                "rollback_point": row["rollback_point"],
                "stop_condition": row["stop_condition"],
                "suggested_experiment_days": row["suggested_experiment_days"],
                "target_metric": row["target_metric"],
            }
            strategy_value = _normalized_strategy(strategy, current_strategy)
            conn.execute(
                """
                UPDATE optimization_plans
                SET changes_json = ?, validation_json = '[]', cost_fen = ?,
                    min_margin_rate = ?, target_metric = ?, expected_direction = ?,
                    suggested_experiment_days = ?, stop_condition = ?,
                    rollback_point = ?, risk_note = ?, status = 'draft', updated_at = ?
                WHERE workspace_id = ? AND id = ?
                """,
                (
                    json.dumps(changes, ensure_ascii=False, sort_keys=True),
                    next_cost,
                    next_margin,
                    strategy_value["target_metric"],
                    strategy_value["expected_direction"],
                    strategy_value["suggested_experiment_days"],
                    strategy_value["stop_condition"],
                    strategy_value["rollback_point"],
                    strategy_value["risk_note"],
                    now,
                    workspace_id,
                    plan_id,
                ),
            )
            updated = self._plan_row(conn, workspace_id, plan_id)
        return self._plan_to_dict(updated)

    def validate_optimization_plan(
        self, workspace_id: str, plan_id: str
    ) -> dict[str, Any]:
        self.initialize()
        now = _iso_now()
        with self.database.transaction() as conn:
            row = self._plan_row(conn, workspace_id, plan_id)
            if row["status"] not in {"draft", "needs_revision", "ready_for_approval"}:
                raise StoreBrainServiceError(
                    "INVALID_STATE_TRANSITION", "当前方案不能执行校验。", status=409
                )
            findings = validate_changes(
                json.loads(row["changes_json"]),
                baseline=json.loads(row["baseline_content_json"]),
                cost_fen=row["cost_fen"],
                min_margin_rate=row["min_margin_rate"],
            )
            status = (
                "needs_revision"
                if any(finding["severity"] == "error" for finding in findings)
                else "ready_for_approval"
            )
            conn.execute(
                """
                UPDATE optimization_plans
                SET validation_json = ?, status = ?, updated_at = ?
                WHERE workspace_id = ? AND id = ?
                """,
                (
                    json.dumps(findings, ensure_ascii=False, sort_keys=True),
                    status,
                    now,
                    workspace_id,
                    plan_id,
                ),
            )
            conn.execute(
                """
                INSERT INTO audit_events(
                    id, workspace_id, action, entity_type, entity_id,
                    outcome, summary, created_at
                ) VALUES (?, ?, 'plan.validate', 'optimization_plan', ?, 'success', ?, ?)
                """,
                (
                    f"audit_{uuid.uuid4().hex}",
                    workspace_id,
                    plan_id,
                    f"方案校验完成：{status}。",
                    now,
                ),
            )
            updated = self._plan_row(conn, workspace_id, plan_id)
        return self._plan_to_dict(updated)

    def import_owned_asset(
        self,
        workspace_id: str,
        *,
        original_name: str,
        mime_type: str,
        content_base64: str,
    ) -> dict[str, Any]:
        self.initialize()
        try:
            payload = base64.b64decode(content_base64, validate=True)
        except (binascii.Error, ValueError):
            raise StoreBrainServiceError(
                "INVALID_REQUEST", "素材文件内容不是有效图片数据。", status=400
            ) from None
        if len(payload) < 32 or len(payload) > OWNED_ASSET_MAX_BYTES:
            raise StoreBrainServiceError(
                "INVALID_REQUEST", "素材文件必须小于等于 8 MB。", status=400
            )
        detected = _image_format(payload)
        if detected is None or detected[0] != mime_type:
            raise StoreBrainServiceError(
                "INVALID_REQUEST",
                "素材只支持签名匹配的 PNG、JPEG 或 WebP。",
                status=400,
            )
        safe_name = Path(original_name).name.strip()[:255]
        if not safe_name:
            raise StoreBrainServiceError(
                "INVALID_REQUEST", "素材文件名不能为空。", status=400
            )
        digest = hashlib.sha256(payload).hexdigest()
        asset_id = f"owned_asset_{digest[:24]}"
        relative_path = f"assets/owned/{digest}{detected[1]}"
        asset_path = self.database.path.parent / relative_path
        asset_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with asset_path.open("xb") as handle:
                handle.write(payload)
        except FileExistsError:
            pass
        now = _iso_now()
        with self.database.transaction() as conn:
            conn.execute(
                """
                INSERT INTO owned_assets(
                    id, workspace_id, sha256, original_name, mime_type,
                    byte_size, relative_path, review_status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)
                ON CONFLICT(workspace_id, sha256) DO NOTHING
                """,
                (
                    asset_id,
                    workspace_id,
                    digest,
                    safe_name,
                    detected[0],
                    len(payload),
                    relative_path,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM owned_assets WHERE workspace_id = ? AND sha256 = ?",
                (workspace_id, digest),
            ).fetchone()
            conn.execute(
                """
                INSERT INTO audit_events(
                    id, workspace_id, action, entity_type, entity_id,
                    outcome, summary, created_at
                ) VALUES (?, ?, 'asset.import', 'owned_asset', ?, 'success', ?, ?)
                """,
                (
                    f"audit_{uuid.uuid4().hex}",
                    workspace_id,
                    row["id"],
                    f"本店素材已按文件摘要导入，等待归属审核；大小 {len(payload)} 字节。",
                    now,
                ),
            )
        return self._owned_asset_to_dict(row)

    def list_owned_assets(
        self,
        workspace_id: str,
        *,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        self.initialize()
        parameters: list[Any] = [workspace_id]
        cursor_clause = ""
        if cursor:
            cursor_row = self.database.fetchone(
                "SELECT created_at FROM owned_assets WHERE workspace_id = ? AND id = ?",
                (workspace_id, cursor),
            )
            if cursor_row:
                cursor_clause = " AND created_at < ?"
                parameters.append(cursor_row["created_at"])
        parameters.append(limit + 1)
        with self.database.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM owned_assets
                WHERE workspace_id = ?{cursor_clause}
                ORDER BY created_at DESC, id DESC LIMIT ?
                """,
                parameters,
            ).fetchall()
        items = [self._owned_asset_to_dict(row) for row in rows[:limit]]
        return {
            "items": items,
            "nextCursor": items[-1]["id"] if len(rows) > limit and items else None,
        }

    def review_owned_asset(
        self, workspace_id: str, asset_id: str, *, decision: str
    ) -> dict[str, Any]:
        if decision not in {"approve", "reject"}:
            raise StoreBrainServiceError(
                "INVALID_REQUEST", "素材审核决定不受支持。", status=400
            )
        now = _iso_now()
        with self.database.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM owned_assets WHERE workspace_id = ? AND id = ?",
                (workspace_id, asset_id),
            ).fetchone()
            if row is None:
                raise StoreBrainServiceError("NOT_FOUND", "素材不存在。", status=404)
            if row["review_status"] != "pending":
                raise StoreBrainServiceError(
                    "INVALID_STATE_TRANSITION", "素材已经完成审核。", status=409
                )
            status = "approved" if decision == "approve" else "rejected"
            conn.execute(
                """
                UPDATE owned_assets SET review_status = ?, reviewed_at = ?
                WHERE workspace_id = ? AND id = ?
                """,
                (status, now, workspace_id, asset_id),
            )
            conn.execute(
                """
                INSERT INTO audit_events(
                    id, workspace_id, action, entity_type, entity_id,
                    outcome, summary, created_at
                ) VALUES (?, ?, 'asset.review', 'owned_asset', ?, 'success', ?, ?)
                """,
                (
                    f"audit_{uuid.uuid4().hex}",
                    workspace_id,
                    asset_id,
                    f"本店素材归属审核结果：{status}。",
                    now,
                ),
            )
            updated = conn.execute(
                "SELECT * FROM owned_assets WHERE workspace_id = ? AND id = ?",
                (workspace_id, asset_id),
            ).fetchone()
        return self._owned_asset_to_dict(updated)

    def create_generated_asset_task(
        self,
        workspace_id: str,
        *,
        plan_id: str,
        prompt: str,
        model_ref: str,
        aspect_ratio: str,
        count: int,
        credit_confirmed: bool,
        reference_asset_ids: list[str],
        provider: str = "dreamina_cli",
    ) -> dict[str, Any]:
        if not credit_confirmed:
            raise StoreBrainServiceError(
                "APPROVAL_REQUIRED",
                (
                    "调用 Yunwu 前必须明确确认本次会发送提示词和所选本店图片。"
                    if provider == "yunwu"
                    else "提交即梦前必须明确确认本次任务会消耗积分。"
                ),
                status=409,
            )
        if provider not in {"dreamina_cli", "yunwu"}:
            raise StoreBrainServiceError(
                "CAPABILITY_NOT_ALLOWED", "图片 Provider 不受支持。", status=400
            )
        self.initialize()
        task_id = f"asset_task_{uuid.uuid4().hex}"
        created_at = _iso_now()
        unique_reference_ids = list(dict.fromkeys(reference_asset_ids))
        reference_paths: list[str] = []
        with self.database.transaction() as conn:
            plan = self._plan_row(conn, workspace_id, plan_id)
            baseline = json.loads(plan["baseline_content_json"])
            substantiated_text = json.dumps(
                baseline, ensure_ascii=False, sort_keys=True
            )
            for change in json.loads(plan["changes_json"]):
                if change.get("source_evidence_ids"):
                    substantiated_text += json.dumps(
                        change.get("proposed_value"), ensure_ascii=False
                    )
            unsupported_terms = [
                term
                for term in IMAGE_PROMPT_FACT_TERMS
                if term in prompt and term not in substantiated_text
            ]
            if unsupported_terms:
                raise StoreBrainServiceError(
                    "CAPABILITY_NOT_ALLOWED",
                    "图片提示词包含商品资料无法证实的内容："
                    + "、".join(unsupported_terms)
                    + "。请删除或先补充可核验证据。",
                    status=409,
                )
            if unique_reference_ids:
                placeholders = ",".join("?" for _ in unique_reference_ids)
                references = conn.execute(
                    f"""
                    SELECT * FROM owned_assets
                    WHERE workspace_id = ? AND id IN ({placeholders})
                      AND review_status = 'approved'
                    """,
                    [workspace_id, *unique_reference_ids],
                ).fetchall()
                if len(references) != len(unique_reference_ids):
                    raise StoreBrainServiceError(
                        "CAPABILITY_NOT_ALLOWED",
                        "参考图必须来自已审核通过的本店素材库。",
                        status=409,
                    )
                references_by_id = {row["id"]: row for row in references}
                reference_paths = [
                    str(
                        self.database.path.parent
                        / references_by_id[asset_id]["relative_path"]
                    )
                    for asset_id in unique_reference_ids
                ]
                if any(
                    not Path(image_path).is_file() for image_path in reference_paths
                ):
                    raise StoreBrainServiceError(
                        "DATA_STALE", "本店参考素材文件缺失，请重新导入。", status=409
                    )
            conn.execute(
                """
                INSERT INTO generated_asset_tasks(
                    id, workspace_id, plan_id, provider, model_ref, prompt,
                    aspect_ratio, generate_count, status, output_asset_ids_json,
                    reference_asset_ids_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'queued', '[]', ?, ?)
                """,
                (
                    task_id,
                    workspace_id,
                    plan_id,
                    provider,
                    model_ref,
                    prompt,
                    aspect_ratio,
                    count,
                    json.dumps(unique_reference_ids),
                    created_at,
                ),
            )
        if provider == "yunwu":
            return self._run_image_provider_task(
                workspace_id,
                task_id=task_id,
                prompt=prompt,
                model_ref=model_ref,
                aspect_ratio=aspect_ratio,
                count=count,
                reference_paths=reference_paths,
            )
        credit_balance_before = self._dreamina_credit_balance()
        if credit_balance_before is not None:
            with self.database.transaction() as conn:
                conn.execute(
                    """
                    UPDATE generated_asset_tasks SET credit_balance_before = ?
                    WHERE workspace_id = ? AND id = ?
                    """,
                    (credit_balance_before, workspace_id, task_id),
                )
        try:
            if reference_paths:
                result = self.dreamina.submit_image_to_image(
                    image_paths=reference_paths,
                    prompt=prompt,
                    model_ref=model_ref,
                    aspect_ratio=aspect_ratio,
                    count=count,
                )
            else:
                result = self.dreamina.submit_text_to_image(
                    prompt=prompt,
                    model_ref=model_ref,
                    aspect_ratio=aspect_ratio,
                    count=count,
                )
            with self.database.transaction() as conn:
                conn.execute(
                    """
                    UPDATE generated_asset_tasks SET status = 'submitted', submit_id = ?
                    WHERE workspace_id = ? AND id = ?
                    """,
                    (result["submit_id"], workspace_id, task_id),
                )
        except DreaminaAdapterError as error:
            with self.database.transaction() as conn:
                conn.execute(
                    """
                    UPDATE generated_asset_tasks
                    SET status = 'failed', error_code = ?, error_message = ?, completed_at = ?
                    WHERE workspace_id = ? AND id = ?
                    """,
                    (error.code, str(error), _iso_now(), workspace_id, task_id),
                )
            public_code = (
                "DREAMINA_CAPABILITY_UNAVAILABLE"
                if error.code in {"DREAMINA_UNAVAILABLE", "DREAMINA_MODEL_UNSUPPORTED"}
                else "DREAMINA_SUBMISSION_FAILED"
            )
            raise StoreBrainServiceError(
                public_code, str(error), status=503, retryable=True
            ) from None
        return self.get_generated_asset_task(workspace_id, task_id, refresh=False)

    def get_generated_asset_task(
        self, workspace_id: str, task_id: str, *, refresh: bool = True
    ) -> dict[str, Any]:
        self.initialize()
        with self.database.connection() as conn:
            row = self._asset_task_row(conn, workspace_id, task_id)
        if (
            refresh
            and row["provider"] == "dreamina_cli"
            and row["status"] in {"submitted", "running"}
            and row["submit_id"]
        ):
            try:
                output_dir = (
                    self.database.path.parent / "assets" / "generated" / task_id
                )
                output_dir.mkdir(parents=True, exist_ok=True)
                result = self.dreamina.query_result(
                    row["submit_id"], download_dir=str(output_dir)
                )
                status = {
                    "fail": "failed",
                    "querying": "running",
                    "success": "succeeded",
                }[result["gen_status"]]
                output_assets: list[dict[str, Any]] = []
                error_code = (
                    "DREAMINA_GENERATION_FAILED" if status == "failed" else None
                )
                error_message = str(result.get("fail_reason") or "")[:500] or None
                if status == "succeeded":
                    try:
                        output_assets = self._persist_generated_outputs(
                            task_id,
                            result.get("outputs") or [],
                            max_outputs=int(row["generate_count"]),
                        )
                    except DreaminaAdapterError as error:
                        status = "failed"
                        error_code = "DREAMINA_OUTPUT_INVALID"
                        error_message = str(error)[:500]
                output_ids = [output["id"] for output in output_assets]
                credit_balance_after = (
                    self._dreamina_credit_balance()
                    if status in {"succeeded", "failed"}
                    else None
                )
                credit_balance_before = row["credit_balance_before"]
                credits_consumed = (
                    max(int(credit_balance_before) - credit_balance_after, 0)
                    if credit_balance_before is not None
                    and credit_balance_after is not None
                    else None
                )
                completed_at = _iso_now() if status in {"succeeded", "failed"} else None
                with self.database.transaction() as conn:
                    conn.execute(
                        """
                        UPDATE generated_asset_tasks
                        SET status = ?, output_asset_ids_json = ?, output_assets_json = ?,
                            credit_balance_after = ?, credits_consumed = ?, error_code = ?,
                            error_message = ?, completed_at = ?
                        WHERE workspace_id = ? AND id = ?
                        """,
                        (
                            status,
                            json.dumps(output_ids),
                            json.dumps(output_assets, ensure_ascii=False),
                            credit_balance_after,
                            credits_consumed,
                            error_code,
                            error_message,
                            completed_at,
                            workspace_id,
                            task_id,
                        ),
                    )
                    row = self._asset_task_row(conn, workspace_id, task_id)
            except DreaminaAdapterError as error:
                public_code = (
                    "DREAMINA_CAPABILITY_UNAVAILABLE"
                    if error.code == "DREAMINA_UNAVAILABLE"
                    else "DREAMINA_SUBMISSION_FAILED"
                )
                raise StoreBrainServiceError(
                    public_code, str(error), status=503, retryable=True
                ) from None
        return self._asset_task_to_dict(row)

    def _run_image_provider_task(
        self,
        workspace_id: str,
        *,
        task_id: str,
        prompt: str,
        model_ref: str,
        aspect_ratio: str,
        count: int,
        reference_paths: list[str],
    ) -> dict[str, Any]:
        try:
            result = self.image_provider.generate(
                prompt=prompt,
                model_ref=model_ref,
                aspect_ratio=aspect_ratio,
                count=count,
                reference_paths=reference_paths,
            )
            output_assets = self._persist_provider_images(task_id, result)
            output_ids = [item["id"] for item in output_assets]
            completed_at = _iso_now()
            with self.database.transaction() as conn:
                conn.execute(
                    """
                    UPDATE generated_asset_tasks
                    SET status = 'succeeded', output_asset_ids_json = ?,
                        output_assets_json = ?,
                        completed_at = ?
                    WHERE workspace_id = ? AND id = ?
                    """,
                    (
                        json.dumps(output_ids),
                        json.dumps(output_assets, ensure_ascii=False),
                        completed_at,
                        workspace_id,
                        task_id,
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO audit_events(
                        id, workspace_id, action, entity_type, entity_id,
                        outcome, summary, created_at
                    ) VALUES (?, ?, 'asset.generate', 'generated_asset_task', ?,
                              'success', ?, ?)
                    """,
                    (
                        f"audit_{uuid.uuid4().hex}",
                        workspace_id,
                        task_id,
                        f"Yunwu 已生成 {len(output_ids)} 张本地候选图，未写入平台。",
                        completed_at,
                    ),
                )
                row = self._asset_task_row(conn, workspace_id, task_id)
            return self._asset_task_to_dict(row)
        except ImageProviderError as error:
            completed_at = _iso_now()
            with self.database.transaction() as conn:
                conn.execute(
                    """
                    UPDATE generated_asset_tasks
                    SET status = 'failed', error_code = ?, error_message = ?,
                        completed_at = ?
                    WHERE workspace_id = ? AND id = ?
                    """,
                    (error.code, str(error), completed_at, workspace_id, task_id),
                )
                conn.execute(
                    """
                    INSERT INTO audit_events(
                        id, workspace_id, action, entity_type, entity_id,
                        outcome, summary, created_at
                    ) VALUES (?, ?, 'asset.generate', 'generated_asset_task', ?,
                              'failed', ?, ?)
                    """,
                    (
                        f"audit_{uuid.uuid4().hex}",
                        workspace_id,
                        task_id,
                        f"Yunwu 生图失败：{error.code}。未自动重试。",
                        completed_at,
                    ),
                )
            status = 429 if error.code == "YUNWU_RATE_LIMITED" else 503
            raise StoreBrainServiceError(
                error.code, str(error), status=status, retryable=error.retryable
            ) from None

    def _persist_provider_images(
        self, task_id: str, result: ImageGenerationResult
    ) -> list[dict[str, Any]]:
        root = self.database.path.parent.resolve()
        output_dir = (root / "assets" / "generated" / task_id).resolve()
        output_dir.mkdir(parents=True, exist_ok=True)
        persisted: list[dict[str, Any]] = []
        extensions = {
            "image/jpeg": ".jpg",
            "image/png": ".png",
            "image/webp": ".webp",
        }
        for index, image in enumerate(result.images):
            image_format = _image_format(image.payload)
            if (
                image_format is None
                or image_format[0] != image.mime_type
                or not image.payload
                or len(image.payload) > GENERATED_ASSET_MAX_BYTES
            ):
                raise ImageProviderError(
                    "YUNWU_INVALID_RESPONSE", "Yunwu 生成图片未通过本地安全校验。"
                )
            digest = hashlib.sha256(image.payload).hexdigest()
            asset_path = output_dir / f"candidate-{index + 1}-{digest[:12]}{extensions[image.mime_type]}"
            asset_path.write_bytes(image.payload)
            persisted.append(
                {
                    "byte_size": len(image.payload),
                    "height": image.height,
                    "id": f"asset_{digest[:24]}",
                    "mime_type": image.mime_type,
                    "relative_path": str(asset_path.relative_to(root)),
                    "sha256": digest,
                    "width": image.width,
                }
            )
        if not persisted:
            raise ImageProviderError(
                "YUNWU_INVALID_RESPONSE", "Yunwu 没有返回可保存的生成图片。"
            )
        return persisted

    def get_generated_asset_output(
        self, workspace_id: str, task_id: str, asset_id: str
    ) -> dict[str, Any]:
        self.initialize()
        with self.database.connection() as conn:
            row = self._asset_task_row(conn, workspace_id, task_id)
        output = next(
            (
                item
                for item in json.loads(row["output_assets_json"])
                if item.get("id") == asset_id
            ),
            None,
        )
        if output is None:
            raise StoreBrainServiceError("NOT_FOUND", "生成素材不存在。", status=404)
        root = self.database.path.parent.resolve()
        asset_path = (root / str(output["relative_path"])).resolve()
        if not asset_path.is_relative_to(root) or not asset_path.is_file():
            raise StoreBrainServiceError(
                "DATA_STALE", "生成素材文件缺失，请重新生成。", status=409
            )
        payload = asset_path.read_bytes()
        image_format = _image_format(payload)
        if (
            image_format is None
            or image_format[0] != output["mime_type"]
            or len(payload) > GENERATED_ASSET_MAX_BYTES
        ):
            raise StoreBrainServiceError(
                "DATA_STALE", "生成素材文件校验失败，请重新生成。", status=409
            )
        return {
            "dataUrl": f"data:{image_format[0]};base64,{base64.b64encode(payload).decode()}",
            "id": output["id"],
            "mimeType": image_format[0],
        }

    def _dreamina_credit_balance(self) -> int | None:
        credit_balance = getattr(self.dreamina, "credit_balance", None)
        if not callable(credit_balance):
            return None
        try:
            value = credit_balance()
        except DreaminaAdapterError:
            return None
        return value if isinstance(value, int) and not isinstance(value, bool) else None

    def _persist_generated_outputs(
        self, task_id: str, outputs: list[dict[str, Any]], *, max_outputs: int
    ) -> list[dict[str, Any]]:
        root = self.database.path.parent.resolve()
        output_dir = (root / "assets" / "generated" / task_id).resolve()
        output_dir.mkdir(parents=True, exist_ok=True)
        persisted: list[dict[str, Any]] = []
        for output in outputs[:max_outputs]:
            raw_path = output.get("path") or output.get("local_path")
            if not isinstance(raw_path, str) or not raw_path.strip():
                continue
            candidate = Path(raw_path)
            if not candidate.is_absolute():
                candidate = output_dir / candidate
            asset_path = candidate.resolve()
            if not asset_path.is_relative_to(output_dir) or not asset_path.is_file():
                raise DreaminaAdapterError(
                    "DREAMINA_INVALID_RESPONSE", "即梦返回了不安全的生成素材路径。"
                )
            byte_size = asset_path.stat().st_size
            if byte_size < 1 or byte_size > GENERATED_ASSET_MAX_BYTES:
                raise DreaminaAdapterError(
                    "DREAMINA_INVALID_RESPONSE", "即梦生成素材大小不符合安全限制。"
                )
            payload = asset_path.read_bytes()
            image_format = _image_format(payload)
            if image_format is None:
                raise DreaminaAdapterError(
                    "DREAMINA_INVALID_RESPONSE", "即梦生成素材不是受支持的图片格式。"
                )
            digest = hashlib.sha256(payload).hexdigest()
            width = output.get("width")
            height = output.get("height")
            persisted.append({
                "byte_size": byte_size,
                "height": height if isinstance(height, int) and height > 0 else None,
                "id": f"asset_{digest[:24]}",
                "mime_type": image_format[0],
                "relative_path": str(asset_path.relative_to(root)),
                "sha256": digest,
                "width": width if isinstance(width, int) and width > 0 else None,
            })
        if not persisted:
            raise DreaminaAdapterError(
                "DREAMINA_INVALID_RESPONSE",
                "即梦任务成功，但没有返回可验证的本地图片。",
            )
        return persisted

    def submit_optimization_plan(
        self, workspace_id: str, plan_id: str
    ) -> dict[str, Any]:
        validated = self.validate_optimization_plan(workspace_id, plan_id)
        if validated["status"] != "ready_for_approval":
            raise StoreBrainServiceError(
                "VALIDATION_FAILED", "方案仍有必须修改的校验问题。", status=409
            )
        now = _iso_now()
        expires_at = (
            (datetime.now(UTC) + timedelta(hours=24)).isoformat().replace("+00:00", "Z")
        )
        with self.database.transaction() as conn:
            existing = conn.execute(
                """
                SELECT * FROM approvals
                WHERE workspace_id = ? AND plan_id = ? AND status IN ('pending', 'approved')
                ORDER BY created_at DESC LIMIT 1
                """,
                (workspace_id, plan_id),
            ).fetchone()
            if existing is not None:
                return self._approval_to_dict(existing)
            plan = self._plan_row(conn, workspace_id, plan_id)
            approval_id = f"approval_{uuid.uuid4().hex}"
            conn.execute(
                """
                INSERT INTO approvals(
                    id, workspace_id, plan_id, status, expected_plan_fingerprint,
                    expires_at, created_at
                ) VALUES (?, ?, ?, 'pending', ?, ?, ?)
                """,
                (
                    approval_id,
                    workspace_id,
                    plan_id,
                    plan["baseline_fingerprint"],
                    expires_at,
                    now,
                ),
            )
            conn.execute(
                """
                UPDATE optimization_plans SET status = 'pending_approval', updated_at = ?
                WHERE workspace_id = ? AND id = ?
                """,
                (now, workspace_id, plan_id),
            )
            row = self._approval_row(conn, workspace_id, approval_id)
        return self._approval_to_dict(row)

    def list_approvals(
        self,
        workspace_id: str,
        *,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        self.initialize()
        parameters: list[Any] = [workspace_id]
        condition = ""
        if cursor:
            cursor_row = self.database.fetchone(
                "SELECT created_at FROM approvals WHERE workspace_id = ? AND id = ?",
                (workspace_id, cursor),
            )
            if cursor_row:
                condition = " AND created_at < ?"
                parameters.append(cursor_row["created_at"])
        parameters.append(limit + 1)
        with self.database.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM approvals
                WHERE workspace_id = ?{condition}
                ORDER BY created_at DESC, id DESC LIMIT ?
                """,
                parameters,
            ).fetchall()
        return {
            "items": [self._approval_to_dict(row) for row in rows[:limit]],
            "nextCursor": rows[limit - 1]["id"] if len(rows) > limit else None,
        }

    def get_approval(self, workspace_id: str, approval_id: str) -> dict[str, Any]:
        self.initialize()
        with self.database.connection() as conn:
            return self._approval_to_dict(
                self._approval_row(conn, workspace_id, approval_id)
            )

    def decide_approval(
        self,
        workspace_id: str,
        approval_id: str,
        *,
        decision: str,
        expected_plan_fingerprint: str,
        confirmed: bool,
        note: str | None,
    ) -> dict[str, Any]:
        self.initialize()
        now = _iso_now()
        with self.database.transaction() as conn:
            approval = self._approval_row(conn, workspace_id, approval_id)
            if approval["status"] != "pending":
                raise StoreBrainServiceError(
                    "INVALID_STATE_TRANSITION", "审批已处理，不能重复决定。", status=409
                )
            if datetime.now(UTC) > _parse_datetime(approval["expires_at"]):
                conn.execute(
                    "UPDATE approvals SET status = 'expired' WHERE workspace_id = ? AND id = ?",
                    (workspace_id, approval_id),
                )
                raise StoreBrainServiceError(
                    "APPROVAL_EXPIRED", "审批已过期，请重新提交。", status=409
                )
            plan = self._plan_row(conn, workspace_id, approval["plan_id"])
            if (
                expected_plan_fingerprint != approval["expected_plan_fingerprint"]
                or expected_plan_fingerprint != plan["baseline_fingerprint"]
            ):
                raise StoreBrainServiceError(
                    "BASELINE_CONFLICT", "审批绑定的商品基线不一致。", status=409
                )
            if decision == "approve":
                if not confirmed:
                    raise StoreBrainServiceError(
                        "APPROVAL_REQUIRED", "必须明确勾选审批确认。", status=409
                    )
                product = conn.execute(
                    "SELECT content_fingerprint FROM products WHERE workspace_id = ? AND id = ?",
                    (workspace_id, plan["product_id"]),
                ).fetchone()
                if (
                    product is None
                    or product["content_fingerprint"] != plan["baseline_fingerprint"]
                ):
                    raise StoreBrainServiceError(
                        "BASELINE_CONFLICT",
                        "线上商品已变化，请重新同步并生成方案。",
                        status=409,
                    )
                approval_status = "approved"
                plan_status = "approved"
                approved_at = now
            elif decision in {"reject", "request_revision"}:
                if not str(note or "").strip():
                    raise StoreBrainServiceError(
                        "INVALID_REQUEST", "驳回或请求修改时必须填写原因。", status=400
                    )
                approval_status = "rejected"
                plan_status = "rejected" if decision == "reject" else "draft"
                approved_at = None
            else:
                raise StoreBrainServiceError(
                    "INVALID_REQUEST", "不支持的审批决定。", status=400
                )
            conn.execute(
                """
                UPDATE approvals
                SET status = ?, reviewer_note = ?, approved_at = ?
                WHERE workspace_id = ? AND id = ?
                """,
                (
                    approval_status,
                    str(note or "").strip() or None,
                    approved_at,
                    workspace_id,
                    approval_id,
                ),
            )
            conn.execute(
                """
                UPDATE optimization_plans SET status = ?, updated_at = ?
                WHERE workspace_id = ? AND id = ?
                """,
                (plan_status, now, workspace_id, plan["id"]),
            )
            conn.execute(
                """
                INSERT INTO audit_events(
                    id, workspace_id, action, entity_type, entity_id,
                    outcome, summary, created_at
                ) VALUES (?, ?, ?, 'approval', ?, 'success', ?, ?)
                """,
                (
                    f"audit_{uuid.uuid4().hex}",
                    workspace_id,
                    f"approval.{decision}",
                    approval_id,
                    f"审批决定：{decision}。",
                    now,
                ),
            )
            row = self._approval_row(conn, workspace_id, approval_id)
        return self._approval_to_dict(row)

    def schedule_approval(
        self,
        workspace_id: str,
        approval_id: str,
        *,
        execute_at: str,
        expected_plan_fingerprint: str,
        confirmed: bool,
        note: str | None,
    ) -> dict[str, Any]:
        """Approve once and schedule a desktop-owned, fail-closed execution."""
        self.initialize()
        if not confirmed:
            raise StoreBrainServiceError(
                "APPROVAL_REQUIRED", "必须明确勾选预约执行确认。", status=409
            )
        try:
            execute_at_value = _parse_datetime(execute_at).astimezone(UTC)
        except (TypeError, ValueError):
            raise StoreBrainServiceError(
                "INVALID_REQUEST", "预约执行时间无效。", status=400
            ) from None
        now_value = self.clock().astimezone(UTC)
        normalized_execute_at = execute_at_value.isoformat().replace("+00:00", "Z")

        with self.database.connection() as conn:
            approval = self._approval_row(conn, workspace_id, approval_id)
            plan = self._plan_row(conn, workspace_id, approval["plan_id"])
            existing = conn.execute(
                "SELECT * FROM scheduled_executions WHERE workspace_id = ? AND approval_id = ?",
                (workspace_id, approval_id),
            ).fetchone()
            if existing is not None:
                if existing["execute_at"] == normalized_execute_at and existing[
                    "status"
                ] in {"pending", "executing"}:
                    return self._scheduled_execution_to_dict(existing)
                raise StoreBrainServiceError(
                    "INVALID_STATE_TRANSITION", "该审批已存在预约执行记录。", status=409
                )
            if execute_at_value > _parse_datetime(approval["expires_at"]):
                raise StoreBrainServiceError(
                    "APPROVAL_EXPIRED", "预约时间不能晚于本次审批到期时间。", status=409
                )
            if (
                expected_plan_fingerprint != approval["expected_plan_fingerprint"]
                or expected_plan_fingerprint != plan["baseline_fingerprint"]
            ):
                raise StoreBrainServiceError(
                    "BASELINE_CONFLICT", "预约绑定的商品基线不一致。", status=409
                )
            approval_status = approval["status"]

        if execute_at_value < now_value + timedelta(minutes=1):
            raise StoreBrainServiceError(
                "INVALID_REQUEST", "预约时间至少应晚于当前时间 1 分钟。", status=400
            )
        if approval_status == "pending":
            self.decide_approval(
                workspace_id,
                approval_id,
                decision="approve",
                expected_plan_fingerprint=expected_plan_fingerprint,
                confirmed=True,
                note=note,
            )
        elif approval_status != "approved":
            raise StoreBrainServiceError(
                "INVALID_STATE_TRANSITION", "当前审批不能预约执行。", status=409
            )

        created_at = now_value.isoformat().replace("+00:00", "Z")
        with self.database.transaction() as conn:
            existing = conn.execute(
                "SELECT * FROM scheduled_executions WHERE workspace_id = ? AND approval_id = ?",
                (workspace_id, approval_id),
            ).fetchone()
            if existing is not None:
                if existing["execute_at"] == normalized_execute_at:
                    return self._scheduled_execution_to_dict(existing)
                raise StoreBrainServiceError(
                    "INVALID_STATE_TRANSITION", "该审批已存在预约执行记录。", status=409
                )
            scheduled_id = f"scheduled_execution_{uuid.uuid4().hex}"
            conn.execute(
                """
                INSERT INTO scheduled_executions(
                    id, workspace_id, approval_id, plan_id, execute_at,
                    status, created_at
                ) VALUES (?, ?, ?, ?, ?, 'pending', ?)
                """,
                (
                    scheduled_id,
                    workspace_id,
                    approval_id,
                    plan["id"],
                    normalized_execute_at,
                    created_at,
                ),
            )
            conn.execute(
                """
                INSERT INTO audit_events(
                    id, workspace_id, action, entity_type, entity_id,
                    outcome, summary, created_at
                ) VALUES (?, ?, 'execution.schedule', 'scheduled_execution', ?, 'success', ?, ?)
                """,
                (
                    f"audit_{uuid.uuid4().hex}",
                    workspace_id,
                    scheduled_id,
                    f"已人工批准并预约在 {normalized_execute_at} 由桌面端执行。",
                    created_at,
                ),
            )
            row = conn.execute(
                "SELECT * FROM scheduled_executions WHERE workspace_id = ? AND id = ?",
                (workspace_id, scheduled_id),
            ).fetchone()
        return self._scheduled_execution_to_dict(row)

    def list_scheduled_executions(
        self,
        workspace_id: str,
        *,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        self.initialize()
        parameters: list[Any] = [workspace_id]
        condition = ""
        if cursor:
            cursor_row = self.database.fetchone(
                "SELECT created_at FROM scheduled_executions WHERE workspace_id = ? AND id = ?",
                (workspace_id, cursor),
            )
            if cursor_row:
                condition = " AND created_at < ?"
                parameters.append(cursor_row["created_at"])
        parameters.append(limit + 1)
        with self.database.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM scheduled_executions
                WHERE workspace_id = ?{condition}
                ORDER BY created_at DESC, id DESC LIMIT ?
                """,
                parameters,
            ).fetchall()
        return {
            "items": [self._scheduled_execution_to_dict(row) for row in rows[:limit]],
            "nextCursor": rows[limit - 1]["id"] if len(rows) > limit else None,
        }

    @staticmethod
    def _next_scheduled_at(conn: sqlite3.Connection, workspace_id: str) -> str | None:
        row = conn.execute(
            """
            SELECT execute_at FROM scheduled_executions
            WHERE workspace_id = ? AND status = 'pending'
            ORDER BY execute_at ASC LIMIT 1
            """,
            (workspace_id,),
        ).fetchone()
        return row["execute_at"] if row else None

    def claim_due_scheduled_execution(self, workspace_id: str) -> dict[str, Any]:
        """Lease at most one due item before minting its short-lived grant."""
        self.initialize()
        now_value = self.clock().astimezone(UTC)
        now = now_value.isoformat().replace("+00:00", "Z")
        lease_expires_at = (
            (now_value + timedelta(minutes=5)).isoformat().replace("+00:00", "Z")
        )
        with self.database.transaction() as conn:
            row = conn.execute(
                """
                SELECT * FROM scheduled_executions
                WHERE workspace_id = ? AND execute_at <= ?
                  AND (
                    status = 'pending'
                    OR (status = 'executing' AND lease_expires_at <= ?)
                  )
                ORDER BY execute_at ASC LIMIT 1
                """,
                (workspace_id, now, now),
            ).fetchone()
            if row is None:
                return {
                    "item": None,
                    "nextDueAt": self._next_scheduled_at(conn, workspace_id),
                    "preparedExecution": None,
                }
            conn.execute(
                """
                UPDATE scheduled_executions
                SET status = 'executing', lease_expires_at = ?, error_code = NULL
                WHERE workspace_id = ? AND id = ?
                """,
                (lease_expires_at, workspace_id, row["id"]),
            )
            scheduled_id = row["id"]
            plan_id = row["plan_id"]

        try:
            prepared = self.prepare_plan_execution(workspace_id, plan_id)
        except StoreBrainServiceError as error:
            failed = self.complete_scheduled_execution(
                workspace_id,
                scheduled_id,
                succeeded=False,
                execution_id=None,
                error_code=error.code,
            )
            return {**failed, "preparedExecution": None}

        with self.database.transaction() as conn:
            conn.execute(
                """
                UPDATE scheduled_executions SET execution_id = ?
                WHERE workspace_id = ? AND id = ? AND status = 'executing'
                """,
                (prepared["id"], workspace_id, scheduled_id),
            )
            claimed = conn.execute(
                "SELECT * FROM scheduled_executions WHERE workspace_id = ? AND id = ?",
                (workspace_id, scheduled_id),
            ).fetchone()
            next_due_at = self._next_scheduled_at(conn, workspace_id)
        return {
            "item": self._scheduled_execution_to_dict(claimed),
            "nextDueAt": next_due_at,
            "preparedExecution": prepared,
        }

    def complete_scheduled_execution(
        self,
        workspace_id: str,
        scheduled_id: str,
        *,
        succeeded: bool,
        execution_id: str | None,
        error_code: str | None,
    ) -> dict[str, Any]:
        self.initialize()
        now = self.clock().astimezone(UTC).isoformat().replace("+00:00", "Z")
        with self.database.transaction() as conn:
            scheduled = conn.execute(
                "SELECT * FROM scheduled_executions WHERE workspace_id = ? AND id = ?",
                (workspace_id, scheduled_id),
            ).fetchone()
            if scheduled is None:
                raise StoreBrainServiceError(
                    "NOT_FOUND", "预约执行不存在。", status=404
                )
            if scheduled["status"] != "executing":
                raise StoreBrainServiceError(
                    "INVALID_STATE_TRANSITION", "预约执行已结束或尚未领取。", status=409
                )

            verified_success = False
            if succeeded and execution_id:
                execution = conn.execute(
                    "SELECT * FROM plan_executions WHERE workspace_id = ? AND id = ?",
                    (workspace_id, execution_id),
                ).fetchone()
                verified_success = bool(
                    execution is not None
                    and execution["status"] == "succeeded"
                    and execution_id == scheduled["execution_id"]
                )
            final_status = "succeeded" if verified_success else "failed"
            final_error = (
                None
                if verified_success
                else (error_code or "EXECUTION_VERIFICATION_UNKNOWN")
            )
            conn.execute(
                """
                UPDATE scheduled_executions
                SET status = ?, lease_expires_at = NULL, execution_id = COALESCE(?, execution_id),
                    error_code = ?, completed_at = ?
                WHERE workspace_id = ? AND id = ?
                """,
                (
                    final_status,
                    execution_id,
                    final_error,
                    now,
                    workspace_id,
                    scheduled_id,
                ),
            )
            approval = self._approval_row(conn, workspace_id, scheduled["approval_id"])
            if final_status == "failed" and approval["status"] == "approved":
                conn.execute(
                    "UPDATE approvals SET status = 'expired' WHERE workspace_id = ? AND id = ?",
                    (workspace_id, approval["id"]),
                )
                conn.execute(
                    "UPDATE optimization_plans SET status = 'ready_for_approval', updated_at = ? WHERE workspace_id = ? AND id = ?",
                    (now, workspace_id, scheduled["plan_id"]),
                )
            conn.execute(
                """
                INSERT INTO audit_events(
                    id, workspace_id, action, entity_type, entity_id,
                    outcome, summary, created_at
                ) VALUES (?, ?, 'execution.schedule.complete', 'scheduled_execution', ?, ?, ?, ?)
                """,
                (
                    f"audit_{uuid.uuid4().hex}",
                    workspace_id,
                    scheduled_id,
                    "success" if verified_success else "failure",
                    (
                        "预约执行已完成并通过线上重读。"
                        if verified_success
                        else f"预约执行失败并停止自动重试：{final_error}。"
                    ),
                    now,
                ),
            )
            completed = conn.execute(
                "SELECT * FROM scheduled_executions WHERE workspace_id = ? AND id = ?",
                (workspace_id, scheduled_id),
            ).fetchone()
            next_due_at = self._next_scheduled_at(conn, workspace_id)
        return {
            "item": self._scheduled_execution_to_dict(completed),
            "nextDueAt": next_due_at,
        }

    def prepare_plan_execution(self, workspace_id: str, plan_id: str) -> dict[str, Any]:
        """Return a short-lived plaintext grant once; only its digest is persisted."""
        self.initialize()
        now = datetime.now(UTC)
        expires_at = now + timedelta(minutes=5)
        token = secrets.token_urlsafe(48)
        token_digest = hashlib.sha256(token.encode()).hexdigest()
        with self.database.transaction() as conn:
            plan = self._plan_row(conn, workspace_id, plan_id)
            if plan["status"] != "approved":
                raise StoreBrainServiceError(
                    "APPROVAL_REQUIRED", "方案尚未通过审批。", status=409
                )
            approval = conn.execute(
                """
                SELECT * FROM approvals
                WHERE workspace_id = ? AND plan_id = ? AND status = 'approved'
                ORDER BY approved_at DESC LIMIT 1
                """,
                (workspace_id, plan_id),
            ).fetchone()
            if approval is None:
                raise StoreBrainServiceError(
                    "APPROVAL_REQUIRED", "没有可用的批准记录。", status=409
                )
            if self.clock().astimezone(UTC) > _parse_datetime(approval["expires_at"]):
                raise StoreBrainServiceError(
                    "APPROVAL_EXPIRED", "批准记录已过期，请重新提交审批。", status=409
                )
            product = conn.execute(
                "SELECT * FROM products WHERE workspace_id = ? AND id = ?",
                (workspace_id, plan["product_id"]),
            ).fetchone()
            if (
                product is None
                or product["content_fingerprint"] != plan["baseline_fingerprint"]
            ):
                raise StoreBrainServiceError(
                    "BASELINE_CONFLICT", "执行前发现线上商品已变化。", status=409
                )
            changes = json.loads(plan["changes_json"])
            if not changes or any(change["field"] != "title" for change in changes):
                raise StoreBrainServiceError(
                    "CAPABILITY_NOT_ALLOWED",
                    "真实写入当前只开放单个低风险标题字段。",
                    status=403,
                )
            idempotency_key = hashlib.sha256(
                f"{workspace_id}:{approval['id']}:{plan['baseline_fingerprint']}".encode()
            ).hexdigest()
            execution = conn.execute(
                """
                SELECT * FROM plan_executions
                WHERE workspace_id = ? AND idempotency_key = ?
                """,
                (workspace_id, idempotency_key),
            ).fetchone()
            if execution is None:
                execution_id = f"execution_{uuid.uuid4().hex}"
                field_results = [
                    {
                        "error_code": None,
                        "field": change["field"],
                        "status": "pending",
                        "verified_at": None,
                    }
                    for change in changes
                ]
                conn.execute(
                    """
                    INSERT INTO plan_executions(
                        id, workspace_id, plan_id, approval_id, idempotency_key,
                        baseline_fingerprint, status, field_results_json,
                        rollback_snapshot_json, rollback_of_execution_id, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 'queued', ?, ?, ?, ?)
                    """,
                    (
                        execution_id,
                        workspace_id,
                        plan_id,
                        approval["id"],
                        idempotency_key,
                        plan["baseline_fingerprint"],
                        json.dumps(field_results, ensure_ascii=False),
                        plan["baseline_content_json"],
                        plan["source_execution_id"]
                        if plan["source_kind"] == "rollback"
                        else None,
                        now.isoformat().replace("+00:00", "Z"),
                    ),
                )
                execution = self._execution_row(conn, workspace_id, execution_id)
            elif execution["status"] != "queued":
                raise StoreBrainServiceError(
                    "EXECUTION_ALREADY_STARTED", "执行任务已经启动。", status=409
                )
            conn.execute(
                """
                UPDATE approvals SET token_digest = ?, token_expires_at = ?
                WHERE workspace_id = ? AND id = ? AND status = 'approved'
                """,
                (
                    token_digest,
                    expires_at.isoformat().replace("+00:00", "Z"),
                    workspace_id,
                    approval["id"],
                ),
            )
            prepared = self._execution_to_dict(execution)
            plan_value = self._plan_to_dict(plan)
            prepared["authorization"] = {
                "approvalId": approval["id"],
                "baseline": plan_value["baseline"],
                "changes": plan_value["changes"],
                "executionId": execution["id"],
                "expiresAt": expires_at.isoformat().replace("+00:00", "Z"),
                "idempotencyKey": idempotency_key,
                "platformProductId": product["platform_product_id"],
                "token": token,
            }
        return prepared

    def authorize_plan_execution(
        self,
        workspace_id: str,
        execution_id: str,
        *,
        authorization_token: str,
        approval_id: str,
        baseline_fingerprint: str,
        idempotency_key: str,
        platform_product_id: str,
        changes: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Atomically consume a short-lived grant immediately before platform I/O."""
        self.initialize()
        now = datetime.now(UTC)
        with self.database.transaction() as conn:
            execution = self._execution_row(conn, workspace_id, execution_id)
            approval = self._approval_row(conn, workspace_id, execution["approval_id"])
            if execution["status"] != "queued" or approval["status"] != "approved":
                raise StoreBrainServiceError(
                    "EXECUTION_ALREADY_STARTED", "执行授权已使用。", status=409
                )
            expires_at = _parse_datetime(approval["token_expires_at"] or "")
            if now > expires_at:
                conn.execute(
                    "UPDATE approvals SET status = 'expired' WHERE workspace_id = ? AND id = ?",
                    (workspace_id, approval["id"]),
                )
                raise StoreBrainServiceError(
                    "APPROVAL_EXPIRED", "一次性执行授权已过期。", status=409
                )
            supplied_digest = hashlib.sha256(authorization_token.encode()).hexdigest()
            if not secrets.compare_digest(
                supplied_digest, str(approval["token_digest"] or "")
            ):
                raise StoreBrainServiceError(
                    "APPROVAL_REQUIRED", "一次性执行授权无效。", status=403
                )
            if approval_id != approval["id"]:
                raise StoreBrainServiceError(
                    "APPROVAL_REQUIRED", "执行授权与审批记录不匹配。", status=403
                )
            if (
                baseline_fingerprint != execution["baseline_fingerprint"]
                or idempotency_key != execution["idempotency_key"]
            ):
                raise StoreBrainServiceError(
                    "INVALID_REQUEST", "执行授权绑定信息不匹配。", status=400
                )
            plan = self._plan_row(conn, workspace_id, execution["plan_id"])
            product = conn.execute(
                "SELECT * FROM products WHERE workspace_id = ? AND id = ?",
                (workspace_id, plan["product_id"]),
            ).fetchone()
            expected_changes = [
                {
                    "field": item["field"],
                    "proposed_value": item["proposed_value"],
                }
                for item in json.loads(plan["changes_json"])
            ]
            normalized_changes = [
                {
                    "field": item.get("field"),
                    "proposed_value": item.get("proposed_value"),
                }
                for item in changes
            ]
            if (
                product is None
                or product["platform_product_id"] != platform_product_id
                or expected_changes != normalized_changes
            ):
                raise StoreBrainServiceError(
                    "INVALID_REQUEST", "执行授权商品或变更内容不匹配。", status=400
                )
            conn.execute(
                "UPDATE plan_executions SET status = 'running' WHERE workspace_id = ? AND id = ?",
                (workspace_id, execution_id),
            )
            conn.execute(
                "UPDATE optimization_plans SET status = 'executing', updated_at = ? WHERE workspace_id = ? AND id = ?",
                (now.isoformat().replace("+00:00", "Z"), workspace_id, plan["id"]),
            )
            conn.execute(
                "UPDATE approvals SET status = 'consumed' WHERE workspace_id = ? AND id = ?",
                (workspace_id, approval["id"]),
            )
            conn.execute(
                """
                INSERT INTO audit_events(
                    id, workspace_id, action, entity_type, entity_id,
                    outcome, summary, created_at
                ) VALUES (?, ?, 'execution.authorized', 'plan_execution', ?, 'success', ?, ?)
                """,
                (
                    f"audit_{uuid.uuid4().hex}",
                    workspace_id,
                    execution_id,
                    "一次性授权已在平台写入前核销。",
                    now.isoformat().replace("+00:00", "Z"),
                ),
            )
            updated = self._execution_row(conn, workspace_id, execution_id)
        return self._execution_to_dict(updated)

    def verify_plan_execution(
        self,
        workspace_id: str,
        execution_id: str,
        *,
        authorization_token: str,
        result: dict[str, Any],
    ) -> dict[str, Any]:
        self.initialize()
        now = datetime.now(UTC)
        with self.database.transaction() as conn:
            execution = self._execution_row(conn, workspace_id, execution_id)
            approval = self._approval_row(conn, workspace_id, execution["approval_id"])
            if execution["status"] == "queued" and approval["status"] == "approved":
                raise StoreBrainServiceError(
                    "EXECUTION_NOT_AUTHORIZED",
                    "执行授权尚未在平台写入前核销。",
                    status=409,
                )
            if execution["status"] != "running" or approval["status"] != "consumed":
                raise StoreBrainServiceError(
                    "EXECUTION_ALREADY_STARTED", "执行授权已使用。", status=409
                )
            previous_statuses = {
                item.get("status")
                for item in json.loads(execution["field_results_json"])
            }
            if "pending_review" in previous_statuses:
                raise StoreBrainServiceError(
                    "EXECUTION_ALREADY_STARTED",
                    "平台审核已经提交，请改用审核结果重读。",
                    status=409,
                )
            supplied_digest = hashlib.sha256(authorization_token.encode()).hexdigest()
            if not secrets.compare_digest(
                supplied_digest, str(approval["token_digest"] or "")
            ):
                raise StoreBrainServiceError(
                    "APPROVAL_REQUIRED", "一次性执行授权无效。", status=403
                )
            if (
                result.get("execution_id") != execution_id
                or result.get("idempotency_key") != execution["idempotency_key"]
                or result.get("baseline_fingerprint")
                != execution["baseline_fingerprint"]
            ):
                raise StoreBrainServiceError(
                    "INVALID_REQUEST", "执行结果绑定信息不匹配。", status=400
                )
            plan = self._plan_row(conn, workspace_id, execution["plan_id"])
            attempted = {item["field"] for item in json.loads(plan["changes_json"])}
            field_results = result.get("field_results") or []
            if {item.get("field") for item in field_results} != attempted:
                raise StoreBrainServiceError(
                    "INVALID_REQUEST", "逐字段执行结果不完整。", status=400
                )
            statuses = {item.get("status") for item in field_results}
            if not statuses <= {
                "pending_review",
                "succeeded",
                "failed",
                "skipped",
                "unknown",
            }:
                raise StoreBrainServiceError(
                    "INVALID_REQUEST", "逐字段执行状态不受支持。", status=400
                )
            if "pending_review" in statuses:
                if statuses != {"pending_review"} or result.get("post_write_content"):
                    raise StoreBrainServiceError(
                        "INVALID_REQUEST",
                        "平台审核中的字段不能混入终态或线上结果。",
                        status=400,
                    )
                submitted_at = now.isoformat().replace("+00:00", "Z")
                conn.execute(
                    """
                    UPDATE plan_executions
                    SET status = 'running', field_results_json = ?,
                        post_write_content_json = NULL, completed_at = NULL
                    WHERE workspace_id = ? AND id = ?
                    """,
                    (
                        json.dumps(field_results, ensure_ascii=False, sort_keys=True),
                        workspace_id,
                        execution_id,
                    ),
                )
                conn.execute(
                    "UPDATE optimization_plans SET status = 'executing', updated_at = ? WHERE workspace_id = ? AND id = ?",
                    (submitted_at, workspace_id, plan["id"]),
                )
                conn.execute(
                    """
                    INSERT INTO audit_events(
                        id, workspace_id, action, entity_type, entity_id,
                        outcome, summary, created_at
                    ) VALUES (?, ?, 'execution.review_submitted', 'plan_execution', ?, 'unknown', ?, ?)
                    """,
                    (
                        f"audit_{uuid.uuid4().hex}",
                        workspace_id,
                        execution_id,
                        "标题变更已提交平台异步审核；审核通过前禁止创建回滚。",
                        submitted_at,
                    ),
                )
                updated = self._execution_row(conn, workspace_id, execution_id)
                return self._execution_to_dict(updated)
            final_status = (
                "succeeded"
                if statuses == {"succeeded"}
                else "partial"
                if "succeeded" in statuses
                else "verification_unknown"
                if "unknown" in statuses
                else "failed"
            )
            completed_at = now.isoformat().replace("+00:00", "Z")
            post_content = result.get("post_write_content")
            if final_status in {"succeeded", "partial"} and not isinstance(
                post_content, dict
            ):
                raise StoreBrainServiceError(
                    "EXECUTION_VERIFICATION_UNKNOWN",
                    "执行后没有重新读取到线上商品内容。",
                    status=409,
                )
            conn.execute(
                """
                UPDATE plan_executions
                SET status = ?, field_results_json = ?, post_write_content_json = ?,
                    completed_at = ?
                WHERE workspace_id = ? AND id = ?
                """,
                (
                    final_status,
                    json.dumps(field_results, ensure_ascii=False, sort_keys=True),
                    json.dumps(post_content, ensure_ascii=False, sort_keys=True)
                    if post_content
                    else None,
                    completed_at,
                    workspace_id,
                    execution_id,
                ),
            )
            next_plan_status = (
                "executed" if final_status == "succeeded" else "partially_failed"
            )
            conn.execute(
                "UPDATE optimization_plans SET status = ?, updated_at = ? WHERE workspace_id = ? AND id = ?",
                (next_plan_status, completed_at, workspace_id, plan["id"]),
            )
            if post_content:
                fingerprint = _content_fingerprint(post_content)
                conn.execute(
                    """
                    UPDATE products SET title = ?, description = ?, cover_image_url = ?,
                        tags_json = ?, benefits_json = ?, price_fen = ?,
                        content_fingerprint = ?, freshness_at = ?, updated_at = ?
                    WHERE workspace_id = ? AND id = ?
                    """,
                    (
                        post_content["title"],
                        post_content["description"],
                        post_content.get("coverImageUrl"),
                        json.dumps(post_content["tags"], ensure_ascii=False),
                        json.dumps(post_content["benefits"], ensure_ascii=False),
                        post_content["priceFen"],
                        fingerprint,
                        completed_at,
                        completed_at,
                        workspace_id,
                        plan["product_id"],
                    ),
                )
                conn.execute(
                    """
                    INSERT OR IGNORE INTO product_versions(
                        id, workspace_id, product_id, fingerprint, content_json, captured_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        f"version_{uuid.uuid4().hex}",
                        workspace_id,
                        plan["product_id"],
                        fingerprint,
                        json.dumps(post_content, ensure_ascii=False, sort_keys=True),
                        completed_at,
                    ),
                )
            conn.execute(
                """
                INSERT INTO audit_events(
                    id, workspace_id, action, entity_type, entity_id,
                    outcome, summary, created_at
                ) VALUES (?, ?, 'execution.verify', 'plan_execution', ?, ?, ?, ?)
                """,
                (
                    f"audit_{uuid.uuid4().hex}",
                    workspace_id,
                    execution_id,
                    "success" if final_status == "succeeded" else "failure",
                    f"逐字段重读验证结果：{final_status}。",
                    completed_at,
                ),
            )
            updated = self._execution_row(conn, workspace_id, execution_id)
        return self._execution_to_dict(updated)

    def get_plan_execution(
        self, workspace_id: str, execution_id: str
    ) -> dict[str, Any]:
        self.initialize()
        with self.database.connection() as conn:
            return self._execution_to_dict(
                self._execution_row(conn, workspace_id, execution_id)
            )

    def create_rollback_plan(
        self, workspace_id: str, execution_id: str
    ) -> dict[str, Any]:
        self.initialize()
        now = _iso_now()
        with self.database.transaction() as conn:
            execution = self._execution_row(conn, workspace_id, execution_id)
            if execution["status"] not in {"succeeded", "partial"}:
                raise StoreBrainServiceError(
                    "INVALID_STATE_TRANSITION", "当前执行不能创建回滚。", status=409
                )
            original = json.loads(execution["rollback_snapshot_json"])
            current = json.loads(execution["post_write_content_json"] or "null")
            if not current:
                raise StoreBrainServiceError(
                    "EXECUTION_VERIFICATION_UNKNOWN",
                    "缺少已验证的线上版本。",
                    status=409,
                )
            source_plan = self._plan_row(conn, workspace_id, execution["plan_id"])
            source_changes = json.loads(source_plan["changes_json"])
            changes = []
            baseline_keys = {
                "benefits": "benefits",
                "cover": "coverImageUrl",
                "description": "description",
                "price": "priceFen",
                "tags": "tags",
                "title": "title",
            }
            for change in source_changes:
                field = change["field"]
                changes.append({
                    "field": field,
                    "proposed_value": original[baseline_keys[field]],
                    "rationale": f"恢复执行 {execution_id} 前的已验证快照",
                    "source_evidence_ids": [],
                })
            plan_id = f"plan_{uuid.uuid4().hex}"
            approval_id = f"approval_{uuid.uuid4().hex}"
            baseline_fingerprint = _content_fingerprint(current)
            findings = [
                {
                    "code": "READY",
                    "field": None,
                    "message": "回滚内容来自执行前快照，仍需重新审批。",
                    "severity": "info",
                }
            ]
            conn.execute(
                """
                INSERT INTO optimization_plans(
                    id, workspace_id, product_id, status, baseline_fingerprint,
                    baseline_captured_at, baseline_content_json, changes_json,
                    validation_json, cost_fen, min_margin_rate, target_metric,
                    expected_direction, suggested_experiment_days, stop_condition,
                    rollback_point, risk_note, source_execution_id, source_kind,
                    created_at, updated_at
                ) VALUES (?, ?, ?, 'pending_approval', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'rollback', ?, ?)
                """,
                (
                    plan_id,
                    workspace_id,
                    source_plan["product_id"],
                    baseline_fingerprint,
                    now,
                    json.dumps(current, ensure_ascii=False, sort_keys=True),
                    json.dumps(changes, ensure_ascii=False, sort_keys=True),
                    json.dumps(findings, ensure_ascii=False, sort_keys=True),
                    source_plan["cost_fen"],
                    source_plan["min_margin_rate"],
                    source_plan["target_metric"],
                    source_plan["expected_direction"],
                    source_plan["suggested_experiment_days"],
                    source_plan["stop_condition"],
                    source_plan["rollback_point"],
                    source_plan["risk_note"],
                    execution_id,
                    now,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO approvals(
                    id, workspace_id, plan_id, status,
                    expected_plan_fingerprint, reviewer_note, expires_at, created_at
                ) VALUES (?, ?, ?, 'pending', ?, ?, ?, ?)
                """,
                (
                    approval_id,
                    workspace_id,
                    plan_id,
                    baseline_fingerprint,
                    f"回滚执行 {execution_id}",
                    (datetime.now(UTC) + timedelta(hours=24))
                    .isoformat()
                    .replace("+00:00", "Z"),
                    now,
                ),
            )
            row = self._plan_row(conn, workspace_id, plan_id)
        return self._plan_to_dict(row)

    def create_retry_plan(self, workspace_id: str, execution_id: str) -> dict[str, Any]:
        """Create one new approval containing only fields not verified successful."""
        self.initialize()
        now = _iso_now()
        with self.database.transaction() as conn:
            execution = self._execution_row(conn, workspace_id, execution_id)
            if execution["status"] not in {"failed", "partial", "verification_unknown"}:
                raise StoreBrainServiceError(
                    "INVALID_STATE_TRANSITION", "当前执行没有可重试字段。", status=409
                )
            existing = conn.execute(
                """
                SELECT * FROM optimization_plans
                WHERE workspace_id = ? AND source_execution_id = ? AND source_kind = 'retry'
                LIMIT 1
                """,
                (workspace_id, execution_id),
            ).fetchone()
            if existing is not None:
                return self._plan_to_dict(existing)
            failed_fields = {
                item["field"]
                for item in json.loads(execution["field_results_json"])
                if item["status"] != "succeeded"
            }
            source_plan = self._plan_row(conn, workspace_id, execution["plan_id"])
            changes = [
                item
                for item in json.loads(source_plan["changes_json"])
                if item["field"] in failed_fields
            ]
            if not changes:
                raise StoreBrainServiceError(
                    "INVALID_STATE_TRANSITION", "没有未成功字段可重试。", status=409
                )
            product = conn.execute(
                "SELECT * FROM products WHERE workspace_id = ? AND id = ?",
                (workspace_id, source_plan["product_id"]),
            ).fetchone()
            if product is None:
                raise StoreBrainServiceError("NOT_FOUND", "商品不存在。", status=404)
            baseline = self._product_to_dict(product)["content"]
            plan_id = f"plan_{uuid.uuid4().hex}"
            approval_id = f"approval_{uuid.uuid4().hex}"
            findings = [
                {
                    "code": "READY",
                    "field": None,
                    "message": "仅重试上次未成功字段，仍需重新审批。",
                    "severity": "info",
                }
            ]
            conn.execute(
                """
                INSERT INTO optimization_plans(
                    id, workspace_id, product_id, peer_group_id, status,
                    baseline_fingerprint, baseline_captured_at, baseline_content_json,
                    changes_json, validation_json, cost_fen, min_margin_rate,
                    target_metric, expected_direction, suggested_experiment_days,
                    stop_condition, rollback_point, risk_note,
                    source_execution_id, source_kind, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 'pending_approval', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'retry', ?, ?)
                """,
                (
                    plan_id,
                    workspace_id,
                    source_plan["product_id"],
                    source_plan["peer_group_id"],
                    product["content_fingerprint"],
                    product["freshness_at"],
                    json.dumps(baseline, ensure_ascii=False, sort_keys=True),
                    json.dumps(changes, ensure_ascii=False, sort_keys=True),
                    json.dumps(findings, ensure_ascii=False, sort_keys=True),
                    source_plan["cost_fen"],
                    source_plan["min_margin_rate"],
                    source_plan["target_metric"],
                    source_plan["expected_direction"],
                    source_plan["suggested_experiment_days"],
                    source_plan["stop_condition"],
                    source_plan["rollback_point"],
                    source_plan["risk_note"],
                    execution_id,
                    now,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO approvals(
                    id, workspace_id, plan_id, status,
                    expected_plan_fingerprint, reviewer_note, expires_at, created_at
                ) VALUES (?, ?, ?, 'pending', ?, ?, ?, ?)
                """,
                (
                    approval_id,
                    workspace_id,
                    plan_id,
                    product["content_fingerprint"],
                    f"重试执行 {execution_id} 的未成功字段",
                    (datetime.now(UTC) + timedelta(hours=24))
                    .isoformat()
                    .replace("+00:00", "Z"),
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO audit_events(
                    id, workspace_id, action, entity_type, entity_id,
                    outcome, summary, created_at
                ) VALUES (?, ?, 'execution.retry.request', 'plan_execution', ?, 'success', ?, ?)
                """,
                (
                    f"audit_{uuid.uuid4().hex}",
                    workspace_id,
                    execution_id,
                    f"为 {len(changes)} 个未成功字段创建新的人工审批。",
                    now,
                ),
            )
            created = self._plan_row(conn, workspace_id, plan_id)
        return self._plan_to_dict(created)

    def _complete_execution_from_verified_content(
        self,
        conn: sqlite3.Connection,
        *,
        workspace_id: str,
        execution_id: str,
        plan: sqlite3.Row,
        changes: list[dict[str, Any]],
        content: dict[str, Any],
        now: str,
        audit_action: str,
        audit_summary: str,
    ) -> sqlite3.Row:
        field_results = [
            {
                "error_code": None,
                "field": item["field"],
                "status": "succeeded",
                "verified_at": now,
            }
            for item in changes
        ]
        fingerprint = _content_fingerprint(content)
        conn.execute(
            """
            UPDATE plan_executions
            SET status = 'succeeded', field_results_json = ?,
                post_write_content_json = ?, completed_at = ?
            WHERE workspace_id = ? AND id = ?
            """,
            (
                json.dumps(field_results, ensure_ascii=False, sort_keys=True),
                json.dumps(content, ensure_ascii=False, sort_keys=True),
                now,
                workspace_id,
                execution_id,
            ),
        )
        conn.execute(
            "UPDATE optimization_plans SET status = 'executed', updated_at = ? WHERE workspace_id = ? AND id = ?",
            (now, workspace_id, plan["id"]),
        )
        conn.execute(
            """
            UPDATE products SET title = ?, description = ?, cover_image_url = ?,
                tags_json = ?, benefits_json = ?, price_fen = ?,
                content_fingerprint = ?, freshness_at = ?, updated_at = ?
            WHERE workspace_id = ? AND id = ?
            """,
            (
                content["title"],
                content["description"],
                content.get("coverImageUrl"),
                json.dumps(content["tags"], ensure_ascii=False),
                json.dumps(content["benefits"], ensure_ascii=False),
                content["priceFen"],
                fingerprint,
                now,
                now,
                workspace_id,
                plan["product_id"],
            ),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO product_versions(
                id, workspace_id, product_id, fingerprint, content_json, captured_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                f"version_{uuid.uuid4().hex}",
                workspace_id,
                plan["product_id"],
                fingerprint,
                json.dumps(content, ensure_ascii=False, sort_keys=True),
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO audit_events(
                id, workspace_id, action, entity_type, entity_id,
                outcome, summary, created_at
            ) VALUES (?, ?, ?, 'plan_execution', ?, 'success', ?, ?)
            """,
            (
                f"audit_{uuid.uuid4().hex}",
                workspace_id,
                audit_action,
                execution_id,
                audit_summary,
                now,
            ),
        )
        return self._execution_row(conn, workspace_id, execution_id)

    def verify_platform_review_execution(
        self,
        workspace_id: str,
        execution_id: str,
        *,
        platform_product_id: str,
        content: dict[str, Any],
    ) -> dict[str, Any]:
        """Resolve an async platform review only from a fresh allowlisted read."""
        self.initialize()
        now = _iso_now()
        content_keys = {
            "benefits": "benefits",
            "cover": "coverImageUrl",
            "description": "description",
            "price": "priceFen",
            "tags": "tags",
            "title": "title",
        }
        with self.database.transaction() as conn:
            execution = self._execution_row(conn, workspace_id, execution_id)
            field_results = json.loads(execution["field_results_json"])
            if execution["status"] != "running" or {
                item.get("status") for item in field_results
            } != {"pending_review"}:
                raise StoreBrainServiceError(
                    "INVALID_STATE_TRANSITION",
                    "当前执行没有待验真的平台审核。",
                    status=409,
                )
            plan = self._plan_row(conn, workspace_id, execution["plan_id"])
            product = conn.execute(
                "SELECT * FROM products WHERE workspace_id = ? AND id = ?",
                (workspace_id, plan["product_id"]),
            ).fetchone()
            if product is None or product["platform_product_id"] != platform_product_id:
                raise StoreBrainServiceError(
                    "INVALID_REQUEST", "重读商品与平台审核任务不匹配。", status=400
                )
            changes = json.loads(plan["changes_json"])
            proposed_matches = all(
                content.get(content_keys[item["field"]]) == item["proposed_value"]
                for item in changes
            )
            if proposed_matches:
                updated = self._complete_execution_from_verified_content(
                    conn,
                    workspace_id=workspace_id,
                    execution_id=execution_id,
                    plan=plan,
                    changes=changes,
                    content=content,
                    now=now,
                    audit_action="execution.review_verified",
                    audit_summary="平台审核结果已通过专用会话重读并逐字段验证。",
                )
                return self._execution_to_dict(updated)

            baseline = json.loads(plan["baseline_content_json"])
            baseline_matches = all(
                content.get(content_keys[item["field"]])
                == baseline.get(content_keys[item["field"]])
                for item in changes
            )
            if not baseline_matches:
                raise StoreBrainServiceError(
                    "BASELINE_CONFLICT",
                    "平台当前值既不是审核前基线，也不是已批准的新值，请人工核对。",
                    status=409,
                )
            conn.execute(
                """
                INSERT INTO audit_events(
                    id, workspace_id, action, entity_type, entity_id,
                    outcome, summary, created_at
                ) VALUES (?, ?, 'execution.review_check', 'plan_execution', ?, 'unknown', ?, ?)
                """,
                (
                    f"audit_{uuid.uuid4().hex}",
                    workspace_id,
                    execution_id,
                    "平台仍显示审核前基线，继续等待；未创建回滚审批。",
                    now,
                ),
            )
            updated = self._execution_row(conn, workspace_id, execution_id)
        return self._execution_to_dict(updated)

    def verify_manual_execution(
        self,
        workspace_id: str,
        execution_id: str,
        *,
        platform_product_id: str,
        content: dict[str, Any],
    ) -> dict[str, Any]:
        """Close an operator-handled task only after a fresh allowlisted platform read."""
        self.initialize()
        now = _iso_now()
        with self.database.transaction() as conn:
            execution = self._execution_row(conn, workspace_id, execution_id)
            if execution["status"] not in {"failed", "partial", "verification_unknown"}:
                raise StoreBrainServiceError(
                    "INVALID_STATE_TRANSITION", "当前执行不需要人工重读。", status=409
                )
            plan = self._plan_row(conn, workspace_id, execution["plan_id"])
            product = conn.execute(
                "SELECT * FROM products WHERE workspace_id = ? AND id = ?",
                (workspace_id, plan["product_id"]),
            ).fetchone()
            if product is None or product["platform_product_id"] != platform_product_id:
                raise StoreBrainServiceError(
                    "INVALID_REQUEST", "重读商品与执行任务不匹配。", status=400
                )
            content_keys = {
                "benefits": "benefits",
                "cover": "coverImageUrl",
                "description": "description",
                "price": "priceFen",
                "tags": "tags",
                "title": "title",
            }
            changes = json.loads(plan["changes_json"])
            mismatched = [
                item["field"]
                for item in changes
                if content.get(content_keys[item["field"]]) != item["proposed_value"]
            ]
            if mismatched:
                raise StoreBrainServiceError(
                    "EXECUTION_VERIFICATION_UNKNOWN",
                    f"线上重读仍未匹配已批准字段：{', '.join(mismatched)}。",
                    status=409,
                )
            updated = self._complete_execution_from_verified_content(
                conn,
                workspace_id=workspace_id,
                execution_id=execution_id,
                plan=plan,
                changes=changes,
                content=content,
                now=now,
                audit_action="execution.manual_verify",
                audit_summary="人工处理后已通过专用会话重新读取并逐字段验证。",
            )
        return self._execution_to_dict(updated)

    def get_patrol_schedule(
        self, workspace_id: str, store_id: str
    ) -> dict[str, Any] | None:
        self.initialize()
        with self.database.connection() as conn:
            row = conn.execute(
                "SELECT * FROM patrol_schedules WHERE workspace_id = ? AND store_id = ?",
                (workspace_id, store_id),
            ).fetchone()
        return self._schedule_to_dict(row) if row else None

    def update_patrol_schedule(
        self,
        workspace_id: str,
        store_id: str,
        *,
        cron_expression: str,
        timezone: str,
        enabled: bool,
    ) -> dict[str, Any]:
        self.initialize()
        now = _iso_now()
        with self.database.connection() as conn:
            store = conn.execute(
                "SELECT 1 FROM stores WHERE workspace_id = ? AND id = ?",
                (workspace_id, store_id),
            ).fetchone()
            existing = conn.execute(
                "SELECT * FROM patrol_schedules WHERE workspace_id = ? AND store_id = ?",
                (workspace_id, store_id),
            ).fetchone()
        if store is None:
            raise StoreBrainServiceError("NOT_FOUND", "门店不存在。", status=404)
        try:
            cron_result = self.cron.upsert(
                cron_job_id=existing["cron_job_id"] if existing else None,
                schedule=cron_expression,
                store_id=store_id,
                enabled=enabled,
            )
        except (ImportError, OSError, ValueError):
            raise StoreBrainServiceError(
                "AGENT_UNAVAILABLE", "Hermes Cron 当前无法保存巡店计划。", status=503
            ) from None
        schedule_id = (
            existing["id"]
            if existing
            else "schedule_"
            + hashlib.sha256(f"{workspace_id}:{store_id}".encode()).hexdigest()[:24]
        )
        with self.database.transaction() as conn:
            conn.execute(
                """
                INSERT INTO patrol_schedules(
                    id, workspace_id, store_id, cron_job_id, cron_expression,
                    timezone, enabled, next_run_at, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(workspace_id, store_id) DO UPDATE SET
                    cron_job_id = excluded.cron_job_id,
                    cron_expression = excluded.cron_expression,
                    timezone = excluded.timezone,
                    enabled = excluded.enabled,
                    next_run_at = excluded.next_run_at,
                    updated_at = excluded.updated_at
                """,
                (
                    schedule_id,
                    workspace_id,
                    store_id,
                    cron_result["cron_job_id"],
                    cron_expression,
                    timezone,
                    1 if enabled else 0,
                    cron_result.get("next_run_at"),
                    now,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM patrol_schedules WHERE workspace_id = ? AND store_id = ?",
                (workspace_id, store_id),
            ).fetchone()
            conn.execute(
                """
                INSERT INTO audit_events(
                    id, workspace_id, action, entity_type, entity_id,
                    outcome, summary, created_at
                ) VALUES (?, ?, 'schedule.update', 'patrol_schedule', ?, 'success', ?, ?)
                """,
                (
                    f"audit_{uuid.uuid4().hex}",
                    workspace_id,
                    schedule_id,
                    "巡店计划已映射到 Hermes Cron；自动动作仅限读取、分析、草稿和提醒。",
                    now,
                ),
            )
        return self._schedule_to_dict(row)

    def delete_patrol_schedule(self, workspace_id: str, store_id: str) -> bool:
        self.initialize()
        now = _iso_now()
        with self.database.connection() as conn:
            row = conn.execute(
                "SELECT * FROM patrol_schedules WHERE workspace_id = ? AND store_id = ?",
                (workspace_id, store_id),
            ).fetchone()
            active = (
                conn.execute(
                    """
                    SELECT 1 FROM patrol_runs
                    WHERE workspace_id = ? AND schedule_id = ? AND status IN ('queued', 'running')
                    """,
                    (workspace_id, row["id"]),
                ).fetchone()
                if row is not None
                else None
            )
        if row is None:
            return False
        if active:
            raise StoreBrainServiceError(
                "INVALID_STATE_TRANSITION", "巡店运行中，不能删除计划。", status=409
            )
        cron_job_id = row["cron_job_id"]
        if cron_job_id:
            try:
                self.cron.remove(cron_job_id)
            except (ImportError, OSError, ValueError):
                raise StoreBrainServiceError(
                    "AGENT_UNAVAILABLE",
                    "Hermes Cron 当前无法删除巡店计划。",
                    status=503,
                ) from None
        with self.database.transaction() as conn:
            conn.execute(
                """
                UPDATE patrol_schedules
                SET cron_job_id = NULL, enabled = 0, next_run_at = NULL,
                    cron_expression = 'deleted', updated_at = ?
                WHERE workspace_id = ? AND id = ?
                """,
                (now, workspace_id, row["id"]),
            )
            conn.execute(
                """
                INSERT INTO audit_events(
                    id, workspace_id, action, entity_type, entity_id,
                    outcome, summary, created_at
                ) VALUES (?, ?, 'schedule.delete', 'patrol_schedule', ?, 'success', ?, ?)
                """,
                (
                    f"audit_{uuid.uuid4().hex}",
                    workspace_id,
                    row["id"],
                    "Hermes Cron 映射已删除；历史运行与审计保留。",
                    now,
                ),
            )
        return True

    def start_patrol(self, workspace_id: str, store_id: str) -> dict[str, Any]:
        self.initialize()
        now = _iso_now()
        started = perf_counter()
        trace_id = f"trace_{uuid.uuid4().hex}"
        run_id = f"patrol_run_{uuid.uuid4().hex}"
        steps: list[dict[str, Any]] = []
        stale_error: StoreBrainServiceError | None = None
        with self.database.transaction() as conn:
            schedule = conn.execute(
                "SELECT * FROM patrol_schedules WHERE workspace_id = ? AND store_id = ?",
                (workspace_id, store_id),
            ).fetchone()
            if schedule is None:
                store = conn.execute(
                    "SELECT 1 FROM stores WHERE workspace_id = ? AND id = ?",
                    (workspace_id, store_id),
                ).fetchone()
                if store is None:
                    raise StoreBrainServiceError(
                        "NOT_FOUND", "门店不存在。", status=404
                    )
                schedule_id = f"schedule_manual_{uuid.uuid4().hex}"
                conn.execute(
                    """
                    INSERT INTO patrol_schedules(
                        id, workspace_id, store_id, cron_expression, timezone,
                        enabled, created_at, updated_at
                    ) VALUES (?, ?, ?, 'manual', 'Asia/Shanghai', 0, ?, ?)
                    """,
                    (schedule_id, workspace_id, store_id, now, now),
                )
                schedule = conn.execute(
                    "SELECT * FROM patrol_schedules WHERE id = ?", (schedule_id,)
                ).fetchone()
            active = conn.execute(
                """
                SELECT * FROM patrol_runs
                WHERE workspace_id = ? AND schedule_id = ? AND status IN ('queued', 'running')
                ORDER BY created_at DESC LIMIT 1
                """,
                (workspace_id, schedule["id"]),
            ).fetchone()
            if active:
                return self._patrol_run_to_dict(active)
            latest = conn.execute(
                """
                SELECT MAX(freshness_at) freshness_at FROM products
                WHERE workspace_id = ? AND store_id = ?
                """,
                (workspace_id, store_id),
            ).fetchone()["freshness_at"]
            if not latest:
                stale_error = StoreBrainServiceError(
                    "DATA_STALE", "门店尚未完成商品同步。", status=409
                )
            elif self.clock() - _parse_datetime(latest) > timedelta(hours=24):
                stale_error = StoreBrainServiceError(
                    "DATA_STALE",
                    "最近一次商品同步已超过 24 小时；定时巡店已失败关闭，请先在 Desktop 验证登录并同步。",
                    status=409,
                )
            freshness_completed_at = _iso_now()
            steps.append({
                "completedAt": freshness_completed_at,
                "detail": (
                    str(stale_error)
                    if stale_error
                    else f"商品数据新鲜度检查通过：{latest}。"
                ),
                "name": "data_freshness",
                "startedAt": now,
                "status": "failed" if stale_error else "succeeded",
            })
            duration_ms = round((perf_counter() - started) * 1000)
            conn.execute(
                """
                INSERT INTO patrol_runs(
                    id, workspace_id, schedule_id, status, diagnoses_created,
                    error_code, error_message, trace_id, steps_json, duration_ms,
                    model_ref, cost_fen, created_at, completed_at
                ) VALUES (?, ?, ?, ?, 0, ?, ?, ?, ?, ?, 'local_rule_engine', 0, ?, ?)
                """,
                (
                    run_id,
                    workspace_id,
                    schedule["id"],
                    "failed" if stale_error else "running",
                    stale_error.code if stale_error else None,
                    str(stale_error)[:500] if stale_error else None,
                    trace_id,
                    json.dumps(steps, ensure_ascii=False, sort_keys=True),
                    duration_ms if stale_error else None,
                    now,
                    freshness_completed_at if stale_error else None,
                ),
            )
            if stale_error:
                conn.execute(
                    """
                    UPDATE patrol_schedules SET last_run_at = ?, updated_at = ?
                    WHERE workspace_id = ? AND id = ?
                    """,
                    (
                        freshness_completed_at,
                        freshness_completed_at,
                        workspace_id,
                        schedule["id"],
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO audit_events(
                        id, workspace_id, action, entity_type, entity_id,
                        outcome, summary, correlation_id, created_at
                    ) VALUES (?, ?, 'patrol.run', 'patrol_run', ?, 'failure', ?, ?, ?)
                    """,
                    (
                        f"audit_{uuid.uuid4().hex}",
                        workspace_id,
                        run_id,
                        f"只读巡店失败关闭：{stale_error.code}；未执行任何平台写入。",
                        trace_id,
                        freshness_completed_at,
                    ),
                )

        if stale_error:
            raise stale_error

        diagnoses_created = 0
        error_message = None
        try:
            with self.database.connection() as conn:
                product_ids = [
                    row["id"]
                    for row in conn.execute(
                        "SELECT id FROM products WHERE workspace_id = ? AND store_id = ?",
                        (workspace_id, store_id),
                    ).fetchall()
                ]
            for product_id in product_ids:
                step_started_at = _iso_now()
                try:
                    created = len(
                        self.regenerate_diagnoses(workspace_id, product_id)["items"]
                    )
                    diagnoses_created += created
                    steps.append({
                        "completedAt": _iso_now(),
                        "detail": f"商品 {product_id} 生成 {created} 条诊断。",
                        "name": "diagnose_product",
                        "productId": product_id,
                        "startedAt": step_started_at,
                        "status": "succeeded",
                    })
                except StoreBrainServiceError as error:
                    steps.append({
                        "completedAt": _iso_now(),
                        "detail": f"商品诊断失败：{error.code}。",
                        "name": "diagnose_product",
                        "productId": product_id,
                        "startedAt": step_started_at,
                        "status": "failed",
                    })
                    raise
            final_status = "succeeded"
            error_code = None
        except StoreBrainServiceError as error:
            final_status = "partial" if diagnoses_created else "failed"
            error_code = error.code
            error_message = str(error)[:500]
        except Exception:
            final_status = "partial" if diagnoses_created else "failed"
            error_code = "PATROL_FAILED"
            error_message = "巡店分析出现未预期错误。"
            steps.append({
                "completedAt": _iso_now(),
                "detail": error_message,
                "name": "diagnose_product",
                "startedAt": now,
                "status": "failed",
            })
        completed_at = _iso_now()
        duration_ms = round((perf_counter() - started) * 1000)
        with self.database.transaction() as conn:
            conn.execute(
                """
                UPDATE patrol_runs
                SET status = ?, diagnoses_created = ?, error_code = ?,
                    error_message = ?, steps_json = ?, duration_ms = ?, completed_at = ?
                WHERE workspace_id = ? AND id = ?
                """,
                (
                    final_status,
                    diagnoses_created,
                    error_code,
                    error_message,
                    json.dumps(steps, ensure_ascii=False, sort_keys=True),
                    duration_ms,
                    completed_at,
                    workspace_id,
                    run_id,
                ),
            )
            conn.execute(
                """
                UPDATE patrol_schedules SET last_run_at = ?, updated_at = ?
                WHERE workspace_id = ? AND id = ?
                """,
                (completed_at, completed_at, workspace_id, schedule["id"]),
            )
            conn.execute(
                """
                INSERT INTO audit_events(
                    id, workspace_id, action, entity_type, entity_id,
                    outcome, summary, correlation_id, created_at
                ) VALUES (?, ?, 'patrol.run', 'patrol_run', ?, ?, ?, ?, ?)
                """,
                (
                    f"audit_{uuid.uuid4().hex}",
                    workspace_id,
                    run_id,
                    "success" if final_status == "succeeded" else "failure",
                    f"只读巡店完成，生成 {diagnoses_created} 条诊断；未配置任何自动平台写入。",
                    trace_id,
                    completed_at,
                ),
            )
            row = conn.execute(
                "SELECT * FROM patrol_runs WHERE id = ?", (run_id,)
            ).fetchone()
        return self._patrol_run_to_dict(row)

    def list_patrol_runs(
        self,
        workspace_id: str,
        schedule_id: str,
        *,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        self.initialize()
        parameters: list[Any] = [workspace_id, schedule_id]
        cursor_clause = ""
        if cursor:
            cursor_row = self.database.fetchone(
                "SELECT created_at FROM patrol_runs WHERE workspace_id = ? AND id = ?",
                (workspace_id, cursor),
            )
            if cursor_row:
                cursor_clause = " AND created_at < ?"
                parameters.append(cursor_row["created_at"])
        parameters.append(limit + 1)
        with self.database.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM patrol_runs
                WHERE workspace_id = ? AND schedule_id = ?{cursor_clause}
                ORDER BY created_at DESC LIMIT ?
                """,
                parameters,
            ).fetchall()
        return {
            "items": [self._patrol_run_to_dict(row) for row in rows[:limit]],
            "nextCursor": rows[limit - 1]["id"] if len(rows) > limit else None,
        }

    def get_patrol_report(self, workspace_id: str, run_id: str) -> dict[str, Any]:
        """Build a sanitized, reproducible report from one completed patrol run."""
        self.initialize()
        with self.database.connection() as conn:
            run = conn.execute(
                """
                SELECT r.*, s.store_id
                FROM patrol_runs r
                JOIN patrol_schedules s ON s.id = r.schedule_id
                WHERE r.workspace_id = ? AND r.id = ?
                """,
                (workspace_id, run_id),
            ).fetchone()
            if run is None:
                raise StoreBrainServiceError(
                    "NOT_FOUND", "巡店报告不存在。", status=404
                )
            if run["status"] in {"queued", "running"}:
                raise StoreBrainServiceError(
                    "INVALID_STATE_TRANSITION",
                    "巡店尚未完成，暂时不能生成报告。",
                    status=409,
                )
            products = conn.execute(
                """
                SELECT * FROM products
                WHERE workspace_id = ? AND store_id = ?
                ORDER BY id
                """,
                (workspace_id, run["store_id"]),
            ).fetchall()
            latest_range = conn.execute(
                """
                SELECT m.range_from, m.range_to, m.timezone
                FROM product_metrics m
                JOIN products p
                  ON p.workspace_id = m.workspace_id AND p.id = m.product_id
                WHERE m.workspace_id = ? AND p.store_id = ?
                ORDER BY m.range_to DESC, m.freshness_at DESC
                LIMIT 1
                """,
                (workspace_id, run["store_id"]),
            ).fetchone()
            store_metric = conn.execute(
                """
                SELECT * FROM store_metrics
                WHERE workspace_id = ? AND store_id = ?
                ORDER BY range_to DESC, freshness_at DESC
                LIMIT 1
                """,
                (workspace_id, run["store_id"]),
            ).fetchone()
            metrics = []
            if latest_range is not None:
                metrics = conn.execute(
                    """
                    SELECT m.* FROM product_metrics m
                    JOIN products p
                      ON p.workspace_id = m.workspace_id AND p.id = m.product_id
                    WHERE m.workspace_id = ? AND p.store_id = ?
                      AND m.range_from = ? AND m.range_to = ? AND m.timezone = ?
                    ORDER BY m.product_id
                    """,
                    (
                        workspace_id,
                        run["store_id"],
                        latest_range["range_from"],
                        latest_range["range_to"],
                        latest_range["timezone"],
                    ),
                ).fetchall()
            diagnoses = conn.execute(
                """
                SELECT d.*, p.title product_title
                FROM product_diagnoses d
                JOIN products p
                  ON p.workspace_id = d.workspace_id AND p.id = d.product_id
                WHERE d.workspace_id = ? AND p.store_id = ?
                  AND d.created_at <= COALESCE(?, d.created_at)
                  AND d.run_id = (
                    SELECT dr.id FROM diagnosis_runs dr
                    WHERE dr.workspace_id = d.workspace_id
                      AND dr.product_id = d.product_id
                      AND dr.created_at <= COALESCE(?, dr.created_at)
                    ORDER BY dr.created_at DESC LIMIT 1
                  )
                ORDER BY d.opportunity_score DESC, d.id
                LIMIT 3
                """,
                (
                    workspace_id,
                    run["store_id"],
                    run["completed_at"],
                    run["completed_at"],
                ),
            ).fetchall()

        metric_values = {
            "gmv": [row["gmv_fen"] for row in metrics],
            "orders": [row["orders"] for row in metrics],
            "refunds": [row["refunds"] for row in metrics],
            "visitors": [row["visitors"] for row in metrics],
        }

        def total_or_none(values: list[int | None]) -> int | None:
            return (
                sum(value for value in values if value is not None)
                if any(value is not None for value in values)
                else None
            )

        gmv = total_or_none(metric_values["gmv"])
        orders = total_or_none(metric_values["orders"])
        refunds = total_or_none(metric_values["refunds"])
        visitors = total_or_none(metric_values["visitors"])
        refund_amount = None
        verified_amount = None
        verified_orders = None
        if store_metric is not None:
            gmv = store_metric["gmv_fen"]
            orders = store_metric["orders"]
            refund_amount = store_metric["refund_amount_fen"]
            verified_amount = store_metric["verified_amount_fen"]
            verified_orders = store_metric["verified_orders"]
            visitors = store_metric["visitors"]
        timestamps = [row["freshness_at"] for row in products]
        timestamps.extend(row["freshness_at"] for row in metrics)
        if store_metric is not None:
            timestamps.append(store_metric["freshness_at"])
        data_as_of = (
            min(timestamps) if timestamps else run["completed_at"] or run["created_at"]
        )
        return {
            "dataAsOf": data_as_of,
            "generatedAt": run["completed_at"] or run["created_at"],
            "id": f"report_{run_id}",
            "metricCompleteness": {
                "authorizedProductCount": len(metrics),
                "storeAggregateAvailable": store_metric is not None,
                "totalProductCount": len(products),
            },
            "priorities": [
                {
                    "dimension": row["dimension"],
                    "evidenceIds": json.loads(row["evidence_ids_json"]),
                    "opportunityScore": row["opportunity_score"],
                    "productId": row["product_id"],
                    "productTitle": row["product_title"],
                    "recommendation": row["recommendation"],
                    "severity": row["severity"],
                }
                for row in diagnoses
            ],
            "range": (
                {
                    "from": (store_metric or latest_range)["range_from"],
                    "timezone": (store_metric or latest_range)["timezone"],
                    "to": (store_metric or latest_range)["range_to"],
                }
                if store_metric is not None or latest_range is not None
                else None
            ),
            "runId": run_id,
            "storeId": run["store_id"],
            "summary": {
                "activeProducts": sum(row["status"] == "active" for row in products),
                "conversionRate": orders / visitors
                if orders is not None and visitors
                else None,
                "diagnosesCreated": run["diagnoses_created"],
                "grossMerchandiseValueFen": gmv,
                "orders": orders,
                "refundAmountFen": refund_amount,
                "refunds": refunds,
                "totalProducts": len(products),
                "unitPriceFen": round(gmv / orders)
                if gmv is not None and orders
                else None,
                "verifiedAmountFen": verified_amount,
                "verifiedOrders": verified_orders,
            },
        }

    def start_experiment(self, workspace_id: str, plan_id: str) -> dict[str, Any]:
        self.initialize()
        now = _iso_now()
        with self.database.transaction() as conn:
            existing = conn.execute(
                "SELECT * FROM store_experiments WHERE workspace_id = ? AND plan_id = ?",
                (workspace_id, plan_id),
            ).fetchone()
            if existing:
                return self._experiment_to_dict(existing)
            plan = self._plan_row(conn, workspace_id, plan_id)
            if plan["status"] not in {"executed", "partially_failed"}:
                raise StoreBrainServiceError(
                    "INVALID_STATE_TRANSITION", "方案尚未完成验证执行。", status=409
                )
            metric = self._latest_metric_row(conn, workspace_id, plan["product_id"])
            metric_name = plan["target_metric"]
            metric_column = {
                "conversion_rate": "conversion_rate",
                "gmv": "gmv_fen",
                "orders": "orders",
                "unit_price": "unit_price_fen",
            }[metric_name]
            if metric is None or metric[metric_column] is None:
                raise StoreBrainServiceError(
                    "DATA_NOT_AUTHORIZED",
                    "目标指标尚未授权或没有基线数据，不能开始效果实验。",
                    status=409,
                )
            baseline = (
                {
                    "conversionRate": metric["conversion_rate"],
                    "grossMerchandiseValueFen": metric["gmv_fen"],
                    "orders": metric["orders"],
                    "unitPriceFen": metric["unit_price_fen"],
                }
                if metric
                else {}
            )
            baseline_range = {
                "from": metric["range_from"],
                "timezone": metric["timezone"],
                "to": metric["range_to"],
            }
            variables = [item["field"] for item in json.loads(plan["changes_json"])]
            experiment_id = f"experiment_{uuid.uuid4().hex}"
            conn.execute(
                """
                INSERT INTO store_experiments(
                    id, workspace_id, plan_id, product_id, metric, status,
                    baseline_json, variables_json, baseline_range_json,
                    duration_days, stop_condition, profit_guard_rate,
                    target_direction, starts_at, created_at
                ) VALUES (?, ?, ?, ?, ?, 'running', ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    experiment_id,
                    workspace_id,
                    plan_id,
                    plan["product_id"],
                    metric_name,
                    json.dumps(baseline, ensure_ascii=False, sort_keys=True),
                    json.dumps(variables, ensure_ascii=False, sort_keys=True),
                    json.dumps(baseline_range, ensure_ascii=False, sort_keys=True),
                    plan["suggested_experiment_days"],
                    plan["stop_condition"],
                    plan["min_margin_rate"],
                    plan["expected_direction"],
                    now,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM store_experiments WHERE id = ?", (experiment_id,)
            ).fetchone()
        return self._experiment_to_dict(row)

    def list_experiments(
        self,
        workspace_id: str,
        product_id: str,
        *,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        self.initialize()
        parameters: list[Any] = [workspace_id, product_id]
        cursor_clause = ""
        if cursor:
            cursor_row = self.database.fetchone(
                "SELECT created_at FROM store_experiments WHERE workspace_id = ? AND id = ?",
                (workspace_id, cursor),
            )
            if cursor_row:
                cursor_clause = " AND created_at < ?"
                parameters.append(cursor_row["created_at"])
        parameters.append(limit + 1)
        with self.database.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM store_experiments
                WHERE workspace_id = ? AND product_id = ?{cursor_clause}
                ORDER BY created_at DESC LIMIT ?
                """,
                parameters,
            ).fetchall()
        return {
            "items": [self._experiment_to_dict(row) for row in rows[:limit]],
            "nextCursor": rows[limit - 1]["id"] if len(rows) > limit else None,
        }

    def complete_experiment(
        self,
        workspace_id: str,
        experiment_id: str,
        *,
        decision: str,
        note: str,
    ) -> dict[str, Any]:
        self.initialize()
        if decision not in {"keep", "rerun", "rollback"} or not note.strip():
            raise StoreBrainServiceError(
                "INVALID_REQUEST", "实验复盘必须选择决策并填写说明。", status=400
            )
        now = _iso_now()
        rollback_execution_id: str | None = None
        with self.database.transaction() as conn:
            experiment = conn.execute(
                "SELECT * FROM store_experiments WHERE workspace_id = ? AND id = ?",
                (workspace_id, experiment_id),
            ).fetchone()
            if experiment is None:
                raise StoreBrainServiceError("NOT_FOUND", "实验不存在。", status=404)
            if experiment["status"] != "running":
                raise StoreBrainServiceError(
                    "INVALID_STATE_TRANSITION", "实验已经结束。", status=409
                )
            metric = self._latest_metric_row(
                conn, workspace_id, experiment["product_id"]
            )
            observed = (
                {
                    "conversionRate": metric["conversion_rate"],
                    "grossMerchandiseValueFen": metric["gmv_fen"],
                    "orders": metric["orders"],
                    "unitPriceFen": metric["unit_price_fen"],
                }
                if metric
                else {}
            )
            baseline = json.loads(experiment["baseline_json"])
            baseline_range = json.loads(experiment["baseline_range_json"])
            if (
                metric is None
                or not baseline_range
                or _parse_datetime(metric["range_to"])
                <= _parse_datetime(baseline_range["to"])
            ):
                raise StoreBrainServiceError(
                    "DATA_STALE",
                    "实验开始后尚无新的经营指标，请先同步实验期数据。",
                    status=409,
                )
            interpretation = (
                "当前只有前后相关性数据，不能证明本次改动造成了指标变化。"
                if baseline and observed
                else "经营指标尚未授权或实验期数据不足，不能判断效果。"
            )
            result = {
                "decision": decision,
                "interpretation": interpretation,
                "note": note.strip(),
                "observed": observed,
            }
            next_status = "running" if decision == "rerun" else "completed"
            next_baseline = observed if decision == "rerun" else baseline
            next_range = (
                {
                    "from": metric["range_from"],
                    "timezone": metric["timezone"],
                    "to": metric["range_to"],
                }
                if decision == "rerun"
                else baseline_range
            )
            conn.execute(
                """
                UPDATE store_experiments
                SET status = ?, result_json = ?, ends_at = ?, baseline_json = ?,
                    baseline_range_json = ?, starts_at = ?
                WHERE workspace_id = ? AND id = ?
                """,
                (
                    next_status,
                    json.dumps(result, ensure_ascii=False, sort_keys=True),
                    None if decision == "rerun" else now,
                    json.dumps(next_baseline, ensure_ascii=False, sort_keys=True),
                    json.dumps(next_range, ensure_ascii=False, sort_keys=True),
                    now if decision == "rerun" else experiment["starts_at"],
                    workspace_id,
                    experiment_id,
                ),
            )
            if decision == "rollback":
                execution = conn.execute(
                    """
                    SELECT id FROM plan_executions
                    WHERE workspace_id = ? AND plan_id = ? AND status IN ('succeeded', 'partial')
                    ORDER BY completed_at DESC LIMIT 1
                    """,
                    (workspace_id, experiment["plan_id"]),
                ).fetchone()
                rollback_execution_id = execution["id"] if execution else None
                if rollback_execution_id is None:
                    raise StoreBrainServiceError(
                        "INVALID_STATE_TRANSITION",
                        "实验没有可回滚的执行快照。",
                        status=409,
                    )
            conn.execute(
                """
                INSERT INTO audit_events(
                    id, workspace_id, action, entity_type, entity_id,
                    outcome, summary, created_at
                ) VALUES (?, ?, 'experiment.review', 'store_experiment', ?, 'success', ?, ?)
                """,
                (
                    f"audit_{uuid.uuid4().hex}",
                    workspace_id,
                    experiment_id,
                    f"实验复盘决策：{decision}；未把相关性描述为因果。",
                    now,
                ),
            )
            updated = conn.execute(
                "SELECT * FROM store_experiments WHERE id = ?", (experiment_id,)
            ).fetchone()
        if rollback_execution_id:
            self.create_rollback_plan(workspace_id, rollback_execution_id)
        return self._experiment_to_dict(updated)

    def list_audit_events(
        self,
        workspace_id: str,
        *,
        cursor: str | None,
        limit: int,
        entity_id: str | None,
        entity_type: str | None,
        outcome: str | None,
    ) -> dict[str, Any]:
        self.initialize()
        clauses = ["workspace_id = ?"]
        parameters: list[Any] = [workspace_id]
        for column, value in (
            ("entity_id", entity_id),
            ("entity_type", entity_type),
            ("outcome", outcome),
        ):
            if value:
                clauses.append(f"{column} = ?")
                parameters.append(value)
        if cursor:
            cursor_row = self.database.fetchone(
                "SELECT created_at FROM audit_events WHERE workspace_id = ? AND id = ?",
                (workspace_id, cursor),
            )
            if cursor_row:
                clauses.append("created_at < ?")
                parameters.append(cursor_row["created_at"])
        parameters.append(limit + 1)
        with self.database.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM audit_events WHERE {" AND ".join(clauses)}
                ORDER BY created_at DESC, id DESC LIMIT ?
                """,
                parameters,
            ).fetchall()
        return {
            "items": [self._audit_to_dict(row) for row in rows[:limit]],
            "nextCursor": rows[limit - 1]["id"] if len(rows) > limit else None,
        }

    @staticmethod
    def _capabilities(read: bool, *, business_metrics: bool = False) -> dict[str, bool]:
        return {
            "canReadBusinessMetrics": read and business_metrics,
            "canReadProducts": read,
            "canWriteBenefits": False,
            "canWriteDescription": False,
            "canWriteImages": False,
            "canWritePrice": False,
            "canWriteTags": False,
            "canWriteTitle": False,
        }

    @staticmethod
    def _sync_row(
        conn: sqlite3.Connection, workspace_id: str, sync_run_id: str
    ) -> sqlite3.Row:
        row = conn.execute(
            "SELECT * FROM sync_runs WHERE workspace_id = ? AND id = ?",
            (workspace_id, sync_run_id),
        ).fetchone()
        if row is None:
            raise StoreBrainServiceError("NOT_FOUND", "同步任务不存在。", status=404)
        return row

    @staticmethod
    def _plan_row(
        conn: sqlite3.Connection, workspace_id: str, plan_id: str
    ) -> sqlite3.Row:
        row = conn.execute(
            "SELECT * FROM optimization_plans WHERE workspace_id = ? AND id = ?",
            (workspace_id, plan_id),
        ).fetchone()
        if row is None:
            raise StoreBrainServiceError("NOT_FOUND", "优化方案不存在。", status=404)
        return row

    @staticmethod
    def _asset_task_row(
        conn: sqlite3.Connection, workspace_id: str, task_id: str
    ) -> sqlite3.Row:
        row = conn.execute(
            "SELECT * FROM generated_asset_tasks WHERE workspace_id = ? AND id = ?",
            (workspace_id, task_id),
        ).fetchone()
        if row is None:
            raise StoreBrainServiceError("NOT_FOUND", "生图任务不存在。", status=404)
        return row

    @staticmethod
    def _approval_row(
        conn: sqlite3.Connection, workspace_id: str, approval_id: str
    ) -> sqlite3.Row:
        row = conn.execute(
            "SELECT * FROM approvals WHERE workspace_id = ? AND id = ?",
            (workspace_id, approval_id),
        ).fetchone()
        if row is None:
            raise StoreBrainServiceError("NOT_FOUND", "审批记录不存在。", status=404)
        return row

    @staticmethod
    def _execution_row(
        conn: sqlite3.Connection, workspace_id: str, execution_id: str
    ) -> sqlite3.Row:
        row = conn.execute(
            "SELECT * FROM plan_executions WHERE workspace_id = ? AND id = ?",
            (workspace_id, execution_id),
        ).fetchone()
        if row is None:
            raise StoreBrainServiceError("NOT_FOUND", "执行记录不存在。", status=404)
        return row

    @staticmethod
    def _sync_to_dict(conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
        resources = conn.execute(
            "SELECT * FROM sync_resource_results WHERE sync_run_id = ? ORDER BY rowid",
            (row["id"],),
        ).fetchall()
        return {
            "completedAt": row["completed_at"],
            "createdAt": row["created_at"],
            "cursor": row["cursor"],
            "id": row["id"],
            "range": {
                "from": row["range_from"],
                "to": row["range_to"],
                "timezone": row["timezone"],
            },
            "resources": [
                {
                    "errorCode": resource["error_code"],
                    "errorMessage": resource["error_message"],
                    "recordsRead": resource["records_read"],
                    "recordsWritten": resource["records_written"],
                    "resource": resource["resource"],
                    "status": resource["status"],
                }
                for resource in resources
            ],
            "startedAt": row["started_at"],
            "status": row["status"],
            "storeId": row["store_id"],
        }

    @staticmethod
    def _latest_metric_row(
        conn: sqlite3.Connection, workspace_id: str, product_id: str
    ) -> sqlite3.Row | None:
        return conn.execute(
            """
            SELECT * FROM product_metrics
            WHERE workspace_id = ? AND product_id = ?
            ORDER BY freshness_at DESC, range_to DESC
            LIMIT 1
            """,
            (workspace_id, product_id),
        ).fetchone()

    @staticmethod
    def _product_to_dict(
        row: sqlite3.Row, metric: sqlite3.Row | None = None
    ) -> dict[str, Any]:
        range_value = (
            {
                "from": metric["range_from"],
                "to": metric["range_to"],
                "timezone": metric["timezone"],
            }
            if metric is not None
            else {
                "from": row["freshness_at"],
                "to": row["freshness_at"],
                "timezone": "Asia/Shanghai",
            }
        )
        return {
            "content": {
                "benefits": json.loads(row["benefits_json"]),
                "coverImageUrl": row["cover_image_url"],
                "description": row["description"],
                "priceFen": row["price_fen"],
                "tags": json.loads(row["tags_json"]),
                "title": row["title"],
            },
            "freshnessAt": row["freshness_at"],
            "id": row["id"],
            "metrics": {
                "conversionRate": metric["conversion_rate"] if metric else None,
                "grossMerchandiseValueFen": metric["gmv_fen"] if metric else None,
                "impressions": metric["impressions"] if metric else None,
                "orders": metric["orders"] if metric else None,
                "range": range_value,
                "refunds": metric["refunds"] if metric else None,
                "unitPriceFen": metric["unit_price_fen"] if metric else None,
                "visitors": metric["visitors"] if metric else None,
            },
            "platformDisplayedSales": row["platform_displayed_sales"],
            "platformProductId": row["platform_product_id"],
            "status": row["status"],
            "storeId": row["store_id"],
            "updatedAt": row["updated_at"],
        }

    @staticmethod
    def _diagnosis_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "createdAt": row["created_at"],
            "dimension": row["dimension"],
            "evidence": [
                {
                    "capturedAt": row["created_at"],
                    "id": evidence_id,
                    "label": "诊断证据",
                    "source": "douyin_life",
                }
                for evidence_id in json.loads(row["evidence_ids_json"])
            ],
            "id": row["id"],
            "opportunityScore": row["opportunity_score"],
            "productId": row["product_id"],
            "rationale": row["rationale"],
            "recommendation": row["recommendation"],
            "severity": row["severity"],
        }

    @staticmethod
    def _peer_sample_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "capturedAt": row["captured_at"],
            "city": row["city"],
            "distanceMeters": row["distance_meters"],
            "id": row["id"],
            "priceKind": row["price_kind"],
            "priceFen": row["price_fen"],
            "priceMaxFen": row["price_max_fen"],
            "priceMinFen": row["price_min_fen"],
            "priceUnit": row["price_unit"],
            "qualityScore": row["quality_score"],
            "sourceLabel": row["source_label"],
            "sourcePublishedAt": row["source_published_at"],
            "sourceUrl": row["source_url"],
            "storeName": row["store_name"],
            "summary": row["summary"],
            "tags": json.loads(row["tags_json"]),
            "title": row["title"],
        }

    @staticmethod
    def _plan_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        changes = [
            {
                "field": item["field"],
                "proposedValue": item.get("proposed_value"),
                "rationale": item.get("rationale", ""),
                "sourceEvidenceIds": item.get("source_evidence_ids", []),
            }
            for item in json.loads(row["changes_json"])
        ]
        validation = [
            {
                "code": item["code"],
                "field": item.get("field"),
                "message": item["message"],
                "severity": item["severity"],
            }
            for item in json.loads(row["validation_json"])
        ]
        return {
            "baseline": {
                "capturedAt": row["baseline_captured_at"],
                "content": json.loads(row["baseline_content_json"]),
                "fingerprint": row["baseline_fingerprint"],
                "productId": row["product_id"],
            },
            "changes": changes,
            "createdAt": row["created_at"],
            "economics": {
                "costFen": row["cost_fen"],
                "minMarginRate": row["min_margin_rate"],
            },
            "id": row["id"],
            "peerGroupId": row["peer_group_id"],
            "productId": row["product_id"],
            "strategy": {
                "expectedDirection": row["expected_direction"],
                "riskNote": row["risk_note"],
                "rollbackPoint": row["rollback_point"],
                "stopCondition": row["stop_condition"],
                "suggestedExperimentDays": row["suggested_experiment_days"],
                "targetMetric": row["target_metric"],
            },
            "status": row["status"],
            "updatedAt": row["updated_at"],
            "validation": validation,
        }

    @staticmethod
    def _asset_task_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        outputs = [
            {
                "byteSize": item["byte_size"],
                "height": item["height"],
                "id": item["id"],
                "mimeType": item["mime_type"],
                "width": item["width"],
            }
            for item in json.loads(row["output_assets_json"])
        ]
        return {
            "completedAt": row["completed_at"],
            "costFen": row["cost_fen"],
            "creditBalanceAfter": row["credit_balance_after"],
            "creditBalanceBefore": row["credit_balance_before"],
            "creditsConsumed": row["credits_consumed"],
            "createdAt": row["created_at"],
            "id": row["id"],
            "modelRef": row["model_ref"],
            "outputAssetIds": json.loads(row["output_asset_ids_json"]),
            "outputs": outputs,
            "planId": row["plan_id"],
            "provider": row["provider"],
            "referenceAssetIds": json.loads(row["reference_asset_ids_json"]),
            "status": row["status"],
            "submitId": row["submit_id"],
        }

    @staticmethod
    def _owned_asset_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "byteSize": row["byte_size"],
            "createdAt": row["created_at"],
            "id": row["id"],
            "mimeType": row["mime_type"],
            "originalName": row["original_name"],
            "reviewStatus": row["review_status"],
            "reviewedAt": row["reviewed_at"],
            "sha256": row["sha256"],
        }

    @staticmethod
    def _approval_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "approvedAt": row["approved_at"],
            "createdAt": row["created_at"],
            "expiresAt": row["expires_at"],
            "id": row["id"],
            "planId": row["plan_id"],
            "reviewerNote": row["reviewer_note"],
            "status": row["status"],
        }

    @staticmethod
    def _scheduled_execution_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "approvalId": row["approval_id"],
            "completedAt": row["completed_at"],
            "createdAt": row["created_at"],
            "errorCode": row["error_code"],
            "executeAt": row["execute_at"],
            "executionId": row["execution_id"],
            "id": row["id"],
            "planId": row["plan_id"],
            "status": row["status"],
        }

    @staticmethod
    def _execution_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        field_results = [
            {
                "errorCode": item.get("error_code"),
                "field": item["field"],
                "status": item["status"],
                "verifiedAt": item.get("verified_at"),
            }
            for item in json.loads(row["field_results_json"])
        ]
        return {
            "approvalId": row["approval_id"],
            "baselineFingerprint": row["baseline_fingerprint"],
            "completedAt": row["completed_at"],
            "createdAt": row["created_at"],
            "fieldResults": field_results,
            "id": row["id"],
            "planId": row["plan_id"],
            "rollbackOfExecutionId": row["rollback_of_execution_id"],
            "status": row["status"],
        }

    @staticmethod
    def _schedule_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "cronExpression": row["cron_expression"],
            "cronJobId": row["cron_job_id"],
            "enabled": bool(row["enabled"]),
            "id": row["id"],
            "lastRunAt": row["last_run_at"],
            "nextRunAt": row["next_run_at"],
            "storeId": row["store_id"],
            "timezone": row["timezone"],
        }

    @staticmethod
    def _patrol_run_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "completedAt": row["completed_at"],
            "costFen": row["cost_fen"],
            "createdAt": row["created_at"],
            "diagnosesCreated": row["diagnoses_created"],
            "durationMs": row["duration_ms"],
            "errorCode": row["error_code"],
            "errorMessage": row["error_message"],
            "id": row["id"],
            "modelRef": row["model_ref"],
            "scheduleId": row["schedule_id"],
            "steps": json.loads(row["steps_json"]),
            "status": row["status"],
            "traceId": row["trace_id"],
        }

    @staticmethod
    def _experiment_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "baseline": json.loads(row["baseline_json"]),
            "baselineRange": (
                json.loads(row["baseline_range_json"])
                if row["baseline_range_json"] != "{}"
                else None
            ),
            "createdAt": row["created_at"],
            "endsAt": row["ends_at"],
            "id": row["id"],
            "metric": row["metric"],
            "planId": row["plan_id"],
            "result": json.loads(row["result_json"]) if row["result_json"] else None,
            "startsAt": row["starts_at"],
            "status": row["status"],
            "strategy": {
                "durationDays": row["duration_days"],
                "profitGuardRate": row["profit_guard_rate"],
                "stopCondition": row["stop_condition"],
                "targetDirection": row["target_direction"],
                "variables": json.loads(row["variables_json"]),
            },
        }

    @staticmethod
    def _audit_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "action": row["action"],
            "actorLabel": "Hermes Desktop / AI 店脑",
            "correlationId": row["correlation_id"] or row["id"],
            "createdAt": row["created_at"],
            "entityId": row["entity_id"],
            "entityType": row["entity_type"],
            "id": row["id"],
            "outcome": row["outcome"],
            "summary": row["summary"],
        }
