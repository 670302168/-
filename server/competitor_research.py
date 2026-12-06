"""Manual/public-page competitor snapshots stored locally; no platform API required."""
from __future__ import annotations

import sqlite3
from collections import defaultdict
from statistics import median
from typing import Any


def install_competitor_research(db: sqlite3.Connection) -> None:
    db.executescript("""
    CREATE TABLE IF NOT EXISTS competitor_snapshots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        platform TEXT NOT NULL,
        keyword TEXT NOT NULL DEFAULT '',
        category TEXT NOT NULL DEFAULT '',
        product_id TEXT NOT NULL DEFAULT '',
        title TEXT NOT NULL,
        seller_name TEXT NOT NULL DEFAULT '',
        price REAL,
        displayed_sales TEXT NOT NULL DEFAULT '',
        review_count REAL,
        observed_at TEXT NOT NULL,
        product_url TEXT NOT NULL DEFAULT '',
        source TEXT NOT NULL DEFAULT '用户人工采集',
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(platform, product_id, observed_at, keyword)
    );
    CREATE INDEX IF NOT EXISTS idx_competitor_snapshots_group
      ON competitor_snapshots(platform, keyword, category, observed_at);
    """)


def summarize_competitors(rows: list[dict[str, Any]]) -> dict[str, Any]:
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[(row["platform"], row["keyword"] or "", row["category"] or "未分类")].append(row)
    summaries = []
    for (platform, keyword, category), items in groups.items():
        prices = [float(x["price"]) for x in items if x["price"] is not None and float(x["price"]) > 0]
        reviews = [float(x["review_count"]) for x in items if x["review_count"] is not None]
        sellers = {x["seller_name"].strip() for x in items if x["seller_name"].strip()}
        summaries.append({
            "platform": platform,
            "keyword": keyword,
            "category": category,
            "productCount": len({x["product_id"] or x["title"] for x in items}),
            "sellerCount": len(sellers),
            "priceMedian": median(prices) if prices else None,
            "priceMin": min(prices) if prices else None,
            "priceMax": max(prices) if prices else None,
            "reviewMedian": median(reviews) if reviews else None,
            "priceSamples": len(prices),
            "lastObservedAt": max(x["observed_at"] for x in items),
            "sources": sorted({x["source"] for x in items if x["source"]}),
        })
    summaries.sort(key=lambda x: (x["platform"], x["keyword"], x["category"]))
    return {
        "count": len(summaries),
        "groups": summaries,
        "note": "竞品数据来自用户导入或人工记录的公开页面快照；展示销量和评价数可能是平台口径、累计值或区间值，不等于本店真实订单。请按采集日期比较，勿把不同平台价格直接混排。",
    }
