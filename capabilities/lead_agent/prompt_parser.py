"""Deterministic parser for the Chinese one-sentence lead brief."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass


CITY_PATTERN = re.compile(r"(?:找|寻找|搜索)?\s*([一-鿿]{2,8}?)(?:市)?\s*(?:做|的|生产)")
INDUSTRY_PATTERN = re.compile(r"(?:做|生产)\s*([一-鿿A-Za-z0-9/+\-]{2,24}?)(?:、|,|，|有|已|且|中型|工厂)")
COUNT_PATTERN = re.compile(r"(?:筛|找|选|要)\s*(\d{1,3})\s*家")
SENDABLE_COUNT_PATTERNS = (
    re.compile(r"(?:保证|确保|至少|必须有|要有)?\s*(\d{1,3})\s*家(?:可以|可|能)?(?:发送邮件|发邮件|邮件联系|发送|可发送|可联系)"),
    re.compile(r"(?:可邮件联系|可发送|发送邮件|发邮件|联系)\s*(\d{1,3})\s*家"),
    re.compile(r"(?:保证|确保|至少|必须有|要有)\s*(\d{1,3})\s*家(?:公开|有效|可用)?(?:业务)?邮箱"),
)
PRICE_PATTERN = re.compile(r"(?:做|推广|售卖)?\s*(\d{3,6})\s*元?\s*(?:的)?\s*([一-鿿A-Za-z0-9]{2,20}?诊断)")


@dataclass(frozen=True)
class LeadBrief:
    city: str
    industry: str
    export_markets: list[str]
    company_size: str
    target_count: int
    sendable_target_count: int
    offer_name: str
    offer_price_cny: int
    needs_review: bool
    original_prompt: str

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _market_labels(prompt: str) -> list[str]:
    markets: list[str] = []
    mappings = [
        ("欧美", ["欧洲", "美国"]),
        ("欧洲", ["欧洲"]),
        ("美国", ["美国"]),
        ("北美", ["北美"]),
        ("东南亚", ["东南亚"]),
        ("中东", ["中东"]),
        ("全球", ["全球"]),
    ]
    for needle, labels in mappings:
        if needle in prompt:
            for label in labels:
                if label not in markets:
                    markets.append(label)
    return markets


def parse_lead_prompt(prompt: str) -> LeadBrief:
    text = re.sub(r"\s+", "", prompt.strip())
    city_match = CITY_PATTERN.search(text)
    industry_match = INDUSTRY_PATTERN.search(text)
    count_match = COUNT_PATTERN.search(text)
    price_match = PRICE_PATTERN.search(text)

    city = city_match.group(1) if city_match else ""
    industry = industry_match.group(1) if industry_match else ""
    target_count = int(count_match.group(1)) if count_match else 30
    sendable_match = next((pattern.search(text) for pattern in SENDABLE_COUNT_PATTERNS if pattern.search(text)), None)
    sendable_target_count = int(sendable_match.group(1)) if sendable_match else target_count
    offer_price = int(price_match.group(1)) if price_match else 2999
    offer_name = price_match.group(2) if price_match else "海外获客诊断"
    company_size = "中型工厂" if "中型" in text else "实体工厂"
    markets = _market_labels(text)
    needs_review = (
        not city
        or not industry
        or target_count < 1
        or target_count > 100
        or sendable_target_count < 1
        or sendable_target_count > target_count
    )

    return LeadBrief(
        city=city,
        industry=industry,
        export_markets=markets,
        company_size=company_size,
        target_count=max(1, min(target_count, 100)),
        sendable_target_count=max(1, min(sendable_target_count, 100)),
        offer_name=offer_name,
        offer_price_cny=offer_price,
        needs_review=needs_review,
        original_prompt=prompt.strip(),
    )
