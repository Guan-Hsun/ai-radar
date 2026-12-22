"""Multi-source fetcher for RSS/Atom feeds, GitHub Releases, Hacker News, and article body extraction."""

from __future__ import annotations

import concurrent.futures
import email.utils
import html
import json
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _http_get(url: str, timeout: int = 15, extra_headers: dict[str, str] | None = None) -> bytes:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/rss+xml, application/atom+xml, application/xml, application/json, text/html, text/xml;q=0.9, */*;q=0.8",
    }
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def clean_html(raw: str) -> str:
    """Strip HTML tags and normalize paragraphs cleanly."""
    if not raw:
        return ""
    text = html.unescape(raw)
    text = re.sub(r"<(script|style|noscript|svg|nav|footer|header|aside|form)[^>]*>.*?</\1>", " ", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</p>|</li>|</div>|</h[1-6]>|</blockquote>", "\n\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    paragraphs = []
    for block in re.split(r"\n{2,}", text):
        cleaned = re.sub(r"\s+", " ", block).strip()
        if cleaned:
            paragraphs.append(cleaned)
    return "\n\n".join(paragraphs).strip()


def extract_article_body(url: str, timeout: int = 10) -> str:
    """Best-effort clean article text extractor from a web page (zero external deps)."""
    if not url or "news.google.com/rss/articles/" in url:
        return ""
    try:
        raw_html = _http_get(url, timeout=timeout).decode("utf-8", errors="replace")
    except (urllib.error.URLError, TimeoutError, OSError):
        return ""

    # Prefer <article> or <main> container when present
    region = raw_html
    for tag in ("article", "main"):
        m = re.search(rf"<{tag}\b[^>]*>(.*?)</{tag}>", raw_html, flags=re.IGNORECASE | re.DOTALL)
        if m and len(m.group(1)) > 400:
            region = m.group(1)
            break

    # Remove noisy elements before extracting paragraphs
    region = re.sub(r"<(script|style|noscript|svg|nav|footer|aside|form|button)[^>]*>.*?</\1>", " ", region, flags=re.IGNORECASE | re.DOTALL)

    blocks = re.findall(r"<(?:p|h2|h3|li|blockquote)\b[^>]*>(.*?)</(?:p|h2|h3|li|blockquote)>", region, flags=re.IGNORECASE | re.DOTALL)
    paragraphs: list[str] = []
    seen: set[str] = set()
    total_len = 0

    for blk in blocks:
        txt = clean_html(blk)
        if len(txt) < 25:
            continue
        lower = txt.lower()
        if any(noise in lower for noise in ("cookie", "subscribe to our newsletter", "privacy policy", "all rights reserved", "sign up for")):
            continue
        if txt in seen:
            continue
        seen.add(txt)
        paragraphs.append(txt)
        total_len += len(txt)
        if total_len >= 3200 or len(paragraphs) >= 18:
            break

    return "\n\n".join(paragraphs)


def enrich_articles_full_text(items: list[dict[str, Any]], max_fetch: int = 24) -> int:
    """Fetch full article text concurrently for newly added items with short RSS bodies."""
    targets = [
        it for it in items
        if not it.get("full_text")
        and len(it.get("raw_summary", "")) < 420
        and "news.google.com/rss/articles/" not in it.get("url", "")
    ][:max_fetch]

    if not targets:
        return 0

    fetched_count = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        future_map = {pool.submit(extract_article_body, it["url"], 10): it for it in targets}
        for fut in concurrent.futures.as_completed(future_map):
            it = future_map[fut]
            try:
                body = fut.result()
                if body and len(body) > len(it.get("raw_summary", "")) + 60:
                    it["full_text"] = body[:3600]
                    fetched_count += 1
            except Exception:
                pass
    return fetched_count


def parse_datetime(raw: str | None) -> str:
    """Parse common RSS/Atom/ISO date strings into UTC ISO-8601 format."""
    if not raw:
        return datetime.now(timezone.utc).isoformat()
    raw = raw.strip()
    try:
        iso_str = raw.replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat()
    except ValueError:
        pass
    try:
        dt = email.utils.parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat()
    except (TypeError, ValueError):
        pass
    return datetime.now(timezone.utc).isoformat()


def _local_name(tag: str) -> str:
    return tag.split("}", 1)[-1].lower() if "}" in tag else tag.lower()


def _child_text(elem: ET.Element, *names: str) -> str:
    target = {n.lower() for n in names}
    for child in elem:
        if _local_name(child.tag) in target and child.text:
            return child.text.strip()
    return ""


def _longest_child_text(elem: ET.Element, *names: str) -> str:
    target = {n.lower() for n in names}
    best = ""
    for child in elem:
        if _local_name(child.tag) in target and child.text:
            val = child.text.strip()
            if len(val) > len(best):
                best = val
    return best


def _extract_atom_link(entry: ET.Element) -> str:
    fallback = ""
    for child in entry:
        if _local_name(child.tag) == "link":
            href = child.attrib.get("href", "").strip()
            rel = child.attrib.get("rel", "alternate").strip().lower()
            if href and rel == "alternate":
                return href
            if href and not fallback:
                fallback = href
            if child.text and not fallback:
                fallback = child.text.strip()
    return fallback


def parse_rss_or_atom(xml_bytes: bytes, source: dict[str, Any], max_items: int) -> list[dict[str, Any]]:
    text = xml_bytes.decode("utf-8", errors="replace").strip().lstrip("\ufeff")
    root = ET.fromstring(text)
    root_name = _local_name(root.tag)
    items: list[dict[str, Any]] = []

    if root_name == "feed":
        entries = [el for el in root if _local_name(el.tag) == "entry"]
        for entry in entries[:max_items]:
            title = clean_html(_child_text(entry, "title"))
            link = _extract_atom_link(entry)
            published = parse_datetime(_child_text(entry, "published", "updated"))
            body_raw = _longest_child_text(entry, "content", "summary")
            cleaned = clean_html(body_raw)
            if title and link:
                items.append({
                    "title": title,
                    "url": link,
                    "published_at": published,
                    "raw_summary": cleaned[:1200],
                    "full_text": cleaned[:3600] if len(cleaned) > 300 else "",
                    "source_id": source["id"],
                    "source_name": source["name"],
                    "category": source["category"],
                    "source_weight": source.get("weight", 15),
                })
    else:
        rss_items = [el for el in root.iter() if _local_name(el.tag) == "item"]
        for entry in rss_items[:max_items]:
            title = clean_html(_child_text(entry, "title"))
            link = _child_text(entry, "link") or _extract_atom_link(entry)
            published = parse_datetime(_child_text(entry, "pubdate", "date", "published", "updated"))
            body_raw = _longest_child_text(entry, "encoded", "content", "description", "summary")
            cleaned = clean_html(body_raw)
            if title and link:
                items.append({
                    "title": title,
                    "url": link,
                    "published_at": published,
                    "raw_summary": cleaned[:1200],
                    "full_text": cleaned[:3600] if len(cleaned) > 300 else "",
                    "source_id": source["id"],
                    "source_name": source["name"],
                    "category": source["category"],
                    "source_weight": source.get("weight", 15),
                })

    return items


def parse_github_releases(json_bytes: bytes, source: dict[str, Any], max_items: int) -> list[dict[str, Any]]:
    data = json.loads(json_bytes.decode("utf-8", errors="replace"))
    if not isinstance(data, list):
        return []
    items: list[dict[str, Any]] = []
    for rel in data[:max_items]:
        if rel.get("draft"):
            continue
        tag_name = rel.get("tag_name") or ""
        name = (rel.get("name") or tag_name).strip()
        title = f"{source['name']} {name}".strip() if tag_name and tag_name not in name else f"{source['name']}: {name}"
        url = rel.get("html_url") or ""
        published = parse_datetime(rel.get("published_at") or rel.get("created_at"))
        body = clean_html((rel.get("body") or "").strip())
        if title and url:
            items.append({
                "title": title,
                "url": url,
                "published_at": published,
                "raw_summary": body[:1200],
                "full_text": body[:3600] if len(body) > 150 else "",
                "source_id": source["id"],
                "source_name": source["name"],
                "category": source["category"],
                "source_weight": source.get("weight", 20),
            })
    return items


def parse_hn_algolia(json_bytes: bytes, source: dict[str, Any], max_items: int) -> list[dict[str, Any]]:
    data = json.loads(json_bytes.decode("utf-8", errors="replace"))
    hits = data.get("hits", [])
    items: list[dict[str, Any]] = []
    for hit in hits[:max_items]:
        title = (hit.get("title") or "").strip()
        url = hit.get("url") or f"https://news.ycombinator.com/item?id={hit.get('objectID', '')}"
        points = hit.get("points") or 0
        comments = hit.get("num_comments") or 0
        published = parse_datetime(hit.get("created_at"))
        if title and url:
            items.append({
                "title": title,
                "url": url,
                "published_at": published,
                "raw_summary": f"Hacker News 熱門討論（{points} 分 / {comments} 則留言）。",
                "full_text": "",
                "source_id": source["id"],
                "source_name": source["name"],
                "category": source["category"],
                "source_weight": source.get("weight", 15) + min(15, points // 100),
            })
    return items


def _passes_filter(item: dict[str, Any], filter_keywords: list[str] | None) -> bool:
    if not filter_keywords:
        return True
    haystack = f"{item['title']} {item['raw_summary']}".lower()
    return any(kw.lower() in haystack for kw in filter_keywords)


def fetch_all_sources(config: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Fetch all enabled sources and return (items, source_statuses)."""
    settings = config.get("settings", {})
    max_items = int(settings.get("max_items_per_source", 15))
    timeout = int(settings.get("request_timeout_seconds", 15))

    all_items: list[dict[str, Any]] = []
    statuses: list[dict[str, Any]] = []

    for source in config.get("sources", []):
        if not source.get("enabled", True):
            continue
        source_type = source.get("type", "rss")
        url = source["url"]
        try:
            extra_headers = {"Accept": "application/vnd.github+json"} if source_type == "github_releases" else None
            raw_bytes = _http_get(url, timeout=timeout, extra_headers=extra_headers)
            if source_type == "rss":
                parsed = parse_rss_or_atom(raw_bytes, source, max_items)
            elif source_type == "github_releases":
                parsed = parse_github_releases(raw_bytes, source, max_items)
            elif source_type == "hn_algolia":
                parsed = parse_hn_algolia(raw_bytes, source, max_items)
            else:
                parsed = []

            filter_kw = source.get("filter_keywords")
            filtered = [item for item in parsed if _passes_filter(item, filter_kw)]
            all_items.extend(filtered)
            statuses.append({
                "id": source["id"],
                "name": source["name"],
                "category": source["category"],
                "status": "ok",
                "fetched": len(filtered),
                "error": "",
            })
        except (urllib.error.URLError, ET.ParseError, json.JSONDecodeError, TimeoutError, OSError) as exc:
            statuses.append({
                "id": source["id"],
                "name": source["name"],
                "category": source["category"],
                "status": "error",
                "fetched": 0,
                "error": str(exc)[:160],
            })

    return all_items, statuses
