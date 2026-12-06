from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import datetime
from statistics import median

from flask import Blueprint, current_app, jsonify, request

store_api = Blueprint("store_api", __name__)


def db_connect():
    conn = sqlite3.connect(current_app.config["DATABASE"])
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def now_text():
    return datetime.now().astimezone().isoformat(timespec="seconds")


@store_api.get("/api/stores")
def get_stores():
    with closing(db_connect()) as db, db:
        rows = db.execute("SELECT * FROM stores ORDER BY id DESC").fetchall()
    return jsonify(stores=[dict(x) for x in rows])


@store_api.post("/api/stores")
def add_store():
    data = request.get_json(silent=True) or {}
    platform = str(data.get("platform", "")).strip()
    name = str(data.get("storeName", "")).strip()
    if not platform or not name:
        return jsonify(error="平台和店铺名称为必填项"), 400
    with closing(db_connect()) as db, db:
        cur = db.execute(
            "INSERT INTO stores(platform,store_name,external_store_id,connection_status,created_at) VALUES(?,?,?,'manual_import',?)",
            (platform, name[:120], str(data.get("externalStoreId", ""))[:160], now_text()))
        store_id = cur.lastrowid
    return jsonify(ok=True, storeId=store_id, connectionStatus="manual_import"), 201


@store_api.post("/api/stores/<int:store_id>/listings")
def add_listing(store_id):
    data = request.get_json(silent=True) or {}
    product_id = str(data.get("productId", "")).strip()
    title = str(data.get("title", "")).strip()
    if not product_id or not title:
        return jsonify(error="商品 ID 和商品标题为必填项"), 400
    price, stock = data.get("price"), data.get("stock")
    if price is not None and (isinstance(price, bool) or not isinstance(price, (int, float)) or price < 0):
        return jsonify(error="价格必须为非负数字"), 400
    if stock is not None and (isinstance(stock, bool) or not isinstance(stock, int) or stock < 0):
        return jsonify(error="库存必须为非负整数"), 400
    try:
        with closing(db_connect()) as db, db:
            if not db.execute("SELECT id FROM stores WHERE id=?", (store_id,)).fetchone():
                return jsonify(error="店铺不存在"), 404
            cur = db.execute("""
                INSERT INTO listings(store_id,platform_product_id,title,description,category,price,stock,product_url,status,updated_at)
                VALUES(?,?,?,?,?,?,?,?,?,?)
            """, (store_id, product_id[:160], title[:300], str(data.get("description", ""))[:20000],
                  str(data.get("category", ""))[:120], price, stock,
                  str(data.get("productUrl", ""))[:2000], str(data.get("status", "active"))[:40], now_text()))
            listing_id = cur.lastrowid
    except sqlite3.IntegrityError:
        return jsonify(error="该店铺已存在相同商品 ID"), 409
    return jsonify(ok=True, listingId=listing_id), 201


@store_api.get("/api/listings")
def get_listings():
    store_id = request.args.get("storeId", type=int)
    sql = """SELECT l.*,s.platform,s.store_name FROM listings l
             JOIN stores s ON s.id=l.store_id"""
    params = ()
    if store_id:
        sql += " WHERE l.store_id=?"
        params = (store_id,)
    sql += " ORDER BY l.id DESC LIMIT 1000"
    with closing(db_connect()) as db, db:
        rows = db.execute(sql, params).fetchall()
    return jsonify(listings=[dict(x) for x in rows])


@store_api.post("/api/listings/<int:listing_id>/competitors")
def add_competitor(listing_id):
    data = request.get_json(silent=True) or {}
    name, title = str(data.get("competitorName", "")).strip(), str(data.get("title", "")).strip()
    price = data.get("price")
    if not name or not title:
        return jsonify(error="竞品店铺名称和商品标题为必填项"), 400
    if price is not None and (isinstance(price, bool) or not isinstance(price, (int, float)) or price < 0):
        return jsonify(error="竞品价格必须为非负数字"), 400
    with closing(db_connect()) as db, db:
        if not db.execute("SELECT id FROM listings WHERE id=?", (listing_id,)).fetchone():
            return jsonify(error="本店商品不存在"), 404
        cur = db.execute("""
            INSERT INTO competitor_listings(listing_id,competitor_name,competitor_product_id,title,price,product_url,observed_at)
            VALUES(?,?,?,?,?,?,?)
        """, (listing_id, name[:160], str(data.get("competitorProductId", ""))[:160],
              title[:300], price, str(data.get("productUrl", ""))[:2000], now_text()))
        competitor_id = cur.lastrowid
    return jsonify(ok=True, competitorId=competitor_id), 201


@store_api.get("/api/listings/<int:listing_id>/competitors")
def get_competitors(listing_id):
    with closing(db_connect()) as db, db:
        rows = db.execute("SELECT * FROM competitor_listings WHERE listing_id=? ORDER BY observed_at DESC",
                          (listing_id,)).fetchall()
    return jsonify(competitors=[dict(x) for x in rows])


