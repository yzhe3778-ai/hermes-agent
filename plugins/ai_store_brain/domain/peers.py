"""Public peer-sample validation and copyright-safe comparison synthesis."""

from __future__ import annotations

import ipaddress
import statistics
from collections import Counter
from typing import Any
from urllib.parse import urlparse


def is_public_https_url(value: str) -> bool:
    try:
        parsed = urlparse(value)
        if parsed.scheme != "https" or not parsed.hostname:
            return False
        try:
            return not ipaddress.ip_address(parsed.hostname).is_private
        except ValueError:
            return parsed.hostname not in {"localhost"} and "." in parsed.hostname
    except Exception:
        return False


def quality_score(sample: dict[str, Any]) -> int:
    score = 30
    if sample.get("price_fen") is not None:
        score += 15
    if sample.get("city"):
        score += 10
    if sample.get("distance_meters") is not None:
        score += 10
    if sample.get("tags"):
        score += 10
    if len(str(sample.get("summary") or "")) >= 20:
        score += 15
    if sample.get("captured_at"):
        score += 10
    return min(score, 100)


def synthesize_comparison(
    product: dict[str, Any], samples: list[dict[str, Any]]
) -> dict[str, Any]:
    prices = [sample["price_fen"] for sample in samples if sample["price_fen"] is not None]
    median_price = round(statistics.median(prices)) if prices else None
    tag_counts = Counter(
        tag.strip().lower()
        for sample in samples
        for tag in sample.get("tags", [])
        if tag.strip()
    )
    common_tags = [tag for tag, count in tag_counts.most_common(8) if count >= 2]
    gaps: list[str] = []
    product_price = int(product["price_fen"])
    if median_price is None:
        gaps.append("同行样本缺少可验证价格，暂不判断价格带差距。")
    elif product_price > median_price:
        percentage = round((product_price - median_price) / median_price * 100) if median_price else 0
        gaps.append(f"本商品价格高于同行样本中位数约 {percentage}%，需要用已确认权益解释溢价。")
    elif product_price < median_price:
        percentage = round((median_price - product_price) / median_price * 100) if median_price else 0
        gaps.append(f"本商品价格低于同行样本中位数约 {percentage}%，应核查利润保护线后再决定是否调整。")
    else:
        gaps.append("本商品价格与同行样本中位数接近，优先比较封面、标题和权益表达。")

    title_lengths = [len(str(sample["title"])) for sample in samples]
    median_title_length = round(statistics.median(title_lengths))
    current_title_length = len(str(product["title"]))
    gaps.append(
        f"当前标题长度为 {current_title_length}，同行样本标题长度中位数为 {median_title_length}；只比较结构，不复制同行文案。"
    )
    if common_tags:
        gaps.append(
            f"至少两个同行样本共同覆盖 {len(common_tags)} 个场景或品类标签，可作为本店事实核验清单。"
        )
    else:
        gaps.append("同行样本标签共识不足，暂不据此推荐标签。")
    return {
        "common_tags": common_tags,
        "gap_summary": gaps,
        "median_peer_price_fen": median_price,
    }
