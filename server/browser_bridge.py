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
