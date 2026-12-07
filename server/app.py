from __future__ import annotations

import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Any

from flask import Flask, jsonify, request, send_from_directory
from server.store_ops import install_store_ops
from server.store_api import store_api
from server.batch_listing import batch_api, install_batch_listing
from server.browser_bridge import browser_api
from server.opportunity_engine import build_opportunities
from server.competitor_research import install_competitor_research, summarize_competitors
from server.competitor_matcher import match_competitors

ROOT = Path(__file__).resolve().parents[1]
APP_DIR = ROOT / "app"
DEFAULT_DB = ROOT / "data" / "1688ai.sqlite3"
APP_VERSION = "1.9-dev"
NUMERIC_FIELDS = ("views", "clicks", "orders", "units", "revenue", "price", "cost",
                  "shipping", "fees", "refundRate", "competitorCount")


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__, static_folder=None)
    app.config.update(
        DATABASE=os.environ.get("1688AI_DATABASE", str(DEFAULT_DB)),
        MAX_CONTENT_LENGTH=8 * 1024 * 1024,
        JSON_SORT_KEYS=False,
    )
    if test_config:
        app.config.update(test_config)

    def connect() -> sqlite3.Connection:
        path = Path(app.config["DATABASE"])
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        return conn

    def initialize() -> None:
        with closing(connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS import_batches (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_name TEXT NOT NULL DEFAULT '',
                    platform TEXT NOT NULL DEFAULT '',
                    row_count INTEGER NOT NULL,
                    imported_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS product_observations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    batch_id INTEGER NOT NULL REFERENCES import_batches(id) ON DELETE CASCADE,
                    platform TEXT NOT NULL,
                    product_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    observed_at TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT '',
                    views REAL, clicks REAL, orders REAL, units REAL, revenue REAL,
                    price REAL, cost REAL, shipping REAL, fees REAL, refund_rate REAL,
                    competitor_count REAL, currency TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT '',
                    raw_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_observations_product_time
                    ON product_observations(platform, product_id, observed_at);
                CREATE INDEX IF NOT EXISTS idx_observations_category_time
                    ON product_observations(platform, category, observed_at);
                CREATE INDEX IF NOT EXISTS idx_batches_imported
                    ON import_batches(imported_at);
            """)
            install_store_ops(db)
            install_batch_listing(db)
            install_competitor_research(db)

    @app.get("/")
    def home():
        return send_from_directory(APP_DIR, "index.html")

    @app.get("/selection-radar")
    def selection_radar():
        return send_from_directory(APP_DIR, "selection-radar.html")

    @app.get("/batch-listing")
    def batch_listing():
        return send_from_directory(APP_DIR, "batch-listing.html")

    @app.get("/store-operations")
    def store_operations():
        return send_from_directory(APP_DIR, "store-operations.html")

    @app.get("/<path:asset>")
    def static_assets(asset: str):
        return send_from_directory(APP_DIR, asset)

    @app.get("/api/health")
    def health():
        with closing(connect()) as db, db:
            count = db.execute("SELECT COUNT(*) FROM product_observations").fetchone()[0]
        return jsonify(ok=True, appVersion=APP_VERSION, database="sqlite", observations=count)

    @app.post("/api/import")
    def import_records():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or not isinstance(payload.get("records"), list):
            return jsonify(error="请求必须包含 records 数组"), 400
        records = payload["records"]
        if not records:
            return jsonify(error="没有可导入的有效记录"), 400
        if len(records) > 20000:
            return jsonify(error="单批最多导入 20000 行，请拆分文件"), 413

        prepared: list[dict[str, Any]] = []
        for index, item in enumerate(records, start=1):
            if not isinstance(item, dict):
                return jsonify(error=f"第 {index} 行不是对象"), 400
            required = ("platform", "productId", "title", "observedAt")
            missing = [key for key in required if item.get(key) in (None, "")]
            if missing:
                return jsonify(error=f"第 {index} 行缺少必填字段：{', '.join(missing)}"), 400
            try:
                stamp = str(item["observedAt"]).replace("Z", "+00:00")
                datetime.fromisoformat(stamp)
            except (TypeError, ValueError):
                return jsonify(error=f"第 {index} 行日期格式无效：{item.get('observedAt')}"), 400
            row = dict(item)
            for field in NUMERIC_FIELDS:
                value = row.get(field)
                if value in (None, ""):
                    row[field] = None
                    continue
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    return jsonify(error=f"第 {index} 行字段 {field} 必须是数字"), 400
                if field == "refundRate" and not 0 <= value <= 1:
                    return jsonify(error=f"第 {index} 行退款率必须在 0 到 1 之间"), 400
            prepared.append(row)

        platforms = sorted({str(x["platform"]) for x in prepared})
        platform_label = platforms[0] if len(platforms) == 1 else "多平台"
        now = datetime.now().astimezone().isoformat(timespec="seconds")
        with closing(connect()) as db, db:
            cursor = db.execute(
                "INSERT INTO import_batches(source_name, platform, row_count, imported_at) VALUES(?,?,?,?)",
                (str(payload.get("sourceName", ""))[:255], platform_label, len(prepared), now),
            )
            batch_id = cursor.lastrowid
            values = []
            for row in prepared:
                values.append((
                    batch_id, str(row["platform"]), str(row["productId"]), str(row["title"]),
                    str(row["observedAt"]), str(row.get("category") or ""),
                    row.get("views"), row.get("clicks"), row.get("orders"), row.get("units"),
                    row.get("revenue"), row.get("price"), row.get("cost"), row.get("shipping"),
                    row.get("fees"), row.get("refundRate"), row.get("competitorCount"),
                    str(row.get("currency") or ""), str(row.get("source") or "用户导入 CSV"),
                    json.dumps(row, ensure_ascii=False, separators=(",", ":")),
                ))
            db.executemany("""
                INSERT INTO product_observations(
                    batch_id, platform, product_id, title, observed_at, category,
                    views, clicks, orders, units, revenue, price, cost, shipping, fees,
                    refund_rate, competitor_count, currency, source, raw_json
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, values)
        return jsonify(ok=True, batchId=batch_id, imported=len(prepared)), 201

    @app.post("/api/import-xlsx")
    def import_xlsx():
        uploaded = request.files.get("file")
        if uploaded is None or not uploaded.filename:
            return jsonify(error="请选择 XLSX 文件"), 400
        if not uploaded.filename.lower().endswith(".xlsx"):
            return jsonify(error="目前仅支持 .xlsx 格式的 Excel 文件"), 400
        platform_override = str(request.form.get("platform", "")).strip()
        try:
            from io import BytesIO
            from openpyxl import load_workbook
            workbook = load_workbook(BytesIO(uploaded.read()), read_only=True, data_only=True)
            sheet = workbook.active
            iterator = sheet.iter_rows(values_only=True)
            headers = next(iterator, None)
            if not headers:
                return jsonify(error="Excel 工作表为空"), 400
            header_names = [str(x).strip() if x is not None else "" for x in headers]
            if any(not x for x in header_names):
                return jsonify(error="Excel 首行存在空表头，请先补全字段名称"), 400
            aliases = {
                "platform": ["platform", "平台", "店铺平台", "渠道"],
                "productId": ["productId", "商品ID", "商品id", "商品编号", "宝贝ID", "货品ID", "商品编码", "item_id"],
                "title": ["title", "商品标题", "商品名称", "宝贝标题", "产品名称", "名称"],
                "observedAt": ["observedAt", "统计时间", "日期", "时间", "数据日期", "创建时间", "支付日期"],
                "category": ["category", "类目", "商品类目", "一级类目", "分类"],
                "views": ["views", "曝光量", "展现量", "浏览量", "访客数", "商品访客数"],
                "clicks": ["clicks", "点击量", "商品点击量", "点击人数"],
                "orders": ["orders", "订单数", "支付订单数", "成交订单数", "下单数"],
                "units": ["units", "销量", "成交件数", "支付件数", "商品销量"],
                "revenue": ["revenue", "成交金额", "支付金额", "销售额", "实收金额", "GMV"],
                "price": ["price", "售价", "商品价格", "成交均价", "客单价"],
                "cost": ["cost", "采购成本", "供货价", "成本价", "拿货价"],
                "shipping": ["shipping", "运费", "物流成本", "单件运费"],
                "fees": ["fees", "平台费用", "佣金", "手续费", "单件费用"],
                "refundRate": ["refundRate", "退款率", "退款比例", "售后退款率"],
                "competitorCount": ["competitorCount", "竞品数", "竞争商品数", "同类商品数"],
                "currency": ["currency", "币种", "货币"],
                "source": ["source", "数据来源", "来源"],
            }
            header_lookup = {name.lower().replace(" ", "").replace("_", ""): i for i, name in enumerate(header_names)}
            positions = {}
            for field, names in aliases.items():
                for name in names:
                    key = name.lower().replace(" ", "").replace("_", "")
                    if key in header_lookup:
                        positions[field] = header_lookup[key]
                        break
            records = []
            for row_number, values in enumerate(iterator, start=2):
                if not any(value is not None and str(value).strip() for value in values):
                    continue
                record = {}
                for field, position in positions.items():
                    value = values[position] if position < len(values) else None
                    if value is not None:
                        if field == "observedAt" and hasattr(value, "isoformat"):
                            value = value.isoformat()
                        record[field] = value
                if platform_override:
                    record["platform"] = platform_override
                if record.get("observedAt") and len(str(record["observedAt"])) == 10:
                    record["observedAt"] = str(record["observedAt"]) + "T12:00:00"
                for field in NUMERIC_FIELDS:
                    value = record.get(field)
                    if value in (None, ""):
                        record[field] = None
                    else:
                        try:
                            if isinstance(value, bool):
                                raise ValueError()
                            number = float(str(value).replace(",", "").replace("￥", "").replace("¥", "").replace("%", "").strip())
                            if not __import__("math").isfinite(number):
                                raise ValueError()
                            if field == "refundRate" and number > 1 and number <= 100:
                                number /= 100
                            record[field] = number
                        except (TypeError, ValueError):
                            return jsonify(error=f"Excel 第 {row_number} 行字段 {field} 不是有效数字"), 400
                if not record.get("platform") or not record.get("productId") or not record.get("title") or not record.get("observedAt"):
                    continue
                try:
                    datetime.fromisoformat(str(record["observedAt"]).replace("Z", "+00:00"))
                except ValueError:
                    return jsonify(error=f"Excel 第 {row_number} 行日期格式无效"), 400
                record.setdefault("category", "")
                record.setdefault("currency", "")
                record.setdefault("source", "用户导入 XLSX")
                records.append(record)
            workbook.close()
        except Exception as exc:
            return jsonify(error=f"读取 Excel 失败：{type(exc).__name__}: {exc}"), 400

        if not records:
            return jsonify(error="没有找到包含平台、商品ID、标题和日期的有效数据行；可在导入时指定平台"), 400
        if len(records) > 20000:
            return jsonify(error="单批最多导入 20000 行，请拆分文件"), 413
        now = datetime.now().astimezone().isoformat(timespec="seconds")
        platform_names = sorted({str(x["platform"]) for x in records})
        platform_label = platform_names[0] if len(platform_names) == 1 else "多平台"
        with closing(connect()) as db, db:
            cursor = db.execute(
                "INSERT INTO import_batches(source_name, platform, row_count, imported_at) VALUES(?,?,?,?)",
                (uploaded.filename[:255], platform_label, len(records), now),
            )
            batch_id = cursor.lastrowid
            values = [(
                batch_id, str(row["platform"]), str(row["productId"]), str(row["title"]),
                str(row["observedAt"]), str(row.get("category") or ""),
                row.get("views"), row.get("clicks"), row.get("orders"), row.get("units"),
                row.get("revenue"), row.get("price"), row.get("cost"), row.get("shipping"),
                row.get("fees"), row.get("refundRate"), row.get("competitorCount"),
                str(row.get("currency") or ""), str(row.get("source") or "用户导入 XLSX"),
                json.dumps(row, ensure_ascii=False, separators=(",", ":")),
            ) for row in records]
            db.executemany("""
                INSERT INTO product_observations(
                    batch_id, platform, product_id, title, observed_at, category,
                    views, clicks, orders, units, revenue, price, cost, shipping, fees,
                    refund_rate, competitor_count, currency, source, raw_json
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, values)
        return jsonify(ok=True, batchId=batch_id, imported=len(records)), 201

    @app.get("/api/products")
    def products():
        limit = min(max(request.args.get("limit", default=5000, type=int) or 5000, 1), 20000)
        platform = request.args.get("platform", "")
        params: list[Any] = []
        where = ""
        if platform:
            where = "WHERE platform = ?"
            params.append(platform)
        params.append(limit)
        with closing(connect()) as db, db:
            rows = db.execute(f"""
                SELECT raw_json FROM product_observations {where}
                ORDER BY observed_at DESC, id DESC LIMIT ?
            """, params).fetchall()
        return jsonify(records=[json.loads(row["raw_json"]) for row in reversed(rows)])

    @app.get("/api/opportunities")
    def opportunities():
        platform = request.args.get("platform", "all")
        category = request.args.get("category", "all")
        limit = request.args.get("limit", default=50, type=int) or 50
        with closing(connect()) as db, db:
            rows = db.execute("""
                SELECT platform, product_id, title, observed_at, category,
                       units, price, cost, shipping, fees, refund_rate, competitor_count
                FROM product_observations
                ORDER BY observed_at DESC, id DESC
                LIMIT 50000
            """).fetchall()
        result = build_opportunities(
            [dict(row) for row in rows], platform=platform,
            category=category, limit=limit
        )
        return jsonify(**result)

    @app.post("/api/competitors/import")
    def import_competitor_snapshots():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or not isinstance(payload.get("records"), list):
            return jsonify(error="请求必须包含 records 数组"), 400
        records = payload["records"]
        if not records:
            return jsonify(error="没有可导入的竞品记录"), 400
        if len(records) > 10000:
            return jsonify(error="单批最多导入 10000 条竞品快照"), 413
        prepared = []
        numeric_fields = ("price", "reviewCount")
        for index, item in enumerate(records, start=1):
            if not isinstance(item, dict):
                return jsonify(error=f"第 {index} 行不是对象"), 400
            required = ("platform", "title", "observedAt")
            missing = [key for key in required if item.get(key) in (None, "")]
            if missing:
                return jsonify(error=f"第 {index} 行缺少字段：{', '.join(missing)}"), 400
            try:
                datetime.fromisoformat(str(item["observedAt"]).replace("Z", "+00:00"))
            except ValueError:
                return jsonify(error=f"第 {index} 行采集日期无效"), 400
            row = dict(item)
            for field in numeric_fields:
                value = row.get(field)
                if value in (None, ""):
                    row[field] = None
                else:
                    try:
                        number = float(str(value).replace(",", "").replace("￥", "").replace("¥", "").replace("%", "").strip())
                        if not __import__("math").isfinite(number) or number < 0:
                            raise ValueError()
                        row[field] = number
                    except (TypeError, ValueError):
                        return jsonify(error=f"第 {index} 行 {field} 必须是非负数字"), 400
            prepared.append(row)
        now = datetime.now().astimezone().isoformat(timespec="seconds")
        with closing(connect()) as db, db:
            db.executemany("""
                INSERT INTO competitor_snapshots(
                    platform, keyword, category, product_id, title, seller_name,
                    price, displayed_sales, review_count, observed_at, product_url, source, created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(platform, product_id, observed_at, keyword) DO UPDATE SET
                    category=excluded.category, title=excluded.title,
                    seller_name=excluded.seller_name, price=excluded.price,
                    displayed_sales=excluded.displayed_sales, review_count=excluded.review_count,
                    product_url=excluded.product_url, source=excluded.source, created_at=excluded.created_at
            """, [(
                str(row["platform"]), str(row.get("keyword") or ""), str(row.get("category") or ""),
                str(row.get("productId") or ""), str(row["title"]), str(row.get("sellerName") or ""),
                row.get("price"), str(row.get("displayedSales") or ""), row.get("reviewCount"),
                str(row["observedAt"]), str(row.get("productUrl") or ""),
                str(row.get("source") or "用户人工采集"), now,
            ) for row in prepared])
        return jsonify(ok=True, imported=len(prepared)), 201

    @app.get("/api/competitors/summary")
    def competitor_summary():
        platform = request.args.get("platform", "all")
        keyword = request.args.get("keyword", "")
        clauses, params = [], []
        if platform != "all":
            clauses.append("platform=?")
            params.append(platform)
        if keyword:
            clauses.append("keyword LIKE ?")
            params.append("%" + keyword + "%")
        where = "WHERE " + " AND ".join(clauses) if clauses else ""
        with closing(connect()) as db, db:
            rows = db.execute(
                "SELECT platform, keyword, category, product_id, title, seller_name, price, "
                "displayed_sales, review_count, observed_at, source "
                "FROM competitor_snapshots " + where + " ORDER BY observed_at DESC LIMIT 20000",
                params,
            ).fetchall()
        return jsonify(**summarize_competitors([dict(row) for row in rows]))

    @app.get("/api/competitors/price-history")
    def competitor_price_history():
        """Return chronological observed prices; never interpolate missing observations."""
        platform = request.args.get("platform", "all")
        limit = max(1, min(request.args.get("limit", default=100, type=int) or 100, 500))
        clauses, params = [], []
        if platform != "all":
            clauses.append("platform=?")
            params.append(platform)
        where = "WHERE " + " AND ".join(clauses) if clauses else ""
        with closing(connect()) as db, db:
            rows = db.execute(
                "SELECT platform, product_id, title, seller_name, price, displayed_sales, "
                "observed_at, product_url, source FROM competitor_snapshots " + where +
                " ORDER BY observed_at DESC LIMIT 20000", params
            ).fetchall()
        groups = {}
        for row in rows:
            item = dict(row)
            identity = item["product_id"] or item["product_url"] or item["title"]
            key = (item["platform"], identity)
            groups.setdefault(key, []).append(item)
        results = []
        for (item_platform, _identity), snapshots in groups.items():
            snapshots.sort(key=lambda x: x["observed_at"])
            priced = [x for x in snapshots if x["price"] is not None]
            latest = priced[-1] if priced else snapshots[-1]
            previous = priced[-2] if len(priced) > 1 else None
            first = priced[0] if priced else None
            prices = [float(x["price"]) for x in priced]
            delta = (float(latest["price"]) - float(previous["price"])) if previous else None
            pct = (delta / float(previous["price"]) * 100) if previous and previous["price"] else None
            results.append({
                "platform": item_platform, "productId": latest["product_id"],
                "title": latest["title"], "sellerName": latest["seller_name"],
                "productUrl": latest["product_url"], "latestPrice": latest["price"],
                "previousPrice": previous["price"] if previous else None,
                "priceChange": delta, "priceChangePercent": pct,
                "minPrice": min(prices) if prices else None,
                "maxPrice": max(prices) if prices else None,
                "snapshotCount": len(snapshots), "pricedSnapshotCount": len(priced),
                "firstObservedAt": first["observed_at"] if first else snapshots[0]["observed_at"],
                "lastObservedAt": latest["observed_at"],
                "history": [{"observedAt": x["observed_at"], "price": x["price"],
                             "displayedSales": x["displayed_sales"]} for x in snapshots[-30:]],
            })
        results.sort(key=lambda x: x["lastObservedAt"], reverse=True)
        return jsonify(count=len(results[:limit]), results=results[:limit],
                       note="价格变化仅比较已采集快照中的相邻有效价格；未采集日期不补值。页面促销、规格、运费变化可能影响可比性，请人工核对。")

    @app.get("/api/competitors/matches")
    def competitor_matches():
        platform = request.args.get("platform", "all")
        limit = max(1, min(request.args.get("limit", default=100, type=int) or 100, 500))
        try:
            min_score = float(request.args.get("min_score", "0.30"))
            if not 0 <= min_score <= 1:
                raise ValueError()
        except ValueError:
            return jsonify(error="min_score 必须是 0 到 1 之间的小数"), 400
        own_where = "WHERE p.id = (SELECT MAX(p2.id) FROM product_observations p2 WHERE p2.platform=p.platform AND p2.product_id=p.product_id)"
        comp_where = ""
        params = []
        if platform != "all":
            own_where += " AND p.platform=?"
            comp_where = "WHERE platform=?"
            params.append(platform)
        with closing(connect()) as db, db:
            own_rows = db.execute(
                "SELECT platform, product_id, title, category, price, cost "
                "FROM product_observations p " + own_where + " ORDER BY platform, title LIMIT 10000",
                params,
            ).fetchall()
            competitor_rows = db.execute(
                "SELECT platform, product_id, title, category, seller_name, price, displayed_sales, "
                "review_count, observed_at, product_url, source FROM competitor_snapshots "
                + comp_where + " ORDER BY observed_at DESC LIMIT 20000",
                params if comp_where else [],
            ).fetchall()
        result = match_competitors(
            [dict(row) for row in own_rows],
            [dict(row) for row in competitor_rows],
            min_score=min_score, limit=limit,
        )
        return jsonify(**result)

    @app.get("/api/summary")
    def summary():
        with closing(connect()) as db, db:
            row = db.execute("""
                SELECT COUNT(*) AS observations,
                       COUNT(DISTINCT platform) AS platforms,
                       COUNT(DISTINCT platform || ':' || product_id) AS products,
                       COUNT(DISTINCT substr(observed_at,1,10)) AS observed_days
                FROM product_observations
            """).fetchone()
            batches = db.execute("""
                SELECT id, source_name AS sourceName, platform, row_count AS rowCount, imported_at AS importedAt
                FROM import_batches ORDER BY id DESC LIMIT 10
            """).fetchall()
        return jsonify(**dict(row), recentImports=[dict(x) for x in batches])

    @app.errorhandler(413)
    def too_large(_error):
        return jsonify(error="上传内容超过 8MB 限制"), 413

    initialize()
    app.register_blueprint(store_api)
    app.register_blueprint(batch_api)
    app.register_blueprint(browser_api)
    return app


app = create_app()

if __name__ == "__main__":
    app.run(host=os.environ.get("HOST", "127.0.0.1"),
            port=int(os.environ.get("PORT", "8765")), debug=False, threaded=False)
