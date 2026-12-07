import unittest
import tempfile
from pathlib import Path
from server.app import create_app


class CompetitorPriceHistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        database = str(Path(self.temp_dir.name) / "test.sqlite3")
        self.app = create_app({"TESTING": True, "DATABASE": database})
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_price_history_compares_real_snapshots_without_filling_gaps(self):
        payload = {"records": [
            {"platform":"pdd","productId":"P1","title":"测试商品","price":39.9,"observedAt":"2026-12-01T10:00:00","productUrl":"https://example.com/p/1"},
            {"platform":"pdd","productId":"P1","title":"测试商品","price":35.9,"observedAt":"2026-12-04T10:00:00","productUrl":"https://example.com/p/1"},
            {"platform":"pdd","productId":"P2","title":"无价格商品","price":None,"observedAt":"2026-12-04T11:00:00"}
        ]}
        imported = self.client.post("/api/competitors/import", json=payload)
        self.assertEqual(imported.status_code, 201)
        response = self.client.get("/api/competitors/price-history?platform=pdd")
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["count"], 2)
        priced = next(x for x in data["results"] if x["productId"] == "P1")
        self.assertEqual(priced["snapshotCount"], 2)
        self.assertEqual(priced["priceChange"], -4.0)
        self.assertAlmostEqual(priced["priceChangePercent"], -10.0250626566)
        self.assertEqual(priced["history"][0]["observedAt"], "2026-12-01T10:00:00")
        self.assertIsNone(next(x for x in data["results"] if x["productId"] == "P2")["latestPrice"])

    def test_platform_filter(self):
        self.client.post("/api/competitors/import", json={"records":[
            {"platform":"pdd","title":"拼多多商品","observedAt":"2026-12-01T10:00:00"},
            {"platform":"jd","title":"京东商品","observedAt":"2026-12-01T10:00:00"}
        ]})
        data = self.client.get("/api/competitors/price-history?platform=jd").get_json()
        self.assertEqual(data["count"], 1)
        self.assertEqual(data["results"][0]["platform"], "jd")


if __name__ == "__main__":
    unittest.main()
