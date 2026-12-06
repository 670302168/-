"""Conservative title-based matching between own products and public competitor snapshots."""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

_UNITS = re.compile(r"\d+(?:\.\d+)?\s*(?:个|只|件|片|套|组|ml|毫升|l|升|g|克|kg|千克|斤|cm|厘米|mm|毫米|m|米|寸|英寸|w|瓦|v|伏|色|支|包|箱|层|档|级|号)", re.I)
_WORDS = re.compile(r"[a-z]+|\d+(?:\.\d+)?", re.I)
_STOP_PHRASES = ("官方旗舰店", "新款", "正品", "包邮", "热卖", "推荐", "升级款", "现货")


def _features(title: str) -> tuple[set[str], set[str]]:
    compact = re.sub(r"\s+", "", str(title or "").lower())
    for phrase in _STOP_PHRASES:
        compact = compact.replace(phrase, "")
    text = re.sub(r"[^\w\u4e00-\u9fff]+", "", compact)
    words = {x for x in _WORDS.findall(text) if len(x) > 1}
    chars = [c for c in compact if "\u4e00" <= c <= "\u9fff"]
    bigrams = {chars[i] + chars[i + 1] for i in range(len(chars) - 1)}
    units = {re.sub(r"\s+", "", x.lower()) for x in _UNITS.findall(str(title or ""))}
    return (bigrams | words) - _STOP, units


def title_similarity(left: str, right: str) -> float:
    a, au = _features(left)
    b, bu = _features(right)
    if not a or not b:
        return 0.0
    dice = 2 * len(a & b) / (len(a) + len(b))
    if au and bu:
        unit_score = len(au & bu) / len(au | bu)
        if not (au & bu):
            dice *= 0.72
        else:
            dice = dice * 0.8 + unit_score * 0.2
    return round(max(0.0, min(1.0, dice)), 4)


def match_competitors(own_rows: list[dict[str, Any]],
                      competitor_rows: list[dict[str, Any]],
                      min_score: float = 0.30,
                      limit: int = 100) -> dict[str, Any]:
    by_platform: dict[str, list[dict[str, Any]]] = defaultdict(list)
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    for item in competitor_rows:
        identity = str(item.get("product_id") or item.get("title") or "").strip()
        key = (item["platform"], identity)
        current = latest.get(key)
        if current is None or str(item.get("observed_at", "")) > str(current.get("observed_at", "")):
            latest[key] = item
    for item in latest.values():
        by_platform[item["platform"]].append(item)

    matches = []
    for own in own_rows:
        candidates = []
        for rival in by_platform.get(own["platform"], []):
            own_category = (own.get("category") or "").strip()
            rival_category = (rival.get("category") or "").strip()
            category_match = bool(own_category and rival_category and own_category == rival_category)
            if own_category and rival_category and not category_match:
                continue
            score = title_similarity(own.get("title", ""), rival.get("title", ""))
            if category_match:
                score = min(1.0, score + 0.06)
            if score < min_score:
                continue
            own_price = own.get("price")
            rival_price = rival.get("price")
            price_gap = None
            if own_price is not None and rival_price not in (None, 0):
                price_gap = round((float(own_price) - float(rival_price)) / float(rival_price) * 100, 2)
            if score >= 0.78:
                status = "高相似·建议确认"
            elif score >= 0.52:
                status = "中相似·人工核对"
            else:
                status = "低相似·仅供参考"
            candidates.append({
                "competitorProductId": rival.get("product_id", ""),
                "competitorTitle": rival.get("title", ""),
                "sellerName": rival.get("seller_name", ""),
                "competitorPrice": rival.get("price"),
                "displayedSales": rival.get("displayed_sales", ""),
                "reviewCount": rival.get("review_count"),
                "observedAt": rival.get("observed_at", ""),
                "productUrl": rival.get("product_url", ""),
                "source": rival.get("source", ""),
                "similarity": round(score * 100, 1),
                "categoryMatch": category_match,
                "priceGapPercent": price_gap,
                "status": status,
            })
        candidates.sort(key=lambda x: (x["similarity"], x["observedAt"]), reverse=True)
        matches.append({
            "platform": own["platform"],
            "productId": own["product_id"],
            "title": own["title"],
            "category": own.get("category") or "",
            "ownPrice": own.get("price"),
            "ownCost": own.get("cost"),
            "competitorMatches": candidates[:5],
            "matchCount": len(candidates),
        })

    matches.sort(key=lambda x: (bool(x["competitorMatches"]), x["matchCount"]), reverse=True)
    return {
        "count": len(matches),
        "matchedProducts": sum(1 for x in matches if x["competitorMatches"]),
        "results": matches[:max(1, min(limit, 500))],
        "note": "匹配只使用同平台的标题词组、规格数字和类目；相似度不是官方同款证明。高相似也必须人工确认规格、材质、品牌、套装数量与运费。公开销量展示不等于真实订单。",
    }
