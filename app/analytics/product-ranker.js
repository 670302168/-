/**
 * 跨平台商品时段分析核心（纯 JavaScript，无外部依赖）
 * 只分析用户导入或授权连接的数据；不会生成虚构销量。
 */
const REQUIRED = ["platform", "productId", "title", "observedAt"];
const NUMERIC = ["views", "clicks", "orders", "units", "revenue", "price", "cost", "shipping", "fees", "refundRate", "competitorCount"];

export function validateRecord(row) {
  const errors = REQUIRED.filter(k => row[k] === undefined || row[k] === null || String(row[k]).trim() === "");
  if (errors.length) return { ok: false, errors: errors.map(k => "缺少字段：" + k) };
  const date = new Date(row.observedAt);
  if (Number.isNaN(date.getTime())) return { ok: false, errors: ["observedAt 不是有效日期"] };
  for (const key of NUMERIC) {
    if (row[key] !== undefined && row[key] !== "" && !Number.isFinite(Number(row[key]))) {
      return { ok: false, errors: [key + " 必须是数字"] };
    }
  }
  return { ok: true, errors: [] };
}

const n = (v) => v === undefined || v === null || v === "" ? null : Number(v);
const sum = (rows, key) => rows.reduce((a, r) => a + (n(r[key]) || 0), 0);
const avg = (rows, key) => {
  const values = rows.map(r => n(r[key])).filter(v => v !== null);
  return values.length ? values.reduce((a,b)=>a+b,0) / values.length : null;
};

export function timeBucket(dateLike, granularity = "hour") {
  const d = new Date(dateLike);
  if (granularity === "hour") return String(d.getHours()).padStart(2,"0") + ":00";
  if (granularity === "weekday") return ["周日","周一","周二","周三","周四","周五","周六"][d.getDay()];
  if (granularity === "week") {
    const x = new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()));
    x.setUTCDate(x.getUTCDate() + 4 - (x.getUTCDay() || 7));
    const yearStart = new Date(Date.UTC(x.getUTCFullYear(),0,1));
    const week = Math.ceil((((x - yearStart) / 86400000) + 1) / 7);
    return x.getUTCFullYear() + "-W" + String(week).padStart(2,"0");
  }
  if (granularity === "month") return d.getFullYear() + "-" + String(d.getMonth()+1).padStart(2,"0");
  return d.toISOString().slice(0,10);
}

function percentile(values, value) {
  const valid = values.filter(Number.isFinite);
  if (valid.length < 2) return 0.5;
  const below = valid.filter(v => v < value).length;
  const equal = valid.filter(v => v === value).length;
  return (below + equal * 0.5) / valid.length;
}

function aggregate(rows) {
  const first = rows[0];
  const views=sum(rows,"views"), clicks=sum(rows,"clicks"), orders=sum(rows,"orders");
  const units=sum(rows,"units"), revenue=sum(rows,"revenue");
  const price=avg(rows,"price"), cost=avg(rows,"cost"), shipping=avg(rows,"shipping"), fees=avg(rows,"fees");
  const refund=avg(rows,"refundRate");
  const profitPerUnit = price !== null && cost !== null
    ? price - cost - (shipping || 0) - (fees || 0) - price * ((refund || 0) > 1 ? refund/100 : (refund || 0))
    : null;
  const margin = profitPerUnit !== null && price > 0 ? profitPerUnit / price : null;
  const durationDays = Math.max(1, new Set(rows.map(r => String(r.observedAt).slice(0,10))).size);
  const completeness = ["views","clicks","orders","units","revenue","price","cost","competitorCount"]
    .filter(k => rows.some(r => n(r[k]) !== null)).length / 8;
  return {
    platform:first.platform, productId:first.productId, title:first.title, category:first.category || "未分类",
    rows:rows.length, views, clicks, orders, units, revenue,
    ctr:views ? clicks/views : null, conversion:clicks ? orders/clicks : null,
    salesPerDay:units/durationDays, price, profitPerUnit, margin,
    competitors:avg(rows,"competitorCount"), refundRate:refund,
    completeness, durationDays, lastSeen:rows.map(r=>new Date(r.observedAt)).sort((a,b)=>b-a)[0].toISOString()
  };
}

