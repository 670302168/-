"""Local-first product opportunity scoring from imported observations.

No external API is required. Scores are cohort-relative and disclose missing
signals; a candidate is not called a blue-ocean opportunity unless competition
data is available.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from math import isfinite
from statistics import median
from typing import Any


def _number(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        result = float(value)
        return result if isfinite(result) else None
    except (TypeError, ValueError):
        return None


def _percentile(values: list[float], value: float) -> float:
    if len(values) < 2:
        return 0.5
    below = sum(1 for x in values if x < value)
    equal = sum(1 for x in values if x == value)
    return (below + equal * 0.5) / len(values)


def _date(value: str) -> str | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date().isoformat()
    except (TypeError, ValueError):
        return None


def _aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    rows = sorted(rows, key=lambda x: str(x["observed_at"]))
    first = rows[0]
    by_day: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        day = _date(row["observed_at"])
        if day:
            by_day[day].append(row)
    days = sorted(by_day)

    def daily_total(day: str, field: str) -> float | None:
        vals = [_number(r.get(field)) for r in by_day[day]]
        vals = [x for x in vals if x is not None]
        return sum(vals) if vals else None

    daily_units = [(day, daily_total(day, "units")) for day in days]
    daily_units = [(day, value) for day, value in daily_units if value is not None]
    growth = None
    if len(daily_units) >= 6:
        split = len(daily_units) // 2
        previous = [x[1] for x in daily_units[:split]]
        recent = [x[1] for x in daily_units[split:]]
        prev_avg = sum(previous) / len(previous)
        recent_avg = sum(recent) / len(recent)
        if prev_avg > 0:
            growth = recent_avg / prev_avg - 1

    def mean(field: str) -> float | None:
        values = [_number(r.get(field)) for r in rows]
        values = [x for x in values if x is not None]
        return sum(values) / len(values) if values else None

    price, cost, shipping, fees, refund = (
        mean("price"), mean("cost"), mean("shipping"), mean("fees"), mean("refund_rate")
    )
    if refund is not None and refund > 1:
        refund /= 100
    margin = None
    if price is not None and price > 0 and cost is not None:
        profit = price - cost - (shipping or 0) - (fees or 0) - price * (refund or 0)
        margin = profit / price

    units_values = [x[1] for x in daily_units]
    sales_per_day = sum(units_values) / len(units_values) if units_values else None
    return {
        "platform": first["platform"],
        "productId": first["product_id"],
        "title": first["title"],
        "category": first["category"] or "未分类",
        "observations": len(rows),
        "observedDays": len(daily_units),
        "salesPerObservedDay": sales_per_day,
        "growth": growth,
        "margin": margin,
        "competitors": mean("competitor_count"),
        "price": price,
        "lastSeen": max(str(r["observed_at"]) for r in rows),
    }


def build_opportunities(rows: list[dict[str, Any]], platform: str = "all",
                        category: str = "all", limit: int = 50) -> dict[str, Any]:
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if platform != "all" and row["platform"] != platform:
            continue
        cat = row["category"] or "未分类"
        if category != "all" and cat != category:
            continue
        grouped[(row["platform"], cat, row["product_id"])].append(dict(row))

    products = [_aggregate(items) for items in grouped.values()]
    cohorts: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for product in products:
        cohorts[(product["platform"], product["category"])].append(product)

    ranked: list[dict[str, Any]] = []
    for cohort in cohorts.values():
        metric_values = {
            key: [p[key] for p in cohort if p[key] is not None]
            for key in ("salesPerObservedDay", "growth", "margin", "competitors")
        }
        for product in cohort:
            signals: list[tuple[str, float, float]] = []
            if product["salesPerObservedDay"] is not None:
                signals.append(("需求", _percentile(metric_values["salesPerObservedDay"], product["salesPerObservedDay"]), 0.30))
            if product["growth"] is not None:
                signals.append(("增长", _percentile(metric_values["growth"], product["growth"]), 0.25))
            if product["margin"] is not None:
                signals.append(("利润", _percentile(metric_values["margin"], product["margin"]), 0.25))
            if product["competitors"] is not None:
                competition = 1 - _percentile(metric_values["competitors"], product["competitors"])
                signals.append(("竞争", competition, 0.20))
            weight = sum(x[2] for x in signals)
            score = round(100 * sum(x[1] * x[2] for x in signals) / weight) if weight else None
            completeness = len(signals) / 4
            history = min(1, product["observedDays"] / 7)
            confidence = round(100 * completeness * history)
            reasons = []
            for label, value, _ in signals:
                if value >= 0.75:
                    reasons.append(label + "表现处于同平台同类目较高水平")
            if product["growth"] is None:
                reasons.append("历史日期不足，暂不能判断持续增长")
            if product["margin"] is None:
                reasons.append("缺少采购/物流/费用数据，暂不能确认利润空间")
            if product["competitors"] is None:
                reasons.append("缺少竞品数量数据，暂不能确认蓝海程度")
            if product["observedDays"] < 3:
                status = "样本不足"
            elif product["competitors"] is None:
                status = "潜力候选·竞争待核实"
            elif confidence < 60:
                status = "观察候选"
            elif score is not None and score >= 70 and product["growth"] is not None and product["growth"] > 0:
                status = "蓝海候选·需人工复核"
            else:
                status = "普通候选"
            ranked.append({
                **product, "score": score, "confidence": confidence,
                "status": status, "signals": [x[0] for x in signals],
                "reasons": reasons or ["暂未发现明显优势，建议补充样本"],
            })

    ranked.sort(key=lambda x: (x["score"] if x["score"] is not None else -1,
                               x["confidence"]), reverse=True)
    return {
        "count": len(ranked),
        "candidates": ranked[:max(1, min(limit, 200))],
        "note": "评分仅在相同平台、相同类目内相对比较。竞争数据缺失时不会认定为蓝海；趋势至少需要 6 个不同观测日；分数不是销量预测或收益保证。",
    }
