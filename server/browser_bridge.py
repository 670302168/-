from __future__ import annotations

from pathlib import Path
from urllib.parse import urlsplit

from flask import Blueprint, current_app, jsonify, request

browser_api = Blueprint("browser_api", __name__)

SELLER_URLS = {
    "pdd": "https://mms.pinduoduo.com/",
    "taobao": "https://sell.taobao.com/",
    "douyin": "https://fxg.jinritemai.com/",
    "1688": "https://work.1688.com/",
    "jd": "https://shop.jd.com/",
    "kuaishou": "https://s.kwaixiaodian.com/",
    "ozon": "https://seller.ozon.ru/",
}

# Keep only one visible seller browser alive at a time. Separate persistent
# profiles retain each platform's own login session when the browser is closed.
_active: dict = {"platform": None, "context": None, "page": None, "driver": None, "errors": []}


def _close_active() -> None:
    context, driver = _active.get("context"), _active.get("driver")
    _active.update(platform=None, context=None, page=None, driver=None, errors=[])
    if context:
        try:
            context.close()
        except Exception:
            pass
    if driver:
        try:
            driver.stop()
        except Exception:
            pass


def _record_error(message: str) -> None:
    errors = _active.setdefault("errors", [])
    errors.append(str(message)[:500])
    del errors[:-20]


@browser_api.post("/api/browser/open")
def open_seller_browser():
    data = request.get_json(silent=True) or {}
    platform = str(data.get("platform", "")).lower()
    url = SELLER_URLS.get(platform)
    if not url:
        return jsonify(error="暂不支持该平台"), 400

    if _active.get("platform") == platform and _active.get("context"):
        try:
            page = _active["page"]
            if page is None or page.is_closed():
                page = _active["context"].new_page()
                _active["page"] = page
                page.goto(url, wait_until="domcontentloaded", timeout=30000)
            # Do not reload an already-open seller page: reloading can invalidate
            # a live challenge/session and force the user through verification again.
            return jsonify(ok=True, message="已复用现有店铺浏览器，没有刷新当前页面。")
        except Exception:
            _close_active()

    # Avoid leaving several Chromium processes consuming memory/CPU.
    _close_active()
    driver = None
    try:
        from playwright.sync_api import sync_playwright

        driver = sync_playwright().start()
        profile = (
            Path(current_app.config["DATABASE"]).resolve().parent
            / "browser_profiles" / platform
        )
        profile.mkdir(parents=True, exist_ok=True)
        context = driver.chromium.launch_persistent_context(
            str(profile),
            headless=False,
            accept_downloads=True,
            viewport={"width": 1365, "height": 900},
            args=[
                "--disable-background-networking",
                "--disable-component-update",
                "--disable-sync",
                "--no-first-run",
                "--disable-default-apps",
            ],
        )
        page = context.pages[0] if context.pages else context.new_page()
        _active.update(platform=platform, context=context, page=page, driver=driver, errors=[])
        page.on("pageerror", lambda exc: _record_error(f"页面脚本错误：{exc}"))
        page.on(
            "requestfailed",
            lambda req: _record_error(
                f"请求失败：{urlsplit(req.url).netloc}{urlsplit(req.url).path}（{req.failure or '网络错误'}）"
            ),
        )
        page.goto(url, wait_until="domcontentloaded", timeout=45000)
        return jsonify(
            ok=True,
            message="独立店铺浏览器已启动。请本人登录并完成平台验证；验证码不会由工作台代点。",
        )
    except ImportError:
        if driver:
            try:
                driver.stop()
            except Exception:
                pass
        return jsonify(error="未安装 Playwright。请运行 pip install -r requirements.txt，然后运行 playwright install chromium。"), 501
    except Exception as exc:
        if driver:
            try:
                driver.stop()
            except Exception:
                pass
        _active.update(platform=None, context=None, page=None, driver=None, errors=[])
        return jsonify(error=f"浏览器启动失败：{type(exc).__name__}: {exc}"), 500


