"""Headless Chromium scraper for public Facebook pages using Playwright."""

from __future__ import annotations

from typing import Any

from src.parser import (
    ScrapeError,
    compute_post_id,
    normalize_post_url,
    unwrap_facebook_url,
)

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)


def _sanitize_cookies(raw_cookies: Any) -> list[dict[str, Any]]:
    """Normalize exported browser cookies into Playwright-compatible cookie dicts."""
    if not isinstance(raw_cookies, list):
        raise ScrapeError("FB_COOKIES_JSON must be a JSON array of cookie objects.")

    same_site_map = {
        "strict": "Strict",
        "lax": "Lax",
        "none": "None",
        "no_restriction": "None",
        "unspecified": "Lax",
    }

    cleaned: list[dict[str, Any]] = []
    for item in raw_cookies:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        value = item.get("value")
        domain = item.get("domain")
        if not name or value is None or not domain:
            continue

        cookie: dict[str, Any] = {
            "name": str(name),
            "value": str(value),
            "domain": str(domain),
            "path": str(item.get("path") or "/"),
            "httpOnly": bool(item.get("httpOnly", False)),
            "secure": bool(item.get("secure", True)),
        }

        raw_same_site = str(item.get("sameSite") or "Lax").strip().lower()
        cookie["sameSite"] = same_site_map.get(raw_same_site, "Lax")

        exp = item.get("expires", item.get("expirationDate"))
        if isinstance(exp, (int, float)) and exp > 0:
            cookie["expires"] = float(exp)

        cleaned.append(cookie)
    return cleaned


def _dismiss_login_overlay(page: Any) -> None:
    """Best-effort dismissal of Facebook's guest login popup."""
    try:
        page.keyboard.press("Escape")
    except Exception:
        pass

    for selector in ('[aria-label="Close"]', '[aria-label="Đóng"]'):
        try:
            locator = page.locator(selector).first
            if locator.is_visible(timeout=1200):
                locator.click(timeout=1500)
                break
        except Exception:
            continue


def _expand_see_more_buttons(page: Any, max_clicks: int = 8) -> None:
    """Click 'Xem thêm' / 'See more' buttons inside rendered posts."""
    js_click_more = """
    (maxClicks) => {
        const articles = Array.from(document.querySelectorAll('[role="article"]'))
            .filter(el => !el.parentElement || !el.parentElement.closest('[role="article"]'));
        let clicks = 0;
        for (const art of articles) {
            const buttons = art.querySelectorAll('[role="button"], div[tabindex="0"]');
            for (const btn of buttons) {
                const label = (btn.innerText || "").trim();
                if (label === "Xem thêm" || label === "See more") {
                    btn.click();
                    clicks += 1;
                    if (clicks >= maxClicks) return clicks;
                }
            }
        }
        return clicks;
    }
    """
    try:
        page.evaluate(js_click_more, max_clicks)
        page.wait_for_timeout(800)
    except Exception:
        pass


def _extract_articles(page: Any) -> tuple[list[dict[str, Any]], bool]:
    """Extract top-level post text, links, and permalinks from the page DOM."""
    js_extract = """
    () => {
        const urlLower = window.location.href.toLowerCase();
        const bodyText = (document.body && document.body.innerText) ? document.body.innerText : "";
        const isLoginWall = urlLower.includes("/login")
            || urlLower.includes("/checkpoint")
            || (bodyText.includes("Đăng nhập") && bodyText.includes("Tạo tài khoản mới") && document.querySelectorAll('[role="article"]').length === 0);

        const articles = Array.from(document.querySelectorAll('[role="article"]'))
            .filter(el => !el.parentElement || !el.parentElement.closest('[role="article"]'));

        const results = [];
        for (const art of articles) {
            const text = (art.innerText || "").trim();
            const anchors = Array.from(art.querySelectorAll('a[href]'));
            const links = [];
            let permalink = "";

            for (const a of anchors) {
                const rawHref = a.getAttribute("href") || "";
                if (!rawHref || rawHref.startsWith("#")) continue;
                let absUrl = "";
                try {
                    absUrl = new URL(rawHref, "https://www.facebook.com").href;
                } catch {
                    continue;
                }
                links.push(absUrl);

                if (!permalink) {
                    const isPostLink = /\\/posts\\/|story_fbid=|\\/permalink\\/|\\/videos\\/|\\/photo\\/?\\?fbid=|pfbid[A-Za-z0-9]+/.test(absUrl);
                    if (isPostLink) {
                        permalink = absUrl;
                    }
                }
            }

            results.push({ text, links, permalink });
        }
        return { results, isLoginWall };
    }
    """
    payload = page.evaluate(js_extract)
    return payload.get("results", []), bool(payload.get("isLoginWall", False))


def scrape_facebook_page(
    page_cfg: dict[str, Any],
    scraper_cfg: dict[str, Any],
    cookies_json: str | None = None,
) -> list[dict[str, Any]]:
    """Scrape recent posts from a public Facebook page using headless Chromium."""
    import json
    from playwright.sync_api import sync_playwright

    page_id = page_cfg["id"]
    page_name = page_cfg["name"]
    url = page_cfg["url"]
    max_posts = int(scraper_cfg.get("max_posts_per_page", 8))
    scroll_steps = int(scraper_cfg.get("scroll_steps", 3))
    timeout_ms = int(scraper_cfg.get("timeout_ms", 45000))

    parsed_cookies: list[dict[str, Any]] = []
    if cookies_json:
        try:
            parsed_cookies = _sanitize_cookies(json.loads(cookies_json))
        except json.JSONDecodeError as exc:
            raise ScrapeError(f"Invalid FB_COOKIES_JSON format: {exc}") from exc

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox"],
        )
        try:
            context = browser.new_context(
                locale="vi-VN",
                timezone_id="Asia/Ho_Chi_Minh",
                viewport={"width": 1280, "height": 900},
                user_agent=_USER_AGENT,
            )
            if parsed_cookies:
                context.add_cookies(parsed_cookies)

            page = context.new_page()
            page.set_default_timeout(timeout_ms)
            page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            page.wait_for_timeout(2500)
            _dismiss_login_overlay(page)

            for _ in range(scroll_steps):
                page.evaluate("window.scrollBy(0, 1200)")
                page.wait_for_timeout(1500)
                _dismiss_login_overlay(page)

            _expand_see_more_buttons(page)
            raw_articles, is_login_wall = _extract_articles(page)
        finally:
            browser.close()

    posts: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for art in raw_articles:
        text = (art.get("text") or "").strip()
        raw_links = art.get("links") or []
        unwrapped_links = [
            u for u in (unwrap_facebook_url(link) for link in raw_links) if u
        ]
        if len(text) < 25 and not unwrapped_links:
            continue

        raw_permalink = art.get("permalink") or ""
        permalink = normalize_post_url(raw_permalink) if raw_permalink else ""
        post_id = compute_post_id(page_id, permalink or None, text)

        if post_id in seen_ids:
            continue
        seen_ids.add(post_id)

        posts.append(
            {
                "id": post_id,
                "page_id": page_id,
                "page_name": page_name,
                "text": text,
                "permalink": permalink,
                "links": unwrapped_links,
            }
        )
        if len(posts) >= max_posts:
            break

    if not posts:
        reason = (
            "Facebook blocked access with a login/checkpoint wall (consider adding FB_COOKIES_JSON from a secondary account)."
            if is_login_wall
            else "No posts could be extracted from Facebook page DOM (layout may have changed or page timed out)."
        )
        raise ScrapeError(reason)

    return posts
