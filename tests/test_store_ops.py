import tempfile
import unittest
from pathlib import Path

from server.app import create_app


class StoreOpsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = create_app({"TESTING": True, "DATABASE": str(Path(self.tmp.name) / "store.sqlite3")})
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def test_store_listing_competitor_and_suggestion_flow(self):
        store = self.client.post("/api/stores", json={"platform": "pdd", "storeName": "测试店铺"})
        self.assertEqual(store.status_code, 201)
        store_id = store.get_json()["storeId"]
        listing = self.client.post(f"/api/stores/{store_id}/listings", json={
            "productId": "P-1", "title": "短标题", "price": 199, "description": ""
        })
        self.assertEqual(listing.status_code, 201)
        listing_id = listing.get_json()["listingId"]
        competitor = self.client.post(f"/api/listings/{listing_id}/competitors", json={
            "competitorName": "竞品店铺", "title": "竞品标题", "price": 100
        })
        self.assertEqual(competitor.status_code, 201)
        generated = self.client.post(f"/api/listings/{listing_id}/recommendations/generate", json={})
        self.assertEqual(generated.status_code, 201)
        recommendations = generated.get_json()["recommendations"]
        self.assertTrue(any(x["field"] == "title" for x in recommendations))
        title_rec = next(x for x in recommendations if x["field"] == "title")
        approved = self.client.post(f"/api/recommendations/{title_rec['id']}/approve",
                                    json={"approvedValue": "经核实后的完整商品标题"})
        self.assertEqual(approved.status_code, 200)
        apply = self.client.post(f"/api/recommendations/{title_rec['id']}/apply", json={})
        self.assertEqual(apply.status_code, 409)
        self.assertFalse(apply.get_json()["applied"])

    def test_price_is_not_auto_approved(self):
        store_id = self.client.post("/api/stores", json={
            "platform": "pdd", "storeName": "店铺"
        }).get_json()["storeId"]
        listing_id = self.client.post(f"/api/stores/{store_id}/listings", json={
            "productId": "P-2", "title": "完整商品标题足够长", "price": 200
        }).get_json()["listingId"]
        self.client.post(f"/api/listings/{listing_id}/competitors", json={
            "competitorName": "对手", "title": "竞品", "price": 100
        })
        rows = self.client.post(f"/api/listings/{listing_id}/recommendations/generate",
                                json={}).get_json()["recommendations"]
        price_rec = next(x for x in rows if x["field"] == "price")
        response = self.client.post(f"/api/recommendations/{price_rec['id']}/approve",
                                    json={"approvedValue": "150"})
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