@store_api.post("/api/listings/<int:listing_id>/recommendations/generate")
def generate_for_listing(listing_id):
    with closing(db_connect()) as db, db:
        listing = db.execute("SELECT * FROM listings WHERE id=?", (listing_id,)).fetchone()
        if listing is None:
            return jsonify(error="商品链接不存在"), 404
        competitors = db.execute(
            "SELECT * FROM competitor_listings WHERE listing_id=? ORDER BY observed_at DESC LIMIT 100",
            (listing_id,)).fetchall()
        suggestions = []
        title = listing["title"]
        if len(title.strip()) < 12:
            suggestions.append(("title", title, None,
                "标题较短。请结合真实商品属性、规格、材质和适用场景补全，不要添加未经证实的功效或品牌词。",
                {"titleLength": len(title), "competitorSamples": len(competitors)}))
        if not listing["description"].strip():
            suggestions.append(("description", "", None,
                "商品详情描述为空。建议补充真实规格、材质、尺寸、使用方式、包装清单、售后及发货信息。",
                {"competitorSamples": len(competitors)}))
        prices = [float(x["price"]) for x in competitors if x["price"] is not None and float(x["price"]) > 0]
        if listing["price"] is not None and prices:
            med = median(prices)
            ratio = float(listing["price"]) / med if med else None
            if ratio is not None and ratio > 1.15:
                suggestions.append(("price", str(listing["price"]), None,
                    "本店价格高于已录入竞品价格中位数 15% 以上。请核对规格、运费、服务、成本和利润后再决定。",
                    {"competitorPriceMedian": med, "min": min(prices), "max": max(prices),
                     "samples": len(prices), "ratioToMedian": round(ratio, 4)}))
            elif ratio is not None and ratio < 0.85:
                suggestions.append(("price", str(listing["price"]), None,
                    "本店价格低于竞品价格中位数 15% 以上。请先检查利润、规格差异及低价引流策略，不建议直接涨价。",
                    {"competitorPriceMedian": med, "min": min(prices), "max": max(prices),
                     "samples": len(prices), "ratioToMedian": round(ratio, 4)}))
        created = []
        now = now_text()
        for field, current, suggested, rationale, evidence in suggestions:
            cur = db.execute("""
                INSERT INTO listing_recommendations(listing_id,field,current_value,suggested_value,rationale,evidence_json,status,created_at)
                VALUES(?,?,?,?,?,?,'pending',?)
            """, (listing_id, field, current or "", suggested, rationale,
                  json.dumps(evidence, ensure_ascii=False), now))
            created.append({"id": cur.lastrowid, "field": field, "currentValue": current,
                            "suggestedValue": suggested, "rationale": rationale, "evidence": evidence,
                            "status": "pending"})
        db.execute("INSERT INTO operation_audit(listing_id,action,detail_json,created_at) VALUES(?,?,?,?)",
                   (listing_id, "recommendations_generated",
                    json.dumps({"count": len(created)}, ensure_ascii=False), now))
    return jsonify(recommendations=created), 201


@store_api.get("/api/recommendations")
def get_recommendations():
    status = request.args.get("status", "")
    sql = """SELECT r.*,l.title AS listing_title,l.platform_product_id,s.platform,s.store_name
             FROM listing_recommendations r JOIN listings l ON l.id=r.listing_id
             JOIN stores s ON s.id=l.store_id"""
    params = ()
    if status:
        sql += " WHERE r.status=?"
        params = (status,)
    sql += " ORDER BY r.id DESC LIMIT 1000"
    with closing(db_connect()) as db, db:
        rows = db.execute(sql, params).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["evidence"] = json.loads(item.pop("evidence_json"))
        result.append(item)
    return jsonify(recommendations=result)


@store_api.post("/api/recommendations/<int:recommendation_id>/approve")
def approve_recommendation(recommendation_id):
    data = request.get_json(silent=True) or {}
    approved_value = str(data.get("approvedValue", "")).strip()
    now = now_text()
    with closing(db_connect()) as db, db:
        row = db.execute("SELECT * FROM listing_recommendations WHERE id=?",
                         (recommendation_id,)).fetchone()
        if row is None:
            return jsonify(error="建议不存在"), 404
        if row["status"] != "pending":
            return jsonify(error="只有待确认建议可以审批"), 409
        if row["field"] in ("title", "description") and not approved_value:
            return jsonify(error="请填写确认后的标题或详情内容"), 400
        if row["field"] == "price":
            return jsonify(error="价格仅提供竞品参考；本版本不提供自动改价"), 400
        if row["field"] not in ("title", "description"):
            return jsonify(error="该字段暂不支持自动调整"), 400
        db.execute("UPDATE listing_recommendations SET suggested_value=?,status='approved',reviewed_at=? WHERE id=?",
                   (approved_value[:20000], now, recommendation_id))
        db.execute("INSERT INTO operation_audit(listing_id,recommendation_id,action,detail_json,created_at) VALUES(?,?,?,?,?)",
                   (row["listing_id"], recommendation_id, "recommendation_approved",
                    json.dumps({"field": row["field"]}, ensure_ascii=False), now))
    return jsonify(ok=True, status="approved", message="已记录审批；尚未修改平台商品")


@store_api.post("/api/recommendations/<int:recommendation_id>/apply")
def apply_recommendation(recommendation_id):
    with closing(db_connect()) as db, db:
        row = db.execute("""
            SELECT r.*,l.platform_product_id,s.platform,s.connection_status
            FROM listing_recommendations r JOIN listings l ON l.id=r.listing_id
            JOIN stores s ON s.id=l.store_id WHERE r.id=?
        """, (recommendation_id,)).fetchone()
        if row is None:
            return jsonify(error="建议不存在"), 404
        if row["status"] != "approved":
            return jsonify(error="必须先审批建议才能申请执行"), 409
        if row["connection_status"] != "connected":
            return jsonify(error="店铺尚未完成官方授权连接；建议已审批，但未修改平台商品",
                           status="approved", applied=False), 409
        return jsonify(error=f"{row['platform']} 官方商品编辑适配器尚未配置；未修改平台商品",
                       status="approved", applied=False), 501


@store_api.get("/api/audit")
def get_audit():
    with closing(db_connect()) as db, db:
        rows = db.execute("SELECT * FROM operation_audit ORDER BY id DESC LIMIT 200").fetchall()
    return jsonify(events=[dict(x) for x in rows])
