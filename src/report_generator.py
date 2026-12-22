"""Generate Daily/Weekly Markdown reports and Dashboard JSON bundle."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


def _to_local_dt(iso_str: str, tz_offset: int) -> datetime:
    dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone(timedelta(hours=tz_offset)))


def _format_item_md(item: dict[str, Any], tz_offset: int) -> str:
    dt_str = _to_local_dt(item["published_at"], tz_offset).strftime("%Y-%m-%d %H:%M")
    tags = " ".join(f"`{t}`" for t in item.get("tags", []))
    display_title = item.get("title_zh") or item["title"]
    lines = [
        f"### [{display_title}]({item['url']})",
        f"- **來源**：{item['source_name']} ｜ **時間**：{dt_str} ｜ **重要度**：{item['score']}/100 ｜ {tags}",
    ]
    if item.get("title_zh") and item["title_zh"] != item["title"]:
        lines.append(f"- **原文標題**：{item['title']}")
    if item.get("summary"):
        lines.append(f"- **摘要**：{item['summary']}")
    return "\n".join(lines)


def _group_by_category(items: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    groups: dict[str, list[dict[str, Any]]] = {
        "google_ai_pro": [],
        "claude_pro": [],
        "ai_industry": [],
    }
    for it in items:
        cat = it.get("category", "ai_industry")
        groups.setdefault(cat, []).append(it)
    for cat in groups:
        groups[cat].sort(key=lambda x: (x.get("score", 0), x.get("published_at", "")), reverse=True)
    return groups


def generate_daily_report(
    all_items: list[dict[str, Any]],
    now_local: datetime,
    tz_offset: int,
    lookback_hours: int,
    reports_dir: Path,
) -> dict[str, Any]:
    cutoff = now_local.astimezone(timezone.utc) - timedelta(hours=lookback_hours)
    recent = [
        it for it in all_items
        if datetime.fromisoformat(it["published_at"].replace("Z", "+00:00")) >= cutoff
    ]
    # Fallback to latest 15 items on initial bootstrap if very quiet day
    if not recent:
        recent = all_items[:15]

    groups = _group_by_category(recent)
    date_str = now_local.strftime("%Y-%m-%d")
    title = f"AI 更新日報 — {date_str}"

    sections = [
        "---",
        f'title: "{title}"',
        f"date: {date_str}",
        "type: daily",
        "tags: [ai-radar, daily, google-ai-pro, claude-pro]",
        "---",
        "",
        f"# 📡 {title}",
        "",
        f"> 更新時間：{now_local.strftime('%Y-%m-%d %H:%M')} (UTC+{tz_offset})｜"
        f"🔵 Google AI Pro：**{len(groups['google_ai_pro'])}** 則｜"
        f"🟠 Claude Pro：**{len(groups['claude_pro'])}** 則｜"
        f"🌐 AI 圈重大資訊：**{len(groups['ai_industry'])}** 則",
        "",
        "## 🔵 Google AI Pro 重點更新",
        "",
    ]
    if groups["google_ai_pro"]:
        sections.extend(_format_item_md(it, tz_offset) + "\n" for it in groups["google_ai_pro"][:10])
    else:
        sections.append("_本期尚無 Google AI Pro 相關新動態。_\n")

    sections.extend(["## 🟠 Claude Pro 重點更新", ""])
    if groups["claude_pro"]:
        sections.extend(_format_item_md(it, tz_offset) + "\n" for it in groups["claude_pro"][:10])
    else:
        sections.append("_本期尚無 Claude Pro 相關新動態。_\n")

    sections.extend(["## 🌐 AI 圈重大資訊（精選）", ""])
    if groups["ai_industry"]:
        sections.extend(_format_item_md(it, tz_offset) + "\n" for it in groups["ai_industry"][:8])
    else:
        sections.append("_本期尚無其他 AI 圈重大動態。_\n")

    markdown = "\n".join(sections).strip() + "\n"
    daily_dir = reports_dir / "daily"
    daily_dir.mkdir(parents=True, exist_ok=True)
    out_path = daily_dir / f"{date_str}.md"
    out_path.write_text(markdown, encoding="utf-8")

    return {
        "id": f"daily-{date_str}",
        "type": "daily",
        "date": date_str,
        "title": title,
        "path": f"reports/daily/{date_str}.md",
        "counts": {
            "google_ai_pro": len(groups["google_ai_pro"]),
            "claude_pro": len(groups["claude_pro"]),
            "ai_industry": len(groups["ai_industry"]),
        },
        "groups": groups,
        "markdown": markdown,
    }


def generate_weekly_report(
    all_items: list[dict[str, Any]],
    now_local: datetime,
    tz_offset: int,
    lookback_days: int,
    reports_dir: Path,
) -> dict[str, Any]:
    cutoff = now_local.astimezone(timezone.utc) - timedelta(days=lookback_days)
    week_items = [
        it for it in all_items
        if datetime.fromisoformat(it["published_at"].replace("Z", "+00:00")) >= cutoff
    ]
    if not week_items:
        week_items = all_items[:30]

    groups = _group_by_category(week_items)
    iso_year, iso_week, _ = now_local.isocalendar()
    week_key = f"{iso_year}-W{iso_week:02d}"
    start_date = (now_local - timedelta(days=lookback_days - 1)).strftime("%Y-%m-%d")
    end_date = now_local.strftime("%Y-%m-%d")
    title = f"AI 更新週報 — {week_key} ({start_date} ~ {end_date})"

    # Tag distribution summary
    tag_counts: dict[str, int] = {}
    for it in week_items:
        for t in it.get("tags", []):
            tag_counts[t] = tag_counts.get(t, 0) + 1
    top_tags = ", ".join(f"{k} ({v})" for k, v in sorted(tag_counts.items(), key=lambda kv: kv[1], reverse=True)[:5])

    sections = [
        "---",
        f'title: "{title}"',
        f"date: {end_date}",
        f"week: {week_key}",
        "type: weekly",
        "tags: [ai-radar, weekly, google-ai-pro, claude-pro]",
        "---",
        "",
        f"# 📊 {title}",
        "",
        "## 本週總覽",
        f"- **統計區間**：{start_date} ～ {end_date}",
        f"- **🔵 Google AI Pro 更新**：{len(groups['google_ai_pro'])} 則",
        f"- **🟠 Claude Pro 更新**：{len(groups['claude_pro'])} 則",
        f"- **🌐 AI 圈重大資訊**：{len(groups['ai_industry'])} 則",
        f"- **熱門異動類型**：{top_tags or '無'}",
        "",
        "## 🔵 Google AI Pro 本週完整更新清單",
        "",
    ]
    if groups["google_ai_pro"]:
        sections.extend(_format_item_md(it, tz_offset) + "\n" for it in groups["google_ai_pro"][:20])
    else:
        sections.append("_本週尚無 Google AI Pro 相關更新。_\n")

    sections.extend(["## 🟠 Claude Pro 本週完整更新清單", ""])
    if groups["claude_pro"]:
        sections.extend(_format_item_md(it, tz_offset) + "\n" for it in groups["claude_pro"][:20])
    else:
        sections.append("_本週尚無 Claude Pro 相關更新。_\n")

    sections.extend(["## 🌐 AI 圈本週 Top 12 焦點", ""])
    if groups["ai_industry"]:
        sections.extend(_format_item_md(it, tz_offset) + "\n" for it in groups["ai_industry"][:12])
    else:
        sections.append("_本週尚無其他 AI 圈焦點。_\n")

    markdown = "\n".join(sections).strip() + "\n"
    weekly_dir = reports_dir / "weekly"
    weekly_dir.mkdir(parents=True, exist_ok=True)
    out_path = weekly_dir / f"{week_key}.md"
    out_path.write_text(markdown, encoding="utf-8")

    return {
        "id": f"weekly-{week_key}",
        "type": "weekly",
        "date": end_date,
        "week": week_key,
        "title": title,
        "path": f"reports/weekly/{week_key}.md",
        "counts": {
            "google_ai_pro": len(groups["google_ai_pro"]),
            "claude_pro": len(groups["claude_pro"]),
            "ai_industry": len(groups["ai_industry"]),
        },
        "groups": groups,
        "markdown": markdown,
    }


def _collect_existing_reports(reports_dir: Path, limit_each: int = 20) -> list[dict[str, Any]]:
    collected: list[dict[str, Any]] = []
    for rtype in ("daily", "weekly"):
        folder = reports_dir / rtype
        if not folder.exists():
            continue
        files = sorted(folder.glob("*.md"), reverse=True)[:limit_each]
        for f in files:
            content = f.read_text(encoding="utf-8")
            first_h1 = next((ln.lstrip("# ").strip() for ln in content.splitlines() if ln.startswith("# ")), f.stem)
            collected.append({
                "id": f"{rtype}-{f.stem}",
                "type": rtype,
                "date": f.stem,
                "title": first_h1,
                "filename": f.name,
                "markdown": content,
            })
    return collected


def build_dashboard_bundle(
    all_items: list[dict[str, Any]],
    source_statuses: list[dict[str, Any]],
    reports_dir: Path,
    docs_data_dir: Path,
    now_local: datetime,
    summarizer_mode: str,
    notion_status: str,
) -> Path:
    docs_data_dir.mkdir(parents=True, exist_ok=True)
    articles_dir = docs_data_dir / "articles"
    articles_dir.mkdir(parents=True, exist_ok=True)

    counts = {"google_ai_pro": 0, "claude_pro": 0, "ai_industry": 0}
    for it in all_items:
        cat = it.get("category", "ai_industry")
        counts[cat] = counts.get(cat, 0) + 1

    # Write per-article Traditional Chinese reader JSON files for fast on-demand loading
    visible_items = all_items[:300]
    active_ids: set[str] = set()
    for it in visible_items:
        content_zh = (it.get("content_zh") or "").strip()
        if content_zh:
            active_ids.add(it["id"])
            article_payload = {
                "id": it["id"],
                "title": it["title"],
                "title_zh": it.get("title_zh") or it["title"],
                "url": it["url"],
                "published_at": it["published_at"],
                "source_name": it["source_name"],
                "category": it["category"],
                "tags": it.get("tags", []),
                "summary": it.get("summary", ""),
                "content_zh": content_zh,
            }
            (articles_dir / f"{it['id']}.json").write_text(
                json.dumps(article_payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

    # Clean up old article files no longer in visible window
    for old_file in articles_dir.glob("*.json"):
        if old_file.stem not in active_ids:
            old_file.unlink(missing_ok=True)

    bundle = {
        "generated_at": now_local.isoformat(),
        "summarizer_mode": summarizer_mode,
        "notion_status": notion_status,
        "stats": {
            "total": len(all_items),
            "google_ai_pro": counts["google_ai_pro"],
            "claude_pro": counts["claude_pro"],
            "ai_industry": counts["ai_industry"],
        },
        "sources": source_statuses,
        "reports": _collect_existing_reports(reports_dir),
        "items": [
            {
                "id": it["id"],
                "title": it["title"],
                "title_zh": it.get("title_zh") or it["title"],
                "url": it["url"],
                "published_at": it["published_at"],
                "source_name": it["source_name"],
                "category": it["category"],
                "tags": it.get("tags", []),
                "score": it.get("score", 50),
                "summary": it.get("summary", ""),
                "highlights": it.get("highlights", []),
                "has_article": it["id"] in active_ids,
            }
            for it in visible_items
        ],
    }
    out_path = docs_data_dir / "dashboard.json"
    out_path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_path
