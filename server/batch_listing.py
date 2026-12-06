from __future__ import annotations
import json, sqlite3
from datetime import datetime
from flask import Blueprint, current_app, jsonify, request
batch_api=Blueprint("batch_api",__name__)
def db():
 c=sqlite3.connect(current_app.config["DATABASE"]); c.row_factory=sqlite3.Row; c.execute("PRAGMA foreign_keys=ON"); return c
def now(): return datetime.now().astimezone().isoformat(timespec="seconds")
def install_batch_listing(conn):
 conn.executescript("""
 CREATE TABLE IF NOT EXISTS listing_batches(id INTEGER PRIMARY KEY AUTOINCREMENT,store_id INTEGER NOT NULL REFERENCES stores(id),name TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'draft',total INTEGER NOT NULL,created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS listing_batch_items(id INTEGER PRIMARY KEY AUTOINCREMENT,batch_id INTEGER NOT NULL REFERENCES listing_batches(id) ON DELETE CASCADE,source_sku TEXT NOT NULL DEFAULT '',title TEXT NOT NULL,description TEXT NOT NULL DEFAULT '',category TEXT NOT NULL DEFAULT '',image_urls_json TEXT NOT NULL DEFAULT '[]',variants_json TEXT NOT NULL DEFAULT '[]',price REAL,stock INTEGER,freight_template TEXT NOT NULL DEFAULT '',brand TEXT NOT NULL DEFAULT '',attributes_json TEXT NOT NULL DEFAULT '{}',status TEXT NOT NULL DEFAULT 'draft',error TEXT NOT NULL DEFAULT '',created_at TEXT NOT NULL);
 CREATE INDEX IF NOT EXISTS idx_batch_items ON listing_batch_items(batch_id,status);
 """)
@batch_api.post("/api/listing-batches")
def create_batch():
 d=request.get_json(silent=True) or {}; sid=d.get("storeId"); products=d.get("products"); name=str(d.get("name","批量上货任务")).strip()[:160]
 if not isinstance(sid,int) or not isinstance(products,list) or not products: return jsonify(error="请选择店铺并提供商品列表"),400
 if len(products)>500: return jsonify(error="单批最多 500 个商品，请拆分任务"),413
 prepared=[]
 for i,p in enumerate(products,1):
  if not isinstance(p,dict): return jsonify(error=f"第 {i} 行商品格式错误"),400
  title=str(p.get("title","")).strip(); price=p.get("price"); stock=p.get("stock"); images=p.get("imageUrls",[]); variants=p.get("variants",[])
  if not title: return jsonify(error=f"第 {i} 行缺少商品标题"),400
  if price is not None and (isinstance(price,bool) or not isinstance(price,(int,float)) or price<0): return jsonify(error=f"第 {i} 行价格无效"),400
  if stock is not None and (isinstance(stock,bool) or not isinstance(stock,int) or stock<0): return jsonify(error=f"第 {i} 行库存无效"),400
  if not isinstance(images,list) or not all(isinstance(x,str) for x in images): return jsonify(error=f"第 {i} 行图片地址格式错误"),400
  if not isinstance(variants,list) or not all(isinstance(x,dict) for x in variants): return jsonify(error=f"第 {i} 行 SKU 规格格式错误"),400
  prepared.append((str(p.get("sourceSku",""))[:160],title[:300],str(p.get("description",""))[:20000],str(p.get("category",""))[:160],json.dumps(images[:30],ensure_ascii=False),json.dumps(variants[:100],ensure_ascii=False),price,stock,str(p.get("freightTemplate",""))[:160],str(p.get("brand",""))[:160],json.dumps(p.get("attributes",{}) if isinstance(p.get("attributes",{}),dict) else {},ensure_ascii=False)))
 stamp=now()
 with db() as c:
  if not c.execute("SELECT id FROM stores WHERE id=?",(sid,)).fetchone(): return jsonify(error="店铺档案不存在"),404
  cur=c.execute("INSERT INTO listing_batches(store_id,name,total,status,created_at,updated_at) VALUES(?,?,?,'draft',?,?)",(sid,name,len(prepared),stamp,stamp)); bid=cur.lastrowid
  c.executemany("INSERT INTO listing_batch_items(batch_id,source_sku,title,description,category,image_urls_json,variants_json,price,stock,freight_template,brand,attributes_json,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",[(bid,*x,stamp) for x in prepared])
 return jsonify(ok=True,batchId=bid,total=len(prepared),status="draft"),201
@batch_api.get("/api/listing-batches")
def list_batches():
 with db() as c: rows=c.execute("""SELECT b.*,s.platform,s.store_name,SUM(CASE WHEN i.status='draft' THEN 1 ELSE 0 END) draft_count,SUM(CASE WHEN i.status='saved' THEN 1 ELSE 0 END) saved_count,SUM(CASE WHEN i.status='error' THEN 1 ELSE 0 END) error_count FROM listing_batches b JOIN stores s ON s.id=b.store_id LEFT JOIN listing_batch_items i ON i.batch_id=b.id GROUP BY b.id ORDER BY b.id DESC LIMIT 100""").fetchall()
 return jsonify(batches=[dict(x) for x in rows])
@batch_api.get("/api/listing-batches/<int:bid>")
def get_batch(bid):
 with db() as c:
  b=c.execute("SELECT * FROM listing_batches WHERE id=?",(bid,)).fetchone()
  if not b:return jsonify(error="批量任务不存在"),404
  rows=c.execute("SELECT * FROM listing_batch_items WHERE batch_id=? ORDER BY id",(bid,)).fetchall()
 out=[]
 for r in rows:
  x=dict(r)
  for k,t in (("image_urls_json","imageUrls"),("variants_json","variants"),("attributes_json","attributes")): x[t]=json.loads(x.pop(k))
  out.append(x)
 return jsonify(batch=dict(b),items=out)
@batch_api.post("/api/listing-batches/<int:bid>/approve")
def approve_batch(bid):
 stamp=now()
 with db() as c:
  b=c.execute("SELECT status FROM listing_batches WHERE id=?",(bid,)).fetchone()
  if not b:return jsonify(error="批量任务不存在"),404
  if b["status"] not in ("draft","review"):return jsonify(error="当前任务状态不可审批"),409
  c.execute("UPDATE listing_batches SET status='approved',updated_at=? WHERE id=?",(stamp,bid))
 return jsonify(ok=True,status="approved",message="资料已审批；尚未向平台提交")
@batch_api.post("/api/listing-batches/<int:bid>/items/<int:iid>/status")
def item_status(bid,iid):
 d=request.get_json(silent=True) or {}; status=d.get("status")
 if status not in ("draft","saved","error"):return jsonify(error="状态值无效"),400
 with db() as c:
  cur=c.execute("UPDATE listing_batch_items SET status=?,error=? WHERE id=? AND batch_id=?",(status,str(d.get("error",""))[:1000],iid,bid))
  if not cur.rowcount:return jsonify(error="商品任务不存在"),404
  c.execute("UPDATE listing_batches SET updated_at=? WHERE id=?",(now(),bid))
 return jsonify(ok=True)
