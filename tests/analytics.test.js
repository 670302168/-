import test from "node:test";
import assert from "node:assert/strict";
import {parseCSV,normalizeRows} from "../app/analytics/csv-import.js";

test("CSV parser handles BOM, quoted commas and escaped quotes",()=>{
 const rows=parseCSV('\uFEFF平台,商品ID,商品标题\n拼多多,1,"灯, 户外"\n拼多多,2,"他说""好""产品"');
 assert.equal(rows.length,2); assert.equal(rows[0]["商品标题"],"灯, 户外"); assert.equal(rows[1]["商品标题"],'他说"好"产品');
});
test("Chinese platform report headers map into unified schema",()=>{
 const [r]=normalizeRows([{"商品ID":"A1","商品标题":"露营灯","日期":"2026-12-01","销量":"1,200","曝光量":"5000","点击量":"300","订单数":"40","采购成本":"25","退款率":"5%"}],"pdd");
 assert.equal(r.platform,"pdd"); assert.equal(r.productId,"A1"); assert.equal(r.units,1200); assert.equal(r.views,5000); assert.equal(r.refundRate,0.05); assert.equal(r.observedAt,"2026-12-01T12:00:00");
});
test("bad numeric values produce row-specific errors",()=>{
 assert.throws(()=>normalizeRows([{"商品ID":"1","点击量":"很多"}]),/第 2 行/);
});
test("CSV parser rejects unclosed quotes and blank headers",()=>{
 assert.throws(()=>parseCSV('a,b\n1,"bad'),/未闭合/);
 assert.throws(()=>parseCSV('a,\n1,2'),/空字段/);
});
