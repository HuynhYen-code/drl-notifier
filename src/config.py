"""Configuration and secret loading utilities."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class ConfigError(ValueError):
    """Raised when configuration or required runtime secrets are invalid."""


@dataclass(frozen=True)
class PageConfig:
    id: str
    name: str
    type: str
    url: str
    enabled: bool = True


@dataclass(frozen=True)
class FilterConfig:
    include_keywords: list[str] = field(default_factory=list)
    exclude_keywords: list[str] = field(default_factory=list)
    target_sections: list[str] = field(default_factory=list)
    require_registration_link: bool = False
    notify_all_posts: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "include_keywords": list(self.include_keywords),
            "exclude_keywords": list(self.exclude_keywords),
            "target_sections": list(self.target_sections),
            "require_registration_link": self.require_registration_link,
            "notify_all_posts": self.notify_all_posts,
        }


@dataclass(frozen=True)
class ScraperConfig:
    max_posts_per_page: int = 8
    scroll_steps: int = 3
    timeout_ms: int = 45000

    def to_dict(self) -> dict[str, Any]:
        return {
            "max_posts_per_page": self.max_posts_per_page,
            "scroll_steps": self.scroll_steps,
            "timeout_ms": self.timeout_ms,
        }


@dataclass(frozen=True)
class NotificationConfig:
    notify_on_bootstrap: bool = True
    notify_on_scrape_error: bool = True
    error_alert_cooldown_hours: float = 12.0


@dataclass(frozen=True)
class AppConfig:
    pages: list[PageConfig]
    filters: FilterConfig
    scraper: ScraperConfig
    notifications: NotificationConfig


@dataclass(frozen=True)
class RuntimeSecrets:
    telegram_bot_token: str
    telegram_chat_id: str
    fb_cookies_json: str | None = None


def _ensure_str_list(value: Any, field_name: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ConfigError(f"'{field_name}' must be a list of strings.")
    return [item.strip() for item in value if item.strip()]


def load_config(path: str | Path) -> AppConfig:
    """Load and validate application configuration from a JSON file."""
    cfg_path = Path(path)
    if not cfg_path.exists():
        raise ConfigError(f"Config file not found: {cfg_path}")

    try:
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"Invalid JSON in config file '{cfg_path}': {exc}") from exc

    if not isinstance(raw, dict):
        raise ConfigError("Root config must be a JSON object.")

    raw_pages = raw.get("pages")
    if not isinstance(raw_pages, list) or not raw_pages:
        raise ConfigError("'pages' must be a non-empty list.")

    pages: list[PageConfig] = []
    seen_ids: set[str] = set()
    for idx, item in enumerate(raw_pages):
        if not isinstance(item, dict):
            raise ConfigError(f"pages[{idx}] must be an object.")
        page_id = str(item.get("id", "")).strip()
        name = str(item.get("name", "")).strip()
        page_type = str(item.get("type", "")).strip().lower()
        url = str(item.get("url", "")).strip()
        enabled = bool(item.get("enabled", True))

        if not page_id or not name or not url:
            raise ConfigError(f"pages[{idx}] must define non-empty 'id', 'name', and 'url'.")
        if page_id in seen_ids:
            raise ConfigError(f"Duplicate page id '{page_id}' in config.")
        if page_type not in {"facebook", "rss"}:
            raise ConfigError(f"pages[{idx}].type must be 'facebook' or 'rss', got '{page_type}'.")

        seen_ids.add(page_id)
        pages.append(PageConfig(id=page_id, name=name, type=page_type, url=url, enabled=enabled))

    raw_filters = raw.get("filters") or {}
    if not isinstance(raw_filters, dict):
        raise ConfigError("'filters' must be an object.")
    filters = FilterConfig(
        include_keywords=_ensure_str_list(raw_filters.get("include_keywords"), "filters.include_keywords"),
        exclude_keywords=_ensure_str_list(raw_filters.get("exclude_keywords"), "filters.exclude_keywords"),
        target_sections=_ensure_str_list(raw_filters.get("target_sections"), "filters.target_sections"),
        require_registration_link=bool(raw_filters.get("require_registration_link", False)),
        notify_all_posts=bool(raw_filters.get("notify_all_posts", False)),
    )

    raw_scraper = raw.get("scraper") or {}
    if not isinstance(raw_scraper, dict):
        raise ConfigError("'scraper' must be an object.")
    max_posts = int(raw_scraper.get("max_posts_per_page", 8))
    scroll_steps = int(raw_scraper.get("scroll_steps", 3))
    timeout_ms = int(raw_scraper.get("timeout_ms", 45000))
    if max_posts <= 0 or scroll_steps < 0 or timeout_ms <= 0:
        raise ConfigError("Scraper numeric settings must be valid positive values.")
    scraper = ScraperConfig(
        max_posts_per_page=max_posts,
        scroll_steps=scroll_steps,
        timeout_ms=timeout_ms,
    )

    raw_notif = raw.get("notifications") or {}
    if not isinstance(raw_notif, dict):
        raise ConfigError("'notifications' must be an object.")
    cooldown_hours = float(raw_notif.get("error_alert_cooldown_hours", 12))
    if cooldown_hours < 0:
        raise ConfigError("'notifications.error_alert_cooldown_hours' cannot be negative.")
    notifications = NotificationConfig(
        notify_on_bootstrap=bool(raw_notif.get("notify_on_bootstrap", True)),
        notify_on_scrape_error=bool(raw_notif.get("notify_on_scrape_error", True)),
        error_alert_cooldown_hours=cooldown_hours,
    )

    return AppConfig(
        pages=pages,
        filters=filters,
        scraper=scraper,
        notifications=notifications,
    )


def load_secrets(require_telegram: bool = True) -> RuntimeSecrets:
    """Read Telegram and optional Facebook cookie secrets from environment variables."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    fb_cookies = os.environ.get("FB_COOKIES_JSON", "").strip() or None

    if require_telegram and (not token or not chat_id):
        raise ConfigError(
            "Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID environment variable."
        )

    return RuntimeSecrets(
        telegram_bot_token=token,
        telegram_chat_id=chat_id,
        fb_cookies_json=fb_cookies,
    )
