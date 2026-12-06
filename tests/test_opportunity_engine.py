import unittest
from server.opportunity_engine import build_opportunities


class OpportunityEngineTests(unittest.TestCase):
    def make_rows(self, days=7, competitors=None):
        rows = []
        for day in range(days):
            rows.append({
                "platform": "pdd",
                "product_id": "P-1",
                "title": "测试收纳用品",
                "category": "家居",
                "observed_at": f"2026-11-{day + 1:02d}T12:00:00",
                "units": 10 + day,
                "price": 39.9,
                "cost": 15,
                "shipping": 2,
                "fees": 1,
                "refund_rate": 0.02,
                "competitor_count": competitors,
            })
        return rows

    def test_missing_competition_is_not_called_blue_ocean(self):
        result = build_opportunities(self.make_rows(7, None))
        candidate = result["candidates"][0]
        self.assertEqual(candidate["status"], "潜力候选·竞争待核实")
        self.assertIsNone(candidate["competitors"])
        self.assertTrue(any("竞品数量" in x for x in candidate["reasons"]))

    def test_insufficient_history_is_flagged(self):
        result = build_opportunities(self.make_rows(2, 12))
        self.assertEqual(result["candidates"][0]["status"], "样本不足")
        self.assertIsNone(result["candidates"][0]["growth"])

    def test_platform_and_category_filters(self):
        rows = self.make_rows(7, 10)
        other = dict(rows[0], platform="jd", product_id="J-1")
        rows.append(other)
        result = build_opportunities(rows, platform="pdd", category="家居")
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["candidates"][0]["platform"], "pdd")


if __name__ == "__main__":
    unittest.main()
