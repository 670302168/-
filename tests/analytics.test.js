import test from "node:test";
import assert from "node:assert/strict";
import { analyzeProducts, timeBucket, validateRecord } from "../app/analytics/product-ranker.js";
import { parseCSV, normalizeRows } from "../app/analytics/csv-import.js";

test("CSV parser handles BOM, quoted commas and escaped quotes", () => {
  const rows = parseCSV('\uFEFFplatform,productId,title\n1688,1,"灯, 户外"\n1688,2,"他说""好""产品"');
  assert.equal(rows.length, 2);
  assert.equal(rows[0].title, "灯, 户外");
  assert.equal(rows[1].title, '他说"好"产品');
});

test("normalization converts numeric metrics", () => {
  const [row] = normalizeRows([{ platform:"pdd", productId:"1", title:"商品", observedAt:"2026-12-01T10:00:00", units:"12" }]);
  assert.equal(row.units, 12);
});

test("required fields and dates are validated", () => {
  assert.equal(validateRecord({platform:"pdd",productId:"1",title:"商品",observedAt:"2026-12-01"}).ok, true);
  assert.equal(validateRecord({platform:"pdd",productId:"1",title:"商品",observedAt:"bad-date"}).ok, false);
});

test("hour bucket preserves hour and weekday bucket is localized", () => {
  assert.equal(timeBucket("2026-12-01T09:25:00", "hour"), "09:00");
  assert.equal(timeBucket("2026-12-01T09:25:00", "weekday"), "周二");
});

test("analysis keeps platform cohorts separate and flags low evidence", () => {
  const records = [
    {platform:"pdd",productId:"A",title:"A商品",category:"灯具",observedAt:"2026-12-01T09:00:00",views:100,clicks:10,orders:2,units:2,price:100,cost:50,shipping:5,fees:3,competitorCount:20},
    {platform:"pdd",productId:"A",title:"A商品",category:"灯具",observedAt:"2026-12-02T09:00:00",views:120,clicks:15,orders:3,units:3,price:100,cost:50,shipping:5,fees:3,competitorCount:20},
    {platform:"jd",productId:"A",title:"A商品",category:"灯具",observedAt:"2026-12-01T09:00:00",views:900,clicks:90,orders:20,units:20,price:100,cost:50,shipping:5,fees:3,competitorCount:50}
  ];
  const result = analyzeProducts(records, {granularity:"hour"});
  assert.equal(result.summary.platforms.length, 2);
  assert.equal(result.buckets.length, 2);
  assert.ok(result.buckets.every(b => b.products.length === 1));
  assert.ok(result.buckets.every(b => ["数据不足","观察候选","可比较"].includes(b.best.rankStatus)));
});
