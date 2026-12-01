"""Telegram Bot API message formatting and delivery."""

from __future__ import annotations

import html
from typing import Any

import requests

_MAX_MESSAGE_LEN = 3800


def _esc(value: str) -> str:
    return html.escape(value or "", quote=False)


def _trim_text(text: str, limit: int) -> str:
    collapsed = "\n".join(ln.strip() for ln in (text or "").splitlines() if ln.strip())
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[: limit - 3].rstrip() + "..."


def format_drl_message(post: dict[str, Any], details: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    """Format an HTML Telegram message and inline keyboard buttons for a matched DRL post."""
    page_name = _esc(post.get("page_name") or post.get("page_id") or "Fanpage")
    title = _esc(details.get("title") or "Hoạt động ĐRL mới")
    sections = details.get("drl_sections") or []
    reg_links = details.get("registration_links") or []
    reg_items = details.get("registration_link_items") or [
        {"label": "", "url": url} for url in reg_links
    ]
    permalink = (post.get("permalink") or "").strip()

    lines: list[str] = [
        f"🔔 <b>BÀI ĐRL MỚI — {page_name}</b>",
        "",
        f"<b>{title}</b>",
        "",
    ]

    if details.get("drl_benefit"):
        lines.append(f"🏅 <b>Quyền lợi:</b> {_esc(details['drl_benefit'])}")
    if sections:
        lines.append(f"📌 <b>Mục ĐRL:</b> {_esc(', '.join(sections))}")
    if details.get("slots"):
        lines.append(f"👥 <b>Số lượng:</b> {_esc(details['slots'])}")
    if details.get("time_info"):
        lines.append(f"⏰ <b>Thời gian:</b> {_esc(details['time_info'])}")
    if details.get("location"):
        lines.append(f"📍 <b>Địa điểm:</b> {_esc(details['location'])}")

    if reg_items:
        lines.append("")
        lines.append("🔗 <b>Link đăng ký:</b>")
        for item in reg_items[:4]:
            safe_url = html.escape(item["url"], quote=True)
            label = (item.get("label") or "").strip()
            if label:
                lines.append(f"• <b>{_esc(label)}:</b> {safe_url}")
            else:
                lines.append(f"• {safe_url}")

    snippet = _trim_text(post.get("text") or "", 450)
    if snippet:
        lines.extend(["", f"<i>{_esc(snippet)}</i>"])

    message = "\n".join(lines)
    if len(message) > _MAX_MESSAGE_LEN:
        message = message[: _MAX_MESSAGE_LEN - 3].rstrip() + "..."

    reg_buttons: list[dict[str, str]] = []
    for item in reg_items[:3]:
        label = (item.get("label") or "").strip()
        btn_text = f"🚀 {label}" if label else "🚀 Mở link đăng ký"
        reg_buttons.append({"text": btn_text, "url": item["url"]})

    keyboard_rows: list[list[dict[str, str]]] = []
    if len(reg_buttons) > 1:
        for btn in reg_buttons:
            keyboard_rows.append([btn])
        if permalink:
            keyboard_rows.append([{"text": "📄 Xem bài Facebook", "url": permalink}])
    else:
        single_row = list(reg_buttons)
        if permalink:
            single_row.append({"text": "📄 Xem bài Facebook", "url": permalink})
        if single_row:
            keyboard_rows.append(single_row)

    reply_markup = {"inline_keyboard": keyboard_rows} if keyboard_rows else None
    return message, reply_markup


def format_bootstrap_message(
    page_name: str, indexed_count: int, filters: dict[str, Any]
) -> str:
    """Format a one-time confirmation message when a page is initialized."""
    kws = filters.get("include_keywords") or []
    sections = filters.get("target_sections") or []
    kw_display = ", ".join(kws[:6]) + ("..." if len(kws) > 6 else "") if kws else "Tất cả bài viết"
    sec_display = ", ".join(sections) if sections else "Tất cả các mục ĐRL"

    return "\n".join(
        [
            f"✅ <b>ĐÃ KÍCH HOẠT THEO DÕI — {_esc(page_name)}</b>",
            "",
            f"📥 Đã ghi nhận <b>{indexed_count}</b> bài viết hiện có làm mốc ban đầu (không spam lại bài cũ).",
            f"🔎 <b>Từ khóa lọc:</b> {_esc(kw_display)}",
            f"📌 <b>Mục ĐRL ưu tiên:</b> {_esc(sec_display)}",
            "",
            "Từ lần chạy tiếp theo, hễ có bài ĐRL mới bot sẽ báo ngay về đây!",
        ]
    )


def format_error_message(page_name: str, error_text: str) -> str:
    """Format a diagnostic alert when scraping fails repeatedly."""
    return "\n".join(
        [
            f"⚠️ <b>LỖI THEO DÕI FANPAGE — {_esc(page_name)}</b>",
            "",
            f"<code>{_esc(_trim_text(error_text, 600))}</code>",
            "",
            "Gợi ý: Nếu Facebook vừa bật tường đăng nhập, hãy cập nhật secret <code>FB_COOKIES_JSON</code> từ tài khoản phụ.",
        ]
    )


def send_telegram_message(
    token: str,
    chat_id: str,
    text: str,
    reply_markup: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Send an HTML-formatted message to Telegram via Bot API."""
    endpoint = f"https://api.telegram.org/bot{token}/sendMessage"
    payload: dict[str, Any] = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": False,
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup

    resp = requests.post(endpoint, json=payload, timeout=20)
    try:
        data = resp.json()
    except ValueError:
        data = {"ok": False, "description": resp.text}

    if resp.status_code != 200 or not data.get("ok"):
        desc = data.get("description") or f"HTTP {resp.status_code}"
        raise RuntimeError(f"Telegram API error: {desc}")

    return data
