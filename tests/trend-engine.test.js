import test from "node:test";
import assert from "node:assert/strict";
import { analyzeTrends } from "../app/analytics/trend-engine.js";

test("trend engine identifies a product with rising daily units", () => {
  const rows=[];
  const quantities=[2,2,3,2,3,2,3,4,5,5,6,6,7,8];
  quantities.forEach((units,i)=>rows.push({
    platform:"pdd",productId:"p1",title:"增长商品",category:"家居",
    observedAt:new Date(2026,10,1+i,10).toISOString(),units,orders:units,views:100,clicks:20
  }));
  const result=analyzeTrends(rows,{recentPeriods:7});
  assert.equal(result.trends.length,1);
  assert.equal(result.trends[0].signal,"快速升温");
  assert.ok(result.trends[0].unitGrowth>0.3);
});

test("slot preference requires at least three observed days", () => {
  const rows=[];
  for(let i=0;i<3;i++) rows.push({
    platform:"jd",productId:"p2",title:"时段商品",category:"数码",
    observedAt:new Date(2026,10,1+i,20).toISOString(),units:4+i
  });
  const result=analyzeTrends(rows);
  assert.equal(result.slotPreferences.length,1);
  assert.equal(result.slotPreferences[0].hour,"20:00");
});

test("trend analysis never treats missing days as zero observations", () => {
  const rows=[
    {platform:"pdd",productId:"p3",title:"样本不足",observedAt:"2026-11-01T10:00:00",units:2},
    {platform:"pdd",productId:"p3",title:"样本不足",observedAt:"2026-11-08T10:00:00",units:9}
  ];
  const result=analyzeTrends(rows);
  assert.equal(result.trends.length,0);
  assert.equal(result.slotPreferences.length,0);
});
