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

ROOT = Path(__file__).resolve().parents[1]
APP_DIR = ROOT / "app"
DEFAULT_DB = ROOT / "data" / "1688ai.sqlite3"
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
        return jsonify(ok=True, database="sqlite", observations=count)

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
