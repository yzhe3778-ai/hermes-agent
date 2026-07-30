"""Map location scan orchestration."""

from __future__ import annotations

from datetime import UTC, datetime
from threading import Lock
from typing import Any
from uuid import uuid4

from hermes_cli.config import get_env_value_prefer_dotenv

from plugins.map_location.adapters.baidu import BaiduMapsClient, BaiduMapsError
from plugins.map_location.domain.scoring import score_scan


CATEGORY_QUERIES = {
    "tea_drink": {
        "direct_competitor": ("奶茶店", "同类茶饮"),
        "substitute": ("咖啡店", "替代消费"),
        "residential": ("小区", "居民区"),
        "office": ("写字楼", "写字楼"),
        "school": ("学校", "学校"),
        "commercial": ("商场$商业街", "商业设施"),
        "transit": ("地铁站$公交站", "公共交通"),
    },
    "light_meal": {
        "direct_competitor": ("快餐店$简餐店", "同类轻餐"),
        "substitute": ("便利店$面包店", "替代消费"),
        "residential": ("小区", "居民区"),
        "office": ("写字楼", "写字楼"),
        "school": ("学校", "学校"),
        "commercial": ("商场$商业街", "商业设施"),
        "transit": ("地铁站$公交站", "公共交通"),
    },
}


def _location_profile(category_counts: dict[str, int]) -> dict[str, str]:
    primary = {
        "residential": category_counts.get("residential", 0),
        "office": category_counts.get("office", 0),
        "commercial": category_counts.get("commercial", 0),
        "school": category_counts.get("school", 0),
    }
    labels = {
        "residential": "居民生活型",
        "office": "办公商务型",
        "commercial": "商业消费型",
        "school": "校园教育型",
    }
    ranked = sorted(primary.items(), key=lambda item: item[1], reverse=True)
    top_id, top_count = ranked[0]
    second_id, second_count = ranked[1]
    transit_count = category_counts.get("transit", 0)

    if top_count == 0:
        return {
            "id": "unknown",
            "label": "业态暂不明确",
            "basis": "周边分类数据不足，需现场补证。",
        }
    if second_count >= top_count * 0.7:
        return {
            "id": "mixed",
            "label": "复合混合型",
            "basis": (
                f"{labels[top_id]}与{labels[second_id]}信号接近，客群可能跨越多个时段。"
            ),
        }

    transit_note = (
        "，且公共交通节点较密集"
        if transit_count >= max(10, round(top_count * 0.5))
        else ""
    )
    return {
        "id": top_id,
        "label": labels[top_id],
        "basis": f"{labels[top_id]}相关 POI 在本次分类中最突出{transit_note}。",
    }


