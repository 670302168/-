from pathlib import Path
from flask import Blueprint,current_app,jsonify,request
browser_api=Blueprint("browser_api",__name__)
SELLER_URLS={"pdd":"https://mms.pinduoduo.com/","taobao":"https://sell.taobao.com/","douyin":"https://fxg.jinritemai.com/","1688":"https://work.1688.com/","jd":"https://shop.jd.com/","kuaishou":"https://s.kwaixiaodian.com/","ozon":"https://seller.ozon.ru/"}
_contexts={}
@browser_api.post("/api/browser/open")
def open_seller_browser():
 d=request.get_json(silent=True) or {}; platform=str(d.get("platform","")).lower(); url=SELLER_URLS.get(platform)
 if not url:return jsonify(error="暂不支持该平台"),400
 if platform in _contexts:
  try:
   context,page,driver=_contexts[platform]
   if not page.is_closed():
    page.goto(url,wait_until="domcontentloaded",timeout=30000)
    return jsonify(ok=True,message="已在独立浏览器中打开店铺后台，请自行登录并完成验证。")
  except Exception:_contexts.pop(platform,None)
 try:
  from playwright.sync_api import sync_playwright
  driver=sync_playwright().start()
  profile=Path(current_app.config["DATABASE"]).resolve().parent/"browser_profiles"/platform; profile.mkdir(parents=True,exist_ok=True)
  context=driver.chromium.launch_persistent_context(str(profile),headless=False,accept_downloads=True,args=["--disable-extensions"])
  page=context.pages[0] if context.pages else context.new_page()
  page.goto(url,wait_until="domcontentloaded",timeout=45000); _contexts[platform]=(context,page,driver)
  return jsonify(ok=True,message="独立浏览器已打开。请本人登录；不要向工作台提供密码或验证码，登录后保持窗口开启。")
 except ImportError:return jsonify(error="未安装 Playwright。请运行 pip install playwright，然后运行 playwright install chromium。"),501
 except Exception as e:return jsonify(error=f"浏览器启动失败：{type(e).__name__}: {e}"),500
