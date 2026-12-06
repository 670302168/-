from __future__ import annotations

import json
import sqlite3
from statistics import median
from typing import Any


def install_store_ops(db: sqlite3.Connection) -> None:
    db.executescript("""
    CREATE TABLE IF NOT EXISTS stores (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        platform TEXT NOT NULL,
        store_name TEXT NOT NULL,
        external_store_id TEXT NOT NULL DEFAULT '',
        connection_status TEXT NOT NULL DEFAULT 'manual_import',
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS listings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        store_id INTEGER NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
        platform_product_id TEXT NOT NULL,
        title TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        category TEXT NOT NULL DEFAULT '',
        price REAL,
        stock INTEGER,
        product_url TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'active',
        updated_at TEXT NOT NULL,
        UNIQUE(store_id, platform_product_id)
    );
    CREATE TABLE IF NOT EXISTS competitor_listings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        listing_id INTEGER NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
        competitor_name TEXT NOT NULL,
        competitor_product_id TEXT NOT NULL DEFAULT '',
        title TEXT NOT NULL,
        price REAL,
        product_url TEXT NOT NULL DEFAULT '',
        observed_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS listing_recommendations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        listing_id INTEGER NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
        field TEXT NOT NULL,
        current_value TEXT NOT NULL DEFAULT '',
        suggested_value TEXT,
        rationale TEXT NOT NULL,
        evidence_json TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending',
        created_at TEXT NOT NULL,
        reviewed_at TEXT,
        applied_at TEXT
    );
    CREATE TABLE IF NOT EXISTS operation_audit (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        listing_id INTEGER,
        recommendation_id INTEGER,
        action TEXT NOT NULL,
        detail_json TEXT NOT NULL,
        created_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_listing_store ON listings(store_id);
    CREATE INDEX IF NOT EXISTS idx_competitor_listing ON competitor_listings(listing_id, observed_at);
    CREATE INDEX IF NOT EXISTS idx_recommendation_status ON listing_recommendations(status, created_at);
    """)


def json_row(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def generate_recommendations(db: sqlite3.Connection, listing_id: int, now: str) -> list[dict[str, Any]]:
    listing = db.execute("SELECT * FROM listings WHERE id=?", (listing_id,)).fetchone()
    if listing is None:
        raise LookupError("商品链接不存在")
    competitors = db.execute(
        "SELECT competitor_name, title, price, observed_at FROM competitor_listings WHERE listing_id=? ORDER BY observed_at DESC LIMIT 100",
        (listing_id,),
    ).fetchall()
    suggestions: list[dict[str, Any]] = []
    title = listing["title"]
    if len(title.strip()) < 12:
        suggestions.append({
            "field": "title", "currentValue": title, "suggestedValue": None,
            "rationale": "当前标题较短。建议结合真实商品属性、规格、材质、适用场景补全；不要添加未经证实的功效或品牌词。",
            "evidence": {"titleLength": len(title), "competitorSample": len(competitors)},
        })
    if not listing["description"].strip():
        suggestions.append({
            "field": "description", "currentValue": "", "suggestedValue": None,
            "rationale": "商品详情描述为空。建议补充真实规格、材质、尺寸、使用方式、包装清单、售后及发货信息。",
            "evidence": {"competitorSample": len(competitors)},
        })
    prices = [float(x["price"]) for x in competitors if x["price"] is not None and float(x["price"]) > 0]
    if listing["price"] is not None and prices:
        med = median(prices)
        ratio = float(listing["price"]) / med if med else None
        if ratio is not None and ratio > 1.15:
            rationale = "本店价格高于已录入竞品价格中位数 15% 以上。请先核对规格、运费、服务、利润和促销口径，再决定是否调整。"
            suggestions.append({
                "field": "price", "currentValue": str(listing["price"]), "suggestedValue": None,
                "rationale": rationale,
                "evidence": {"competitorPriceMedian": med, "competitorPriceMin": min(prices),
                             "competitorPriceMax": max(prices), "competitorPriceSamples": len(prices),
                             "priceRatioToMedian": round(ratio, 4)},
            })
        elif ratio is not None and ratio < 0.85:
            suggestions.append({
                "field": "price", "currentValue": str(listing["price"]), "suggestedValue": None,
                "rationale": "本店价格低于已录入竞品价格中位数 15% 以上。先检查是否存在利润空间、规格差异或低价引流策略，不建议直接涨价。",
                "evidence": {"competitorPriceMedian": med, "competitorPriceMin": min(prices),
                             "competitorPriceMax": max(prices), "competitorPriceSamples": len(prices),
                             "priceRatioToMedian": round(ratio, 4)},
            })
    for item in suggestions:
        cur = db.execute("""
            INSERT INTO listing_recommendations(
                listing_id, field, current_value, suggested_value, rationale, evidence_json, created_at
            ) VALUES(?,?,?,?,?,?,?)
        """, (listing_id, item["field"], item["currentValue"], item["suggestedValue"],
              item["rationale"], json.dumps(item["evidence"], ensure_ascii=False), now))
        item["id"] = cur.lastrowid
        item["status"] = "pending"
    return suggestions
