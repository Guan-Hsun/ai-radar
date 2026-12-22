"""Rule-based classifier, tagger, deduplicator, and importance scorer."""

from __future__ import annotations

import hashlib
import re
import urllib.parse
from typing import Any

GOOGLE_HINTS = [
    "google ai pro", "google ai ultra", "gemini", "notebooklm", "deepmind",
    "ai studio", "veo ", "imagen ", "gemma ", "google workspace", "antigravity",
]
CLAUDE_HINTS = [
    "claude", "anthropic", "claude pro", "claude code", "sonnet", "opus", "haiku",
    "artifacts", "cowork",
]


def normalize_url(url: str) -> str:
    """Strip common tracking query parameters for reliable deduplication."""
    parsed = urllib.parse.urlsplit(url.strip())
    query_pairs = urllib.parse.parse_qsl(parsed.query, keep_blank_values=False)
    filtered_q = [
        (k, v) for k, v in query_pairs
        if not k.lower().startswith(("utm_", "ref", "fbclid", "gclid", "mc_"))
    ]
    clean_query = urllib.parse.urlencode(filtered_q)
    path = parsed.path.rstrip("/") or "/"
    return urllib.parse.urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), path, clean_query, ""))


def make_item_id(url: str, title: str) -> str:
    norm = normalize_url(url)
    base = norm if norm else re.sub(r"\W+", "", title.lower())
    return hashlib.sha256(base.encode("utf-8")).hexdigest()[:16]


def detect_category(item: dict[str, Any]) -> str:
    """Keep Tier-1 source categories; promote industry items clearly about Google AI / Claude."""
    category = item.get("category", "ai_industry")
    if category in ("google_ai_pro", "claude_pro"):
        return category

    title_lower = item.get("title", "").lower()
    if any(h in title_lower for h in CLAUDE_HINTS):
        return "claude_pro"
    if any(h in title_lower for h in GOOGLE_HINTS):
        return "google_ai_pro"
    return "ai_industry"


def extract_tags(item: dict[str, Any], tag_rules: list[dict[str, Any]]) -> list[str]:
    text = f"{item.get('title', '')} {item.get('raw_summary', '')[:400]}".lower()
    tags: list[str] = []
    for rule in tag_rules:
        if any(kw.lower() in text for kw in rule.get("keywords", [])):
            tags.append(rule["tag"])
    if not tags:
        tags.append("產業動態")
    return tags[:4]


def compute_score(item: dict[str, Any], category: str, tags: list[str], config: dict[str, Any]) -> int:
    cat_meta = config.get("categories", {}).get(category, {})
    score = int(item.get("source_weight", 15)) + int(cat_meta.get("priority_boost", 0))

    tag_weights = {
        "新增功能": 14,
        "功能變更": 12,
        "模型更新": 14,
        "重大發布": 12,
        "開發工具": 8,
    }
    for t in tags:
        score += tag_weights.get(t, 2)

    title_lower = item.get("title", "").lower()
    if any(k in title_lower for k in ("pro", "release", "launch", "introducing", "announcing", "new ")):
        score += 6

    return min(100, max(10, score))


def process_and_merge_items(
    fetched_items: list[dict[str, Any]],
    existing_items: list[dict[str, Any]],
    config: dict[str, Any],
    now_iso: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Classify, score, deduplicate, and merge fetched items with historical items."""
    tag_rules = config.get("tag_rules", [])
    existing_by_id = {it["id"]: it for it in existing_items}
    seen_titles = {re.sub(r"\W+", "", it["title"].lower()) for it in existing_items}

    new_items: list[dict[str, Any]] = []
    for raw in fetched_items:
        item_id = make_item_id(raw["url"], raw["title"])
        title_key = re.sub(r"\W+", "", raw["title"].lower())
        if item_id in existing_by_id or title_key in seen_titles:
            continue

        category = detect_category(raw)
        tags = extract_tags(raw, tag_rules)
        score = compute_score(raw, category, tags, config)

        enriched = {
            "id": item_id,
            "title": raw["title"].strip(),
            "url": normalize_url(raw["url"]),
            "published_at": raw["published_at"],
            "fetched_at": now_iso,
            "source_id": raw["source_id"],
            "source_name": raw["source_name"],
            "category": category,
            "tags": tags,
            "score": score,
            "raw_summary": raw.get("raw_summary", "")[:1200],
            "full_text": raw.get("full_text", "")[:3600],
            "summary": "",
            "content_zh": "",
            "highlights": [],
        }
        existing_by_id[item_id] = enriched
        seen_titles.add(title_key)
        new_items.append(enriched)

    merged = list(existing_by_id.values())
    merged.sort(key=lambda x: (x.get("published_at", ""), x.get("score", 0)), reverse=True)
    max_history = int(config.get("settings", {}).get("max_history_items", 800))
    merged = merged[:max_history]

    new_items.sort(key=lambda x: (x.get("score", 0), x.get("published_at", "")), reverse=True)
    return merged, new_items
