/**
 * 通用 CSV 导入：支持 UTF-8 BOM、双引号转义。
 * 用户需先把平台导出字段映射到本项目统一字段名。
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
  if (cell.length || row.length) { row.push(cell.replace(/\r$/,"")); rows.push(row); }
  if (!rows.length) return [];
  const headers=rows.shift().map(x=>x.trim());
  return rows.filter(r=>r.some(v=>v.trim()!=="")).map(r=>
    Object.fromEntries(headers.map((h,i)=>[h,(r[i] ?? "").trim()]))
  );
}

const numeric = ["views","clicks","orders","units","revenue","price","cost","shipping","fees","refundRate","competitorCount"];
export function normalizeRows(rows, platformOverride="") {
  return rows.map(row=>{
    const out={...row};
    if (platformOverride) out.platform=platformOverride;
    for (const key of numeric) if (out[key] !== undefined && out[key] !== "") out[key]=Number(out[key]);
    return out;
  });
}
