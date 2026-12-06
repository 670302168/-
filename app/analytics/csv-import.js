/**
 * CSV 解析与平台报表字段归一化。
 * 保留原始字段，同时生成统一字段；不猜测无法确认的统计口径。
 */
export function parseCSV(text) {
  const input = text.replace(/^\uFEFF/,"");
  const rows=[]; let row=[], cell="", quoted=false;
  for (let i=0;i<input.length;i++) {
    const c=input[i], next=input[i+1];
    if (quoted) {
      if (c === '"' && next === '"') { cell+='"'; i++; }
      else if (c === '"') quoted=false;
      else cell+=c;
    } else if (c === '"') quoted=true;
    else if (c === ",") { row.push(cell); cell=""; }
    else if (c === "\n") { row.push(cell.replace(/\r$/,"")); rows.push(row); row=[]; cell=""; }
    else cell+=c;
  }
  if (quoted) throw new Error("CSV 存在未闭合的双引号");
  if (cell.length || row.length) { row.push(cell.replace(/\r$/,"")); rows.push(row); }
  if (!rows.length) return [];
  const headers=rows.shift().map(x=>x.trim());
  if (headers.some(x=>!x)) throw new Error("CSV 表头存在空字段");
  return rows.filter(r=>r.some(v=>v.trim()!=="")).map(r=>
    Object.fromEntries(headers.map((h,i)=>[h,(r[i] ?? "").trim()]))
  );
}

const aliases = {
  platform:["platform","平台","店铺平台","渠道"],
  productId:["productId","商品ID","商品id","商品编号","宝贝ID","货品ID","商品编码","item_id","itemId","商品链接ID"],
  title:["title","商品标题","商品名称","宝贝标题","产品名称","名称"],
  observedAt:["observedAt","统计时间","日期","时间","数据日期","创建时间","支付日期","小时"],
  category:["category","类目","商品类目","一级类目","分类"],
  views:["views","曝光量","展现量","浏览量","访客数","商品访客数","商品浏览量","展现"],
  clicks:["clicks","点击量","商品点击量","点击人数"],
  orders:["orders","订单数","支付订单数","成交订单数","下单数","支付买家数"],
  units:["units","销量","成交件数","支付件数","商品销量","销售数量"],
  revenue:["revenue","成交金额","支付金额","销售额","实收金额","GMV"],
  price:["price","售价","商品价格","成交均价","客单价"],
  cost:["cost","采购成本","供货价","成本价","拿货价"],
  shipping:["shipping","运费","物流成本","单件运费"],
  fees:["fees","平台费用","佣金","手续费","单件费用"],
  refundRate:["refundRate","退款率","退款比例","售后退款率"],
  competitorCount:["competitorCount","竞品数","竞争商品数","同类商品数"],
  currency:["currency","币种","货币"],
  source:["source","数据来源","来源"]
};
const numeric = ["views","clicks","orders","units","revenue","price","cost","shipping","fees","refundRate","competitorCount"];
const keyIndex = row => new Map(Object.keys(row).map(k=>[k.toLowerCase().replace(/[\s_\-]/g,""),k]));
function parseNumber(value, field) {
  if (value === undefined || value === null || value === "") return value;
  const cleaned=String(value).replace(/[￥¥$,，\s]/g,"").replace(/%$/,"");
  if (cleaned==="") return "";
  const result=Number(cleaned);
  if (!Number.isFinite(result)) throw new Error("字段 "+field+" 包含非数字内容："+value);
  return result;
}
export function normalizeRows(rows, platformOverride="") {
  return rows.map((row,index)=>{
    const out={...row};
    const indexMap=keyIndex(row);
    for (const [field,names] of Object.entries(aliases)) {
      if (field==="platform" && platformOverride) { out.platform=platformOverride; continue; }
      if (out[field] !== undefined && out[field] !== "") continue;
      for (const alias of names) {
        const original=indexMap.get(alias.toLowerCase().replace(/[\s_\-]/g,""));
        if (original !== undefined && row[original] !== "") { out[field]=row[original]; break; }
      }
    }
    for (const key of numeric) {
      try { if (out[key] !== undefined && out[key] !== "") out[key]=parseNumber(out[key],key); }
      catch(error){ throw new Error("第 "+(index+2)+" 行："+error.message); }
    }
    if (out.refundRate !== undefined && out.refundRate !== "" && out.refundRate>1 && out.refundRate<=100) out.refundRate=out.refundRate/100;
    if (out.observedAt && /^\d{4}-\d{2}-\d{2}$/.test(out.observedAt)) out.observedAt += "T12:00:00";
    if (out.source === undefined || out.source === "") out.source="用户导入 CSV";
    return out;
  });
}
export const FIELD_ALIASES = aliases;
