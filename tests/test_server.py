import json
import tempfile
import unittest
from pathlib import Path

from server.app import create_app


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = create_app({"TESTING": True, "DATABASE": str(Path(self.tmp.name) / "test.sqlite3")})
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def sample(self):
        return {
            "platform": "pdd", "productId": "P-100", "title": "测试商品",
            "observedAt": "2026-12-01T12:00:00", "category": "家居",
            "views": 100, "clicks": 20, "orders": 5, "units": 8,
            "revenue": 800, "cost": 50, "refundRate": 0.02,
            "source": "测试 CSV"
        }

    def test_health_and_import_roundtrip(self):
        response = self.client.post("/api/import", json={
            "sourceName": "sample.csv", "records": [self.sample()]
        })
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json()["imported"], 1)
        self.assertEqual(self.client.get("/api/health").get_json()["observations"], 1)
        self.assertEqual(self.client.get("/api/health").get_json()["appVersion"], "1.7.1-dev")
        records = self.client.get("/api/products").get_json()["records"]
        self.assertEqual(records[0]["productId"], "P-100")
        summary = self.client.get("/api/summary").get_json()
        self.assertEqual(summary["products"], 1)
        self.assertEqual(summary["recentImports"][0]["sourceName"], "sample.csv")

    def test_rejects_missing_required_field(self):
        row = self.sample()
        del row["productId"]
        response = self.client.post("/api/import", json={"records": [row]})
        self.assertEqual(response.status_code, 400)
        self.assertIn("productId", response.get_json()["error"])
        self.assertEqual(self.client.get("/api/health").get_json()["observations"], 0)

    def test_rejects_invalid_refund_rate(self):
        row = self.sample()
        row["refundRate"] = 12
        response = self.client.post("/api/import", json={"records": [row]})
        self.assertEqual(response.status_code, 400)

    def test_platform_filter(self):
        self.client.post("/api/import", json={"records": [self.sample()]})
        other = self.sample()
        other.update(platform="jd", productId="J-1")
        self.client.post("/api/import", json={"records": [other]})
        rows = self.client.get("/api/products?platform=jd").get_json()["records"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["platform"], "jd")


    def test_manual_competitor_snapshot_import_and_summary(self):
        response = self.client.post("/api/competitors/import", json={"records": [{
            "platform": "pdd",
            "keyword": "收纳盒",
            "category": "家居",
            "productId": "C-1",
            "title": "透明收纳盒",
            "sellerName": "竞品店铺A",
            "price": 19.9,
            "displayedSales": "已售1万+",
            "reviewCount": 520,
            "observedAt": "2026-12-01T12:00:00",
            "productUrl": "https://example.invalid/item/1",
            "source": "人工公开页面记录",
        }]})
        self.assertEqual(response.status_code, 201)
        summary = self.client.get("/api/competitors/summary?platform=pdd").get_json()
        self.assertEqual(summary["count"], 1)
        group = summary["groups"][0]
        self.assertEqual(group["productCount"], 1)
        self.assertEqual(group["sellerCount"], 1)
        self.assertEqual(group["priceMedian"], 19.9)

    def test_competitor_match_endpoint_compares_same_platform_titles(self):
        own = self.sample()
        own.update(productId="OWN-1", title="透明塑料收纳盒 5层", price=30, cost=12)
        imported = self.client.post("/api/import", json={"records": [own]})
        self.assertEqual(imported.status_code, 201)
        rival = {
            "platform": "pdd", "keyword": "收纳盒", "category": "家居",
            "productId": "RIVAL-1", "title": "家用透明塑料收纳盒 5层",
            "sellerName": "竞品店", "price": 25, "displayedSales": "已售1000",
            "reviewCount": 20, "observedAt": "2026-12-01T12:00:00",
            "productUrl": "https://example.invalid/item/1", "source": "人工采集",
        }
        self.assertEqual(self.client.post("/api/competitors/import", json={"records": [rival]}).status_code, 201)
        response = self.client.get("/api/competitors/matches?platform=pdd&min_score=0.3")
        self.assertEqual(response.status_code, 200)
        result = response.get_json()
        self.assertEqual(result["matchedProducts"], 1)
        match = result["results"][0]["competitorMatches"][0]
        self.assertEqual(match["competitorProductId"], "RIVAL-1")
        self.assertEqual(match["priceGapPercent"], 20.0)

    def test_opportunity_endpoint_uses_local_imported_data(self):
        rows = []
        for day in range(1, 8):
            row = self.sample()
            row.update(
                productId="OP-1",
                observedAt=f"2026-11-{day:02d}T12:00:00",
                units=day * 3,
                competitorCount=15,
                price=39.9,
                cost=15,
                shipping=2,
                fees=1,
            )
            rows.append(row)
        imported = self.client.post("/api/import", json={"records": rows})
        self.assertEqual(imported.status_code, 201)
        response = self.client.get("/api/opportunities?platform=pdd&category=家居")
        self.assertEqual(response.status_code, 200)
        result = response.get_json()
        self.assertEqual(result["count"], 1)
        candidate = result["candidates"][0]
        self.assertEqual(candidate["productId"], "OP-1")
        self.assertEqual(candidate["observedDays"], 7)
        self.assertIsNotNone(candidate["growth"])

    def test_xlsx_import_without_platform_api(self):
        from io import BytesIO
        from openpyxl import Workbook
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["商品ID", "商品标题", "日期", "销量", "售价", "采购成本"])
        sheet.append(["X-1", "Excel 测试商品", "2026-12-01", 12, 29.9, 10])
        buffer = BytesIO()
        workbook.save(buffer)
        buffer.seek(0)
        response = self.client.post(
            "/api/import-xlsx",
            data={"platform": "pdd", "file": (buffer, "report.xlsx")},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json()["imported"], 1)
        records = self.client.get("/api/products").get_json()["records"]
        self.assertEqual(records[0]["productId"], "X-1")
        self.assertEqual(records[0]["platform"], "pdd")


if __name__ == "__main__":
    unittest.main()
