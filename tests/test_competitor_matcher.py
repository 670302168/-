import unittest

from server.competitor_matcher import match_competitors, title_similarity


class CompetitorMatcherTests(unittest.TestCase):
    def test_chinese_title_match_and_spec_conflict_penalty(self):
        close = title_similarity("透明塑料收纳盒 家用 5层", "家用透明塑料收纳盒 5层")
        mismatch = title_similarity("透明塑料收纳盒 家用 5层", "家用透明塑料收纳盒 3层")
        self.assertGreater(close, 0.75)
        self.assertLess(mismatch, close)

    def test_only_same_platform_is_compared(self):
        own = [{
            "platform": "pdd", "product_id": "P-1",
            "title": "透明塑料收纳盒 5层", "category": "家居", "price": 29.9, "cost": 12,
        }]
        rivals = [{
            "platform": "jd", "product_id": "J-1", "title": "透明塑料收纳盒 5层",
            "category": "家居", "seller_name": "京东店", "price": 25,
            "displayed_sales": "已售1000", "review_count": 20, "observed_at": "2026-12-01",
            "product_url": "", "source": "测试",
        }]
        result = match_competitors(own, rivals)
        self.assertEqual(result["matchedProducts"], 0)

    def test_returns_price_gap_and_reviewable_status(self):
        own = [{
            "platform": "pdd", "product_id": "P-1",
            "title": "透明塑料收纳盒 5层", "category": "家居", "price": 30, "cost": 12,
        }]
        rivals = [{
            "platform": "pdd", "product_id": "C-1", "title": "家用透明塑料收纳盒 5层",
            "category": "家居", "seller_name": "竞品店", "price": 25,
            "displayed_sales": "已售1000", "review_count": 20, "observed_at": "2026-12-01",
            "product_url": "https://example.invalid/p/1", "source": "人工采集",
        }]
        result = match_competitors(own, rivals, min_score=0.3)
        self.assertEqual(result["matchedProducts"], 1)
        match = result["results"][0]["competitorMatches"][0]
        self.assertEqual(match["priceGapPercent"], 20.0)
        self.assertIn("人工", match["source"])
        self.assertIn("确认", match["status"])


if __name__ == "__main__":
    unittest.main()
