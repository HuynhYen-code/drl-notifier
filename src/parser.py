"""Parsing, URL normalization, DRL detail extraction, and filtering helpers."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from typing import Any
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit


class ScrapeError(RuntimeError):
    """Raised when scraping a configured source fails."""


_FB_WRAPPER_HOSTS = {"l.facebook.com", "lm.facebook.com"}
_FB_HOSTS = {"facebook.com", "www.facebook.com", "m.facebook.com", "mbasic.facebook.com", "web.facebook.com"}
_TRACKING_PARAM_EXACT = {"fbclid", "__tn__", "mibextid", "ref", "refid", "rdid", "share_url"}
_REGISTRATION_DOMAINS = (
    "1.org.vn",
    "forms.gle",
    "docs.google.com/forms",
    "forms.office.com",
    "forms.cloud.microsoft",
    "bit.ly",
    "tinyurl.com",
    "s.net.vn",
)

_URL_RE = re.compile(r"https?://[^\s<>\"'\)\]]+", re.IGNORECASE)
_SECTION_RE = re.compile(r"mục\s+([IVX]+(?:\.[a-z0-9]+)?)", re.IGNORECASE)
_BENEFIT_RE = re.compile(
    r"(?:quyền lợi\s*:|(?:cộng|công nhận)\s+\d+\s*điểm|điểm rèn luyện)",
    re.IGNORECASE,
)
_SLOTS_RE = re.compile(r"số lượng\s*:", re.IGNORECASE)
_TIME_RE = re.compile(r"thời gian\s*:", re.IGNORECASE)
_LOCATION_RE = re.compile(r"địa điểm(?:\s+tập trung)?\s*:", re.IGNORECASE)
_REG_LINE_RE = re.compile(r"(?:đăng ký|đăng kí|nộp minh chứng|form|link)", re.IGNORECASE)
_LOOKUP_LINE_RE = re.compile(r"(?:tra cứu|điểm danh)", re.IGNORECASE)


def _normalize_nfkc(text: str) -> str:
    """Normalize fancy Unicode styled characters (e.g., mathematical bold) to standard text."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFKC", text or ""))


def _strip_trailing_url_punct(url: str) -> str:
    return url.strip().rstrip(".,;:!?)'\"")


def _is_tracking_param(key: str) -> bool:
    key_lower = key.lower()
    return key_lower in _TRACKING_PARAM_EXACT or key_lower.startswith("__cft__")


def unwrap_facebook_url(url: str) -> str:
    """Unwrap l.facebook.com redirect URLs and remove Facebook tracking parameters."""
    cleaned = _strip_trailing_url_punct(url)
    if not cleaned:
        return ""
    if cleaned.startswith("/"):
        cleaned = f"https://www.facebook.com{cleaned}"

    parts = urlsplit(cleaned)
    host = parts.netloc.lower()

    if host in _FB_WRAPPER_HOSTS:
        query_dict = dict(parse_qsl(parts.query, keep_blank_values=True))
        if "u" in query_dict and query_dict["u"]:
            return unwrap_facebook_url(unquote(query_dict["u"]))

    filtered_qs = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not _is_tracking_param(k)
    ]
    new_query = urlencode(filtered_qs, doseq=True)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, new_query, parts.fragment))


def extract_canonical_post_id(url: str | None) -> str | None:
    """Extract a stable Facebook post identifier from a permalink URL if present."""
    if not url:
        return None
    unwrapped = unwrap_facebook_url(url)
    parts = urlsplit(unwrapped)
    qs = dict(parse_qsl(parts.query, keep_blank_values=True))

    for param in ("story_fbid", "v", "fbid"):
        val = qs.get(param, "").strip()
        if val:
            return val

    path_patterns = (
        r"/(?:posts|permalink)/([^/?#]+)",
        r"/videos/([^/?#]+)",
        r"(pfbid[A-Za-z0-9]+)",
    )
    for pattern in path_patterns:
        match = re.search(pattern, parts.path)
        if match:
            return match.group(1)
    return None


