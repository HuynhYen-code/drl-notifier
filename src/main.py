"""Main orchestration entrypoint for the DRL Facebook monitor."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from src.config import ConfigError, load_config, load_secrets
from src.facebook_scraper import scrape_facebook_page
from src.parser import ScrapeError, extract_drl_details, matches_filter
from src.rss_scraper import scrape_rss_feed
from src.telegram_notifier import (
    format_bootstrap_message,
    format_drl_message,
    format_error_message,
    send_telegram_message,
)

MAX_SEEN_IDS_PER_PAGE = 500


def load_state(path: str | Path) -> dict[str, Any]:
    """Load persisted monitor state from JSON, creating defaults if missing."""
    state_path = Path(path)
    if not state_path.exists():
        return {"pages": {}, "last_error_alert": {}}

    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"Invalid JSON in state file '{state_path}': {exc}") from exc

    if not isinstance(data, dict):
        return {"pages": {}, "last_error_alert": {}}
    data.setdefault("pages", {})
    data.setdefault("last_error_alert", {})
    return data


def save_state(path: str | Path, state: dict[str, Any]) -> None:
    """Atomically write monitor state JSON to disk."""
    state_path = Path(path)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = state_path.with_suffix(state_path.suffix + ".tmp")
    tmp_path.write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(tmp_path, state_path)


def _merge_seen_ids(current_ids: list[str], previous_ids: list[str]) -> list[str]:
    """Keep current scraped IDs first so pinned posts remain tracked within the 500-ID cap."""
    merged: list[str] = []
    seen: set[str] = set()
    for pid in [*current_ids, *previous_ids]:
        if pid not in seen:
            seen.add(pid)
            merged.append(pid)
            if len(merged) >= MAX_SEEN_IDS_PER_PAGE:
                break
    return merged


def _can_send_error_alert(
    last_alert_iso: str | None, cooldown_hours: float, now_utc: datetime
) -> bool:
    if not last_alert_iso:
        return True
    try:
        prev = datetime.fromisoformat(last_alert_iso)
        if prev.tzinfo is None:
            prev = prev.replace(tzinfo=timezone.utc)
    except ValueError:
        return True
    return now_utc - prev >= timedelta(hours=cooldown_hours)


def run(
    config_path: str | Path = "config.json",
    state_path: str | Path = "data/state.json",
    dry_run: bool = False,
    *,
    fb_scraper: Callable[..., list[dict[str, Any]]] = scrape_facebook_page,
    rss_scraper: Callable[..., list[dict[str, Any]]] = scrape_rss_feed,
    sender: Callable[..., dict[str, Any]] = send_telegram_message,
    now_fn: Callable[[], datetime] | None = None,
) -> dict[str, int]:
    """Execute one monitoring pass across all enabled pages."""
    app_cfg = load_config(config_path)
    secrets = load_secrets(require_telegram=not dry_run)
    state = load_state(state_path)
    state_changed = False
    now_utc = (now_fn or (lambda: datetime.now(timezone.utc)))()

    stats = {"pages_checked": 0, "notified": 0, "errors": 0, "bootstrapped": 0}
    filter_dict = app_cfg.filters.to_dict()
    scraper_dict = app_cfg.scraper.to_dict()

    for page_cfg in app_cfg.pages:
        if not page_cfg.enabled:
            continue

        stats["pages_checked"] += 1
        page_dict = {
            "id": page_cfg.id,
            "name": page_cfg.name,
            "type": page_cfg.type,
            "url": page_cfg.url,
        }

        try:
            if page_cfg.type == "facebook":
                posts = fb_scraper(page_dict, scraper_dict, cookies_json=secrets.fb_cookies_json)
            else:
                posts = rss_scraper(page_dict, scraper_dict)
        except Exception as exc:
            stats["errors"] += 1
            print(f"[ERROR] Failed scraping '{page_cfg.id}': {exc}", file=sys.stderr)
            if (
                app_cfg.notifications.notify_on_scrape_error
                and not dry_run
                and _can_send_error_alert(
                    state["last_error_alert"].get(page_cfg.id),
                    app_cfg.notifications.error_alert_cooldown_hours,
                    now_utc,
                )
            ):
                try:
                    err_msg = format_error_message(page_cfg.name, str(exc))
                    sender(secrets.telegram_bot_token, secrets.telegram_chat_id, err_msg)
                    state["last_error_alert"][page_cfg.id] = now_utc.isoformat()
                    state_changed = True
                except Exception as send_exc:
                    print(f"[ERROR] Failed sending error alert: {send_exc}", file=sys.stderr)
            continue

        current_ids = [post["id"] for post in posts]
        is_bootstrap = page_cfg.id not in state["pages"]

        if is_bootstrap:
            stats["bootstrapped"] += 1
            state["pages"][page_cfg.id] = _merge_seen_ids(current_ids, [])
            state_changed = True
            print(f"[BOOTSTRAP] Indexed {len(current_ids)} existing posts for '{page_cfg.id}'.")
            if app_cfg.notifications.notify_on_bootstrap and not dry_run:
                boot_msg = format_bootstrap_message(page_cfg.name, len(current_ids), filter_dict)
                sender(secrets.telegram_bot_token, secrets.telegram_chat_id, boot_msg)
            continue

        previous_ids: list[str] = list(state["pages"].get(page_cfg.id) or [])
        seen_set = set(previous_ids)
        unseen_posts = [post for post in posts if post["id"] not in seen_set]

        for post in reversed(unseen_posts):
            details = extract_drl_details(post.get("text") or "", post.get("links") or [])
            matched, reason = matches_filter(post.get("text") or "", details, filter_dict)
            if not matched:
                print(f"[SKIP] {post['id']} ({reason})")
                continue

            msg, reply_markup = format_drl_message(post, details)
            if dry_run:
                print(f"[DRY-RUN NOTIFY] {post['id']} ({reason}) -> {details.get('title')}")
            else:
                sender(
                    secrets.telegram_bot_token,
                    secrets.telegram_chat_id,
                    msg,
                    reply_markup=reply_markup,
                )
                print(f"[NOTIFY] Sent alert for {post['id']} ({reason})")
            stats["notified"] += 1

        merged_ids = _merge_seen_ids(current_ids, previous_ids)
        if merged_ids != previous_ids:
            state["pages"][page_cfg.id] = merged_ids
            state_changed = True

    if state_changed and not dry_run:
        save_state(state_path, state)

    return stats


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Monitor public Facebook pages for DRL posts.")
    parser.add_argument("--config", default="config.json", help="Path to config JSON file.")
    parser.add_argument("--state", default="data/state.json", help="Path to state JSON file.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run without sending Telegram messages or saving state.",
    )
    args = parser.parse_args(argv)

    try:
        stats = run(config_path=args.config, state_path=args.state, dry_run=args.dry_run)
        print(
            f"[DONE] pages={stats['pages_checked']} bootstrapped={stats['bootstrapped']} "
            f"notified={stats['notified']} errors={stats['errors']}"
        )
        return 0
    except ConfigError as exc:
        print(f"[CONFIG ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
