"""RSS 2.0 and Atom feed scraper using Python standard library XML parsing."""

from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from typing import Any

import requests

from src.parser import ScrapeError, compute_post_id, unwrap_facebook_url

_HREF_RE = re.compile(r'href=["\']([^"\']+)["\']', re.IGNORECASE)
_TAG_RE = re.compile(r"<[^>]+>")


def _strip_html(raw_html: str) -> tuple[str, list[str]]:
    """Extract href URLs from HTML and convert markup to clean plain text."""
    if not raw_html:
        return "", []
    links = [unwrap_facebook_url(html.unescape(u)) for u in _HREF_RE.findall(raw_html)]
    with_newlines = re.sub(r"<(?:br\s*/?|/p|/div|/li)>", "\n", raw_html, flags=re.IGNORECASE)
    stripped = _TAG_RE.sub("", with_newlines)
    text = html.unescape(stripped)
    cleaned_lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return "\n".join(cleaned_lines), [u for u in links if u]


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _child_text(parent: ET.Element, *names: str) -> str:
    target = set(names)
    for child in parent:
        if _local_name(child.tag) in target and child.text:
            return child.text.strip()
    return ""


def _atom_link(entry: ET.Element) -> str:
    fallback = ""
    for child in entry:
        if _local_name(child.tag) == "link":
            href = (child.attrib.get("href") or "").strip()
            rel = (child.attrib.get("rel") or "alternate").strip()
            if href and rel == "alternate":
                return href
            if href and not fallback:
                fallback = href
    return fallback or _child_text(entry, "id")


def scrape_rss_feed(page_cfg: dict[str, Any], scraper_cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Fetch and parse RSS 2.0 or Atom feed entries into normalized post dicts."""
    page_id = page_cfg["id"]
    page_name = page_cfg["name"]
    url = page_cfg["url"]
    max_posts = int(scraper_cfg.get("max_posts_per_page", 8))
    timeout_sec = max(5.0, int(scraper_cfg.get("timeout_ms", 45000)) / 1000.0)

    try:
        resp = requests.get(
            url,
            timeout=timeout_sec,
            headers={"User-Agent": "DRL-Notifier/1.0"},
        )
        resp.raise_for_status()
    except requests.RequestException as exc:
        raise ScrapeError(f"Failed to fetch RSS feed '{url}': {exc}") from exc

    try:
        root = ET.fromstring(resp.content)
    except ET.ParseError as exc:
        raise ScrapeError(f"Invalid XML in RSS feed '{url}': {exc}") from exc

    root_name = _local_name(root.tag).lower()
    posts: list[dict[str, Any]] = []

    if root_name == "rss" or root.find("./channel") is not None:
        items = root.findall("./channel/item")
        for item in items[:max_posts]:
            title = html.unescape(_child_text(item, "title"))
            link = _child_text(item, "link", "guid")
            desc_raw = _child_text(item, "encoded", "description")
            body, html_links = _strip_html(desc_raw)
            text = "\n".join(part for part in (title, body) if part).strip()
            if not text:
                continue
            permalink = unwrap_facebook_url(link)
            posts.append(
                {
                    "id": compute_post_id(page_id, permalink or None, text),
                    "page_id": page_id,
                    "page_name": page_name,
                    "text": text,
                    "permalink": permalink,
                    "links": html_links,
                }
            )
    elif root_name == "feed":
        entries = [el for el in root if _local_name(el.tag) == "entry"]
        for entry in entries[:max_posts]:
            title = html.unescape(_child_text(entry, "title"))
            link = _atom_link(entry)
            desc_raw = _child_text(entry, "content", "summary")
            body, html_links = _strip_html(desc_raw)
            text = "\n".join(part for part in (title, body) if part).strip()
            if not text:
                continue
            permalink = unwrap_facebook_url(link)
            posts.append(
                {
                    "id": compute_post_id(page_id, permalink or None, text),
                    "page_id": page_id,
                    "page_name": page_name,
                    "text": text,
                    "permalink": permalink,
                    "links": html_links,
                }
            )
    else:
        raise ScrapeError(f"Unsupported feed root element '<{root.tag}>' from '{url}'.")

    return posts