def normalize_post_url(url: str) -> str:
    """Normalize a Facebook post permalink into a clean canonical URL."""
    if not url:
        return ""
    unwrapped = unwrap_facebook_url(url)
    parts = urlsplit(unwrapped)
    host = parts.netloc.lower()
    if host not in _FB_HOSTS:
        return unwrapped

    qs = dict(parse_qsl(parts.query, keep_blank_values=True))
    if parts.path.rstrip("/") == "/permalink.php" and "story_fbid" in qs:
        kept = [("story_fbid", qs["story_fbid"])]
        if "id" in qs:
            kept.append(("id", qs["id"]))
        return urlunsplit(("https", "www.facebook.com", "/permalink.php", urlencode(kept), ""))

    if parts.path.rstrip("/") in {"/photo", "/photo/"} and "fbid" in qs:
        return urlunsplit(("https", "www.facebook.com", "/photo/", urlencode([("fbid", qs["fbid"])]), ""))

    if parts.path.rstrip("/") == "/watch" and "v" in qs:
        return urlunsplit(("https", "www.facebook.com", "/watch/", urlencode([("v", qs["v"])]), ""))

    canonical_path = parts.path.rstrip("/") or "/"
    return urlunsplit(("https", "www.facebook.com", canonical_path, "", ""))


def compute_post_id(page_id: str, permalink: str | None, text: str) -> str:
    """Compute a deterministic post ID using canonical permalink ID or normalized text hash."""
    canonical_id = extract_canonical_post_id(permalink)
    if canonical_id:
        return f"{page_id}:{canonical_id}"

    normalized_text = " ".join((text or "").split())[:220]
    digest = hashlib.sha256(normalized_text.encode("utf-8")).hexdigest()[:16]
    return f"{page_id}:hash:{digest}"


def _clean_line_prefix(line: str, label_pattern: str | None = None) -> str:
    cleaned = line.strip()
    if label_pattern:
        match = re.search(label_pattern, cleaned, re.IGNORECASE)
        if match:
            after = cleaned[match.end():].strip()
            if after:
                return after
    return re.sub(r"^[^\w]+", "", cleaned).strip()


def _is_registration_domain(url: str) -> bool:
    lower = url.lower()
    parts = urlsplit(lower)
    host_path = f"{parts.netloc}{parts.path}"
    return any(domain in host_path for domain in _REGISTRATION_DOMAINS)


def _find_matching_line_with_prev(url: str, lines: list[str]) -> tuple[str, str]:
    url_lower = url.lower()
    parts = urlsplit(url_lower)
    short_key = f"{parts.netloc}{parts.path}".rstrip("/")
    for idx, line in enumerate(lines):
        line_lower = line.lower()
        if url_lower in line_lower or (short_key and short_key in line_lower):
            prev_line = lines[idx - 1] if idx > 0 else ""
            return line, prev_line
    return "", ""


def _extract_link_label(context_line: str) -> str:
    if not context_line:
        return ""
    http_idx = context_line.lower().find("http")
    prefix = context_line[:http_idx] if http_idx != -1 else context_line
    cleaned = re.sub(r"^[^\w\[]+", "", prefix).strip()
    cleaned = cleaned.rstrip(":-–—• ").strip()
    if len(cleaned) < 2:
        return ""
    return cleaned[:40].strip()


def _is_noisy_facebook_link(url: str) -> bool:
    lower = url.lower()
    parts = urlsplit(lower)
    if parts.netloc not in _FB_HOSTS:
        return False
    noisy_prefixes = ("/hashtag/", "/sharer", "/login", "/policies", "/privacy")
    return parts.path.startswith(noisy_prefixes)