function scoreCohort(items) {
  const fields = ["salesPerDay","conversion","ctr","margin"];
  const values = Object.fromEntries(fields.map(k => [k, items.map(x=>x[k]).filter(Number.isFinite)]));
  for (const item of items) {
    const demand = percentile(values.salesPerDay, item.salesPerDay);
    const conversion = percentile(values.conversion, item.conversion);
    const ctr = percentile(values.ctr, item.ctr);
    const margin = percentile(values.margin, item.margin);
    const comp = item.competitors === null ? 0.5 : 1 - percentile(items.map(x=>x.competitors).filter(Number.isFinite), item.competitors);
    const parts = [
      [demand,0.34,item.salesPerDay !== null],
      [conversion,0.18,item.conversion !== null],
      [ctr,0.10,item.ctr !== null],
      [margin,0.28,item.margin !== null],
      [comp,0.10,item.competitors !== null]
    ];
    const availableWeight = parts.filter(p=>p[2]).reduce((a,p)=>a+p[1],0);
    item.score = availableWeight ? Math.round(100 * parts.reduce((a,p)=>a+(p[2]?p[0]*p[1]:0),0) / availableWeight) : null;
    item.confidence = Math.round(100 * item.completeness * Math.min(1,item.rows/5) * Math.min(1,item.durationDays/3));
    item.rankStatus = item.confidence < 35 || item.score === null ? "数据不足" : item.confidence < 65 ? "观察候选" : "可比较";
    item.reasons = [];
    if (demand >= .75) item.reasons.push("销售速度处于同组较高水平");
    if (item.margin !== null && item.margin >= .25) item.reasons.push("估算毛利率较好");
    if (item.competitors !== null && comp >= .75) item.reasons.push("竞争数量相对较少");
    if (item.conversion !== null && conversion >= .75) item.reasons.push("转化表现较好");
    if (!item.reasons.length) item.reasons.push("继续积累数据后再判断");
  }
  return items.sort((a,b)=>(b.score ?? -1)-(a.score ?? -1));
}

/**
 * granularity: hour | weekday | day | week | month
 * cohort is deliberately separated by platform + category + time bucket.
 * This avoids treating cross-platform raw sales counts as directly comparable.
 */
export function analyzeProducts(records, {granularity="hour", platform="all", category="all"}={}) {
  const valid=[], rejected=[];
  for (const row of records) {
    const check=validateRecord(row);
    if (!check.ok) { rejected.push({row,errors:check.errors}); continue; }
    if (platform !== "all" && row.platform !== platform) continue;
    if (category !== "all" && row.category !== category) continue;
    valid.push(row);
  }
  const groups=new Map();
  for (const row of valid) {
    const key=[row.platform,row.category || "未分类",timeBucket(row.observedAt,granularity)].join("::");
    if (!groups.has(key)) groups.set(key,[]);
    groups.get(key).push(row);
  }
  const buckets=[];
  for (const [key, rows] of groups) {
    const byProduct=new Map();
    for (const row of rows) {
      const id=String(row.productId);
      if (!byProduct.has(id)) byProduct.set(id,[]);
      byProduct.get(id).push(row);
    }
    const products=scoreCohort([...byProduct.values()].map(aggregate));
    const [platformName,cat,bucket]=key.split("::");
    buckets.push({platform:platformName,category:cat,bucket,products,best:products[0] || null});
  }
  buckets.sort((a,b)=>a.bucket.localeCompare(b.bucket));
  const platforms=[...new Set(valid.map(r=>r.platform))].sort();
  const categories=[...new Set(valid.map(r=>r.category || "未分类"))].sort();
  return {
    summary:{input:records.length,valid:valid.length,rejected:rejected.length,productCount:new Set(valid.map(r=>r.platform+"::"+r.productId)).size,bucketCount:buckets.length,platforms,categories},
    buckets,rejected,
    note:"评分仅用于同平台、同类目、同时间桶内的候选排序；不同平台的订单口径、流量口径可能不同，不应直接横向比较原始销量。"
  };
}
