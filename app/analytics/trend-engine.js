/**
 * 商品趋势与时段偏好分析。
 * 只基于实际导入的历史记录；趋势标签不是未来销量保证。
 */
const dateKey = value => {
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? null : d.getFullYear()+"-"+String(d.getMonth()+1).padStart(2,"0")+"-"+String(d.getDate()).padStart(2,"0");
};
const finite = v => v !== null && v !== undefined && v !== "" && Number.isFinite(Number(v));
const val = v => finite(v) ? Number(v) : 0;
const avg = xs => xs.length ? xs.reduce((a,b)=>a+b,0)/xs.length : null;
const growth = (current, previous) => {
  if (previous === 0) return current > 0 ? null : 0;
  return (current-previous)/Math.abs(previous);
};
const hourKey = value => String(new Date(value).getHours()).padStart(2,"0")+":00";

export function analyzeTrends(records, {platform="all", category="all", recentPeriods=7}={}) {
  const valid = records.filter(r =>
    r && r.platform && r.productId && r.title && dateKey(r.observedAt) &&
    (platform==="all" || r.platform===platform) &&
    (category==="all" || (r.category || "未分类")===category)
  );
  const products = new Map();
  for (const row of valid) {
    const key = [row.platform,row.category||"未分类",row.productId].join("::");
    if (!products.has(key)) products.set(key,[]);
    products.get(key).push(row);
  }
  const trends=[], slotPreferences=[];
  for (const [key, rows] of products) {
    const daily = new Map();
    const hours = new Map();
    for (const row of rows) {
      const day=dateKey(row.observedAt);
      if (!daily.has(day)) daily.set(day,{units:0,orders:0,views:0,clicks:0,hasUnits:false});
      const d=daily.get(day);
      if (finite(row.units)) { d.units+=val(row.units); d.hasUnits=true; }
      d.orders+=val(row.orders); d.views+=val(row.views); d.clicks+=val(row.clicks);
      const hour=hourKey(row.observedAt);
      if (!hours.has(hour)) hours.set(hour,new Map());
      const byDay=hours.get(hour);
      if (!byDay.has(day)) byDay.set(day,0);
      byDay.set(day,byDay.get(day)+val(row.units));
    }
    const days=[...daily.keys()].sort();
    const usable=days.filter(d=>daily.get(d).hasUnits);
    const [platformName,cat,productId]=key.split("::");
    const title=rows[0].title;
    if (usable.length>=Math.max(4,recentPeriods+2)) {
      const recent=usable.slice(-recentPeriods);
      const previous=usable.slice(-recentPeriods*2,-recentPeriods);
      if (previous.length>=Math.max(3,Math.ceil(recentPeriods/2))) {
        const recentAvg=avg(recent.map(d=>daily.get(d).units));
        const previousAvg=avg(previous.map(d=>daily.get(d).units));
        const g=growth(recentAvg,previousAvg);
        const recentOrders=recent.reduce((s,d)=>s+daily.get(d).orders,0);
        const prevOrders=previous.reduce((s,d)=>s+daily.get(d).orders,0);
        const orderGrowth=growth(recentOrders,prevOrders);
        const sampleConfidence=Math.min(100,Math.round(usable.length/ (recentPeriods*2) * 70));
        let signal="稳定观察";
        if (g!==null && g>=0.3 && (orderGrowth===null || orderGrowth>=0.1)) signal="快速升温";
        else if (g!==null && g>=0.1) signal="温和增长";
        else if (g!==null && g<=-0.2) signal="需求回落";
        trends.push({platform:platformName,category:cat,productId,title,daysObserved:usable.length,recentDays:recent.length,previousDays:previous.length,recentUnitsPerDay:recentAvg,previousUnitsPerDay:previousAvg,unitGrowth:g,orderGrowth,confidence:sampleConfidence,signal});
      }
    }
    for (const [hour, byDay] of hours) {
      const samples=[...byDay.values()];
      if (samples.length>=3) slotPreferences.push({
        platform:platformName,category:cat,productId,title,hour,
        avgUnitsPerDay:avg(samples),sampleDays:samples.length,
        confidence:Math.min(100,Math.round(samples.length/7*100))
      });
    }
  }
  trends.sort((a,b)=>(b.unitGrowth??-Infinity)-(a.unitGrowth??-Infinity));
  slotPreferences.sort((a,b)=>b.avgUnitsPerDay-a.avgUnitsPerDay);
  return {
    trends,
    slotPreferences,
    summary:{productsAnalyzed:products.size,trendEligible:trends.length,slotCandidates:slotPreferences.length},
    note:"趋势比较最近一组有效观测日与前一组有效观测日；缺失日期不自动当作零销量。时段偏好只表示历史记录中的相对表现，不构成未来销量预测。"
  };
}