def extract_drl_details(text: str, extra_links: list[str] | None = None) -> dict[str, Any]:
    """Extract structured DRL activity information and registration links from post text."""
    raw_text = text or ""
    normalized_text = _normalize_nfkc(raw_text)
    lines = [ln.strip() for ln in normalized_text.splitlines() if ln.strip()]

    title = ""
    for ln in lines:
        candidate = re.sub(r"^[^\w\[]+", "", ln).strip()
        if len(candidate) >= 4:
            title = candidate[:160]
            break

    drl_benefit = ""
    slots = ""
    time_info = ""
    location = ""

    for ln in lines:
        if not drl_benefit and _BENEFIT_RE.search(ln):
            if re.search(r"quyền lợi\s*:", ln, re.IGNORECASE):
                drl_benefit = _clean_line_prefix(ln, r"quyền lợi\s*:")
            else:
                drl_benefit = _clean_line_prefix(ln)
        if not slots and _SLOTS_RE.search(ln):
            slots = _clean_line_prefix(ln, r"số lượng\s*:")
        if not time_info and _TIME_RE.search(ln):
            time_info = _clean_line_prefix(ln, r"thời gian\s*:")
        if not location and _LOCATION_RE.search(ln):
            location = _clean_line_prefix(ln, r"địa điểm(?:\s+tập trung)?\s*:")

    drl_sections: list[str] = []
    for match in _SECTION_RE.finditer(normalized_text):
        sec = match.group(1)
        if "." in sec:
            roman, sub = sec.split(".", 1)
            normalized_sec = f"{roman.upper()}.{sub}"
        else:
            normalized_sec = sec.upper()
        if normalized_sec not in drl_sections:
            drl_sections.append(normalized_sec)

    raw_urls = _URL_RE.findall(raw_text) + list(extra_links or [])
    unique_urls: list[str] = []
    seen_urls: set[str] = set()
    for raw_url in raw_urls:
        unwrapped = unwrap_facebook_url(raw_url)
        if not unwrapped or not unwrapped.lower().startswith(("http://", "https://")):
            continue
        if "\u2026" in unwrapped or "..." in unwrapped:
            continue
        if _is_noisy_facebook_link(unwrapped):
            continue
        if unwrapped not in seen_urls:
            seen_urls.add(unwrapped)
            unique_urls.append(unwrapped)

    registration_links: list[str] = []
    registration_link_items: list[dict[str, str]] = []
    other_links: list[str] = []

    for url in unique_urls:
        matched_line, prev_line = _find_matching_line_with_prev(url, lines)
        text_without_url = _URL_RE.sub("", matched_line).strip(" :-–—•")
        context_line = matched_line
        if not text_without_url and prev_line and (
            prev_line.rstrip().endswith(":") or _REG_LINE_RE.search(prev_line)
        ):
            context_line = prev_line

        is_lookup = bool(context_line and _LOOKUP_LINE_RE.search(context_line))
        is_reg_line = bool(context_line and _REG_LINE_RE.search(context_line) and not is_lookup)
        is_form_domain = _is_registration_domain(url) and not is_lookup

        if is_reg_line or is_form_domain:
            registration_links.append(url)
            registration_link_items.append(
                {"label": _extract_link_label(context_line), "url": url}
            )
        else:
            other_links.append(url)

    return {
        "title": title,
        "drl_benefit": drl_benefit,
        "drl_sections": drl_sections,
        "slots": slots,
        "time_info": time_info,
        "location": location,
        "registration_links": registration_links,
        "registration_link_items": registration_link_items,
        "other_links": other_links,
    }


def _section_matches_target(section: str, target: str) -> bool:
    sec_l = section.strip().lower()
    tgt_l = target.strip().lower()
    if not sec_l or not tgt_l:
        return False
    if sec_l == tgt_l or sec_l.startswith(f"{tgt_l}."):
        return True
    if sec_l.startswith(tgt_l):
        next_char = sec_l[len(tgt_l) : len(tgt_l) + 1]
        return next_char not in ("i", "v", "x")
    return False


def matches_filter(text: str, details: dict[str, Any], filters: dict[str, Any]) -> tuple[bool, str]:
    """Check whether a post satisfies the configured DRL notification filters."""
    if filters.get("notify_all_posts"):
        return True, "notify_all_posts"

    text_lower = _normalize_nfkc(text).lower()

    for kw in filters.get("exclude_keywords", []):
        if kw and kw.lower() in text_lower:
            return False, f"excluded:{kw}"

    include_kws = [kw for kw in filters.get("include_keywords", []) if kw]
    matched_kw: str | None = None
    if include_kws:
        for kw in include_kws:
            if kw.lower() in text_lower:
                matched_kw = kw
                break
        if matched_kw is None:
            has_section_with_points = bool(
                details.get("drl_sections")
                and re.search(r"(?:cộng|công nhận|điểm)", text_lower)
            )
            if has_section_with_points:
                matched_kw = "drl_section"
            else:
                return False, "no_include_keyword_match"

    if filters.get("require_registration_link") and not details.get("registration_links"):
        return False, "missing_registration_link"

    target_sections = [s for s in filters.get("target_sections", []) if s]
    if target_sections:
        extracted_sections = details.get("drl_sections", [])
        section_hit = any(
            _section_matches_target(sec, tgt)
            for sec in extracted_sections
            for tgt in target_sections
        )
        raw_hit = any(
            re.search(rf"mục\s+{re.escape(tgt)}(?![ivx])", text_lower, re.IGNORECASE)
            for tgt in target_sections
        )
        if not (section_hit or raw_hit):
            return False, "section_mismatch"

    return True, f"matched:{matched_kw or 'filter'}"
