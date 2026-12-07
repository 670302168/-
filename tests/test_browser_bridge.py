import unittest
from server.app import create_app


class BrowserBridgeTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"TESTING": True, "DATABASE": ":memory:"})
        self.client = self.app.test_client()

    def test_status_when_browser_is_not_running(self):
        response = self.client.get("/api/browser/status")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.get_json()["active"])

    def test_capture_requires_an_open_browser(self):
        response = self.client.get("/api/browser/capture")
        self.assertEqual(response.status_code, 409)
        self.assertIn("店铺浏览器尚未打开", response.get_json()["error"])

    def test_close_when_browser_is_not_running(self):
        response = self.client.post("/api/browser/close", json={})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["ok"])


if __name__ == "__main__":
    unittest.main()
