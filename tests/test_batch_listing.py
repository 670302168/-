import json
import tempfile
import unittest
from pathlib import Path
from server.app import create_app

class BatchListingTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory()
  self.app=create_app({"TESTING":True,"DATABASE":str(Path(self.tmp.name)/"db.sqlite3")})
  self.client=self.app.test_client()
  store=self.client.post("/api/stores",json={"platform":"pdd","storeName":"测试店铺"})
  self.store_id=store.get_json()["storeId"]
 def tearDown(self): self.tmp.cleanup()
 def test_create_and_read_batch_with_variants(self):
  response=self.client.post("/api/listing-batches",json={"storeId":self.store_id,"name":"新品批次","products":[{"title":"测试多规格商品","price":19.9,"stock":50,"imageUrls":["https://example.com/a.jpg"],"variants":[{"name":"颜色","value":"黑色","price":19.9,"stock":50}]}]})
  self.assertEqual(response.status_code,201)
  bid=response.get_json()["batchId"]
  detail=self.client.get(f"/api/listing-batches/{bid}").get_json()
  self.assertEqual(detail["items"][0]["variants"][0]["value"],"黑色")
 def test_approve_batch(self):
  made=self.client.post("/api/listing-batches",json={"storeId":self.store_id,"products":[{"title":"商品"}]}).get_json()
  response=self.client.post(f"/api/listing-batches/{made['batchId']}/approve",json={})
  self.assertEqual(response.status_code,200)
  self.assertEqual(response.get_json()["status"],"approved")
 def test_reject_bad_stock(self):
  response=self.client.post("/api/listing-batches",json={"storeId":self.store_id,"products":[{"title":"商品","stock":-1}]})
  self.assertEqual(response.status_code,400)

if __name__=="__main__": unittest.main()