@browser_api.get("/api/browser/capture")
def capture_visible_products():
    """Preview product-like links and text visible in the current seller page."""
    page = _active.get("page")
    platform = _active.get("platform")
    if not page or page.is_closed():
        return jsonify(error="店铺浏览器尚未打开，请先打开并登录平台"), 409
    try:
        extracted = page.evaluate("""() => {
          const visible = el => {
            const r = el.getBoundingClientRect(), s = getComputedStyle(el);
            return r.width > 0 && r.height > 0 && s.display !== 'none' &&
              s.visibility !== 'hidden' && Number(s.opacity || 1) > 0;
          };
          const clean = s => (s || '').replace(/\\s+/g, ' ').trim();
          const anchors = [...document.querySelectorAll('a[href]')].filter(a =>
            visible(a) && clean(a.innerText).length >= 4 &&
            !/^javascript:/i.test(a.href) && /^https?:/i.test(a.href));
          const seen = new Set(), out = [];
          for (const a of anchors) {
            const title = clean(a.innerText).slice(0, 240);
            if (!title || seen.has(a.href)) continue;
            let card = a;
            for (let n = 0; n < 5 && card.parentElement; n++) {
              const t = clean(card.innerText);
              if (t.length >= 12 && t.length <= 1800 &&
                  /(￥|¥|\\d+(?:\\.\\d{1,2})?元|已售|销量|评价|人付款)/.test(t)) break;
              card = card.parentElement;
            }
            const text = clean(card.innerText).slice(0, 1800);
            const priceText = (text.match(/[￥¥]\\s*\\d+(?:,\\d{3})*(?:\\.\\d{1,2})?|\\d+(?:\\.\\d{1,2})?元/) || [])[0] || '';
            const sales = (text.match(/(?:已售|销量|付款人数|人付款)\\s*[:：]?\\s*[\\d.,万千+]+[^\\s，,；;]*/i) || [])[0] || '';
            seen.add(a.href);
            out.push({title, url:a.href, priceText, displayedSales:sales});
            if (out.length >= 100) break;
          }
          if (!out.length) {
            const title = clean(document.title);
            const body = clean(document.body?.innerText).slice(0, 2500);
            if (title && body) {
              const priceText = (body.match(/[￥¥]\\s*\\d+(?:,\\d{3})*(?:\\.\\d{1,2})?|\\d+(?:\\.\\d{1,2})?元/) || [])[0] || '';
              const sales = (body.match(/(?:已售|销量|付款人数|人付款)\\s*[:：]?\\s*[\\d.,万千+]+[^\\s，,；;]*/i) || [])[0] || '';
              out.push({title, url:location.href, priceText, displayedSales:sales});
            }
          }
          return {url:location.href, title:document.title, items:out};
        }""")
        from datetime import datetime
        import re
        stamp = datetime.now().astimezone().isoformat(timespec="seconds")
        records = []
        for item in extracted.get("items", []):
            price = None
            match = re.search(r"([0-9][0-9,]*(?:\.[0-9]{1,2})?)", item.get("priceText", ""))
            if match:
                try:
                    price = float(match.group(1).replace(",", ""))
                except ValueError:
                    pass
            records.append({
                "platform": platform, "keyword": "", "category": "", "productId": "",
                "title": item.get("title", "")[:240], "sellerName": "", "price": price,
                "displayedSales": item.get("displayedSales", "")[:100], "reviewCount": None,
                "observedAt": stamp, "productUrl": item.get("url", ""),
                "source": "工作台浏览器可见页面提取（待人工核对）",
            })
        return jsonify(ok=True, platform=platform, pageUrl=extracted.get("url", ""),
                       pageTitle=extracted.get("title", ""), count=len(records), records=records,
                       note="仅提取当前页面可见文字和链接；字段可能缺失或误判，保存前请人工核对。不会读取 Cookie、密码或隐藏接口。")
    except Exception as exc:
        _record_error(f"页面采集失败：{type(exc).__name__}: {exc}")
        return jsonify(error=f"页面采集失败：{type(exc).__name__}: {exc}"), 500


@browser_api.get("/api/browser/status")
def browser_status():
    page = _active.get("page")
    info = {
        "active": bool(_active.get("context")),
        "platform": _active.get("platform"),
        "errors": list(_active.get("errors", [])),
    }
    if page:
        try:
            info.update(url=page.url, title=page.title(), readyState=page.evaluate("document.readyState"))
        except Exception as exc:
            info["inspectionError"] = type(exc).__name__
    return jsonify(**info)


@browser_api.post("/api/browser/close")
def close_seller_browser():
    was_open = bool(_active.get("context"))
    _close_active()
    return jsonify(ok=True, message="店铺浏览器已关闭，独立登录资料已保留。" if was_open else "当前没有运行中的店铺浏览器。")
