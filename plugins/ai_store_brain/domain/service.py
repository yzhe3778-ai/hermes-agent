"""M0 connection, sync, product and overview service."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from hermes_constants import get_hermes_home

from plugins.ai_store_brain.storage.database import StoreBrainDatabase


SYNC_RESOURCES = ("account", "stores", "products", "business_metrics")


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


def _camel(value: str) -> str:
    parts = value.split("_")
    return parts[0] + "".join(part[:1].upper() + part[1:] for part in parts[1:])


def _camelize(value: Any) -> Any:
    if isinstance(value, dict):
        return {_camel(str(key)): _camelize(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_camelize(item) for item in value]
    return value


def _product_id(store_id: str, platform_product_id: str) -> str:
    digest = hashlib.sha256(f"{store_id}:{platform_product_id}".encode()).hexdigest()
    return f"product_{digest[:24]}"


def _content_fingerprint(content: dict[str, Any]) -> str:
    canonical = json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def default_database() -> StoreBrainDatabase:
    return StoreBrainDatabase(get_hermes_home() / "ai-store-brain" / "ai_store_brain.db")


class StoreBrainService:
    def __init__(self, database: StoreBrainDatabase | None = None) -> None:
        self.database = database or default_database()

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
            "dreamina": "degraded",
            "overall": overall,
            "version": "0.1.0",
        }

    def connection(self, workspace_id: str) -> dict[str, Any]:
        self.initialize()
        with self.database.connection() as conn:
            row = conn.execute(
                """
                SELECT a.id account_id, a.display_name, a.masked_identity,
                       s.id store_id, s.name store_name, s.city, s.status, s.freshness_at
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
            "capabilities": self._capabilities(True),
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
        if not resources or any(resource not in SYNC_RESOURCES for resource in resources):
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
                products_written += 1

            resources = json.loads(run["resources_json"])
            counts = {
                "account": (1, 1),
                "stores": (len(snapshot["stores"]), len(snapshot["stores"])),
                "products": (len(snapshot["products"]), products_written),
                "business_metrics": (len(snapshot["metrics"]), len(snapshot["metrics"])),
            }
            partial = False
            for resource in resources:
                read_count, write_count = counts[resource]
                resource_status = "succeeded"
                error_code = None
                error_message = None
                if resource == "business_metrics" and read_count == 0:
                    partial = True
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
                    f"只读同步 {products_written} 个商品。",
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
        has_more = len(rows) > limit
        items = [self._product_to_dict(row) for row in rows[:limit]]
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
        if row is None:
            raise StoreBrainServiceError("NOT_FOUND", "商品不存在。", status=404)
        return self._product_to_dict(row)

    def overview(
        self, workspace_id: str, *, store_id: str, range_value: dict[str, str]
    ) -> dict[str, Any]:
        self.initialize()
        with self.database.connection() as conn:
            freshness = conn.execute(
                "SELECT MAX(freshness_at) value FROM products WHERE workspace_id = ? AND store_id = ?",
                (workspace_id, store_id),
            ).fetchone()["value"]
        empty_kpi = {
            "changeRate": None,
            "completeness": "unavailable",
            "evidenceIds": [],
            "value": None,
        }
        return {
            "freshnessAt": freshness or _iso_now(),
            "grossMerchandiseValueFen": dict(empty_kpi),
            "orders": dict(empty_kpi),
            "range": range_value,
            "storeId": store_id,
            "unitPriceFen": dict(empty_kpi),
            "visitors": dict(empty_kpi),
        }

    @staticmethod
    def _capabilities(read: bool) -> dict[str, bool]:
        return {
            "canReadBusinessMetrics": False,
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
    def _product_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        range_value = {
            "from": row["freshness_at"],
            "to": row["freshness_at"],
            "timezone": "Asia/Shanghai",
        }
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
                "conversionRate": None,
                "grossMerchandiseValueFen": None,
                "impressions": None,
                "orders": None,
                "range": range_value,
                "refunds": None,
                "unitPriceFen": None,
                "visitors": None,
            },
            "platformDisplayedSales": row["platform_displayed_sales"],
            "platformProductId": row["platform_product_id"],
            "status": row["status"],
            "storeId": row["store_id"],
            "updatedAt": row["updated_at"],
        }