class MapLocationServiceError(Exception):
    def __init__(
        self, code: str, message: str, *, retryable: bool = False, status: int = 400
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.status = status


class MapLocationService:
    def __init__(self) -> None:
        self._scans: dict[str, dict[str, Any]] = {}
        self._lock = Lock()

    def health(self) -> dict[str, Any]:
        configured = bool(get_env_value_prefer_dotenv("BAIDU_MAP_API_KEY"))
        return {
            "configured": configured,
            "provider": "baidu-web-api",
            "capabilities": {
                "geocoding": configured,
                "nearbyPlaces": configured,
                "traffic": False,
                "weather": False,
                "actualFootfall": False,
            },
            "message": (
                "百度地图数据源已配置。"
                if configured
                else "请先配置 BAIDU_MAP_API_KEY。"
            ),
        }

    def _client(self) -> BaiduMapsClient:
        api_key = get_env_value_prefer_dotenv("BAIDU_MAP_API_KEY")
        if not api_key:
            raise MapLocationServiceError(
                "MAP_PROVIDER_NOT_CONFIGURED",
                "尚未配置百度地图服务端 AK。",
                status=409,
            )
        return BaiduMapsClient(api_key)

    def create_scan(
        self,
        *,
        address: str,
        city: str | None,
        business_type: str,
        budget: dict[str, Any] | None,
    ) -> dict[str, Any]:
        client = self._client()
        captured_at = datetime.now(UTC).isoformat()
        try:
            geocoded = client.geocode(address, city)
        except BaiduMapsError as exc:
            raise MapLocationServiceError(
                exc.code,
                exc.message,
                retryable=exc.retryable,
                status=exc.status,
            ) from exc

        result = geocoded.get("result") or {}
        location = result.get("location") or {}
        if not isinstance(location.get("lat"), (int, float)) or not isinstance(
            location.get("lng"), (int, float)
        ):
            raise MapLocationServiceError(
                "LOCATION_NOT_FOUND",
                "没有找到可用于分析的候选地址，请补充省、市、区和门牌号。",
                status=422,
            )

        evidence: list[dict[str, Any]] = [
            {
                "id": f"ev-{uuid4().hex[:12]}",
                "kind": "observed",
                "label": "候选地址定位",
                "source": "baidu-geocoding-v3",
                "capturedAt": captured_at,
                "scope": address,
                "status": "available",
                "summary": (
                    f"定位置信度 {int(result.get('confidence') or 0)}，"
                    f"地址理解度 {int(result.get('comprehension') or 0)}。"
                ),
            }
        ]
        categories: list[dict[str, Any]] = []
        category_counts: dict[str, int] = {}
        successful = 0
        queries = CATEGORY_QUERIES[business_type]
        for category_id, (query, label) in queries.items():
            evidence_id = f"ev-{uuid4().hex[:12]}"
            try:
                payload = client.search_nearby(
                    latitude=float(location["lat"]),
                    longitude=float(location["lng"]),
                    query=query,
                    radius=1000,
                )
                results = payload.get("results") or []
                if not isinstance(results, list):
                    results = []
                total = int(payload.get("total") or len(results))
                pois = [
                    {
                        "uid": str(item.get("uid") or ""),
                        "name": str(item.get("name") or "未命名地点")[:120],
                        "address": str(item.get("address") or "")[:240],
                        "distanceMeters": item.get("detail_info", {}).get("distance")
                        if isinstance(item.get("detail_info"), dict)
                        else None,
                    }
                    for item in results[:8]
                    if isinstance(item, dict)
                ]
                status = "available" if results else "incomplete"
                successful += 1
                category_counts[category_id] = total
                categories.append({
                    "id": category_id,
                    "label": label,
                    "count": total,
                    "pois": pois,
                    "evidenceId": evidence_id,
                    "status": status,
                })
                evidence.append({
                    "id": evidence_id,
                    "kind": "observed",
                    "label": f"1 公里内{label}",
                    "source": "baidu-place-search",
                    "capturedAt": captured_at,
                    "scope": "圆形半径 1000 米，首批结果最多展示 8 条",
                    "status": status,
                    "summary": (
                        f"地图服务返回约 {total} 个相关地点。"
                        if results
                        else "本次未返回地点；这不等于周边不存在相关业态。"
                    ),
                })
            except BaiduMapsError as exc:
                category_counts[category_id] = 0
                categories.append({
                    "id": category_id,
                    "label": label,
                    "count": None,
                    "pois": [],
                    "evidenceId": evidence_id,
                    "status": "unavailable",
                })
                evidence.append({
                    "id": evidence_id,
                    "kind": "missing",
                    "label": f"1 公里内{label}",
                    "source": "baidu-place-search",
                    "capturedAt": captured_at,
                    "scope": "圆形半径 1000 米",
                    "status": "unavailable",
                    "summary": exc.message,
                })

        scorecard = score_scan(
            category_counts=category_counts,
            geocode_confidence=int(result.get("confidence") or 0),
            geocode_comprehension=int(result.get("comprehension") or 0),
            precise=bool(result.get("precise")),
            successful_categories=successful,
            total_categories=len(queries),
            budget=budget,
        )
        location_profile = _location_profile(category_counts)
        scan_id = f"scan-{uuid4().hex}"
        scan = {
            "id": scan_id,
            "status": (
                "ready"
                if successful == len(queries)
                else "partial"
                if successful
                else "failed"
            ),
            "businessType": business_type,
            "generatedAt": captured_at,
            "location": {
                "address": address,
                "city": city,
                "latitude": float(location["lat"]),
                "longitude": float(location["lng"]),
                "precise": bool(result.get("precise")),
                "confidence": int(result.get("confidence") or 0),
                "comprehension": int(result.get("comprehension") or 0),
                "level": str(result.get("level") or ""),
            },
            "categories": categories,
            "evidence": evidence,
            "locationProfile": location_profile,
            "scorecard": scorecard,
            "onsiteChecklist": [
                "工作日午间、晚间和周末各进行至少一次定点客流计数。",
                "确认店招从主要来向是否可见，是否需要过街或绕行。",
                "核验停车、临停、外卖骑手取餐及卸货动线。",
                "向物业确认餐饮业态、排烟、消防、用电和营业时间限制。",
                "核对租约递增、物业费、转让费、免租期和退租责任。",
            ],
        }
        scan["aiPrompt"] = self._ai_prompt(scan)
        with self._lock:
            self._scans[scan_id] = scan
        return scan

    def get_scan(self, scan_id: str) -> dict[str, Any]:
        with self._lock:
            scan = self._scans.get(scan_id)
        if scan is None:
            raise MapLocationServiceError(
                "SCAN_NOT_FOUND", "没有找到该选址分析。", status=404
            )
        return scan

    @staticmethod
    def _ai_prompt(scan: dict[str, Any]) -> str:
        category_summary = "；".join(
            f"{item['label']}={item['count'] if item['count'] is not None else '不可用'}"
            for item in scan["categories"]
        )
        score = scan["scorecard"]
        dimensions = "；".join(
            f"{item['label']}={item['score'] if item['score'] is not None else '待补证'}"
            for item in score["dimensions"]
        )
        hard_gates = "；".join(
            f"{item['label']}={'通过' if item['passed'] else '未通过'}（{item['detail']}）"
            for item in score["hardGates"]
        )
        capital = score["capital"]
        if capital is None:
            capital_summary = "资金输入不完整，无法计算。"
        else:
            allocation = "、".join(
                f"{item['label']} {item['percentage']}%"
                for item in capital["allocation"]
            )
            capital_summary = (
                f"开店资金估算 {capital['openingCapital']} 元；"
                f"月保本营收 {capital['monthlyBreakEvenRevenue']} 元；"
                f"日保本营收 {capital['dailyBreakEvenRevenue']} 元；"
                f"日保本订单 {capital['dailyBreakEvenOrders'] or '待补客单价'}；"
                f"现金缓冲 {capital['cashBufferMonths']} 个月；"
                f"资金结构：{allocation or '无可用分项'}。"
            )
        return f"""请作为 Hermes 选址分析师，基于以下结构化证据分析一个{scan["businessType"]}候选点。

候选地址：{scan["location"]["city"] or ""}{scan["location"]["address"]}
地址置信度：{scan["location"]["confidence"]}，理解度：{scan["location"]["comprehension"]}
地段画像：{scan["locationProfile"]["label"]}（{scan["locationProfile"]["basis"]}）
1 公里地图代理信号：{category_summary}
暂定综合分：{score["overallScore"]}，证据置信度：{score["confidence"]}
分项评分：{dimensions}
硬闸门：{hard_gates}
资金模型：{capital_summary}
缺失资金输入：{", ".join(score["missingInputs"]) or "无"}

请严格输出：1. 结论；2. 目标客群与主要消费时段；3. 优势；4. 劣势、反证和异常场景；
5. 资金压力与资金结构；6. 交通、竞品和地段判断；7. 按优先级排序的现场核验清单。
地图 POI 只能作为客流潜力代理，禁止编造真实人流人数、营收、租金行情或投资回报率。每项结论引用上面的具体字段；信息不足时明确写“需补证”。"""
