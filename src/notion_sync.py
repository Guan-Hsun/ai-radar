"""Sync Daily/Weekly AI Radar reports to Notion via the official REST API (zero external deps)."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

NOTION_API_BASE = "https://api.notion.com/v1"
NOTION_VERSION = "2022-06-28"


def _rich_text(text: str, link_url: str | None = None, bold: bool = False) -> dict[str, Any]:
    obj: dict[str, Any] = {
        "type": "text",
        "text": {"content": text[:1900]},
    }
    if link_url:
        obj["text"]["link"] = {"url": link_url}
    if bold:
        obj["annotations"] = {"bold": True}
    return obj


def _heading2(text: str) -> dict[str, Any]:
    return {"object": "block", "type": "heading_2", "heading_2": {"rich_text": [_rich_text(text)]}}


def _callout(text: str, emoji: str = "📡") -> dict[str, Any]:
    return {
        "object": "block",
        "type": "callout",
        "callout": {
            "rich_text": [_rich_text(text)],
            "icon": {"type": "emoji", "emoji": emoji},
        },
    }


def _bullet_item(item: dict[str, Any]) -> dict[str, Any]:
    tags = " ".join(f"[{t}]" for t in item.get("tags", []))
    display_title = item.get("title_zh") or item["title"]
    rich = [
        _rich_text(display_title, link_url=item["url"], bold=True),
        _rich_text(f"  — {item['source_name']} {tags}"),
    ]
    if item.get("summary"):
        rich.append(_rich_text(f"\n{item['summary'][:240]}"))
    return {
        "object": "block",
        "type": "bulleted_list_item",
        "bulleted_list_item": {"rich_text": rich},
    }


def _build_report_blocks(report: dict[str, Any]) -> list[dict[str, Any]]:
    counts = report.get("counts", {})
    groups = report.get("groups", {})
    blocks: list[dict[str, Any]] = [
        _callout(
            f"🔵 Google AI Pro：{counts.get('google_ai_pro', 0)} 則 ｜ "
            f"🟠 Claude Pro：{counts.get('claude_pro', 0)} 則 ｜ "
            f"🌐 AI 圈重大資訊：{counts.get('ai_industry', 0)} 則",
            emoji="📡" if report["type"] == "daily" else "📊",
        ),
    ]

    sections = [
        ("🔵 Google AI Pro 重點更新", groups.get("google_ai_pro", [])[:15]),
        ("🟠 Claude Pro 重點更新", groups.get("claude_pro", [])[:15]),
        ("🌐 AI 圈重大資訊", groups.get("ai_industry", [])[:12]),
    ]

    for heading, items in sections:
        blocks.append(_heading2(heading))
        if items:
            for it in items:
                blocks.append(_bullet_item(it))
        else:
            blocks.append({
                "object": "block",
                "type": "paragraph",
                "paragraph": {"rich_text": [_rich_text("本期尚無此分類的新動態。")]},
            })
        blocks.append({"object": "block", "type": "divider", "divider": {}})

    # Notion API accepts up to 100 blocks per create-page request
    return blocks[:95]


def _notion_request(method: str, path: str, token: str, body: dict[str, Any]) -> dict[str, Any]:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        f"{NOTION_API_BASE}{path}",
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Notion-Version": NOTION_VERSION,
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def sync_report_to_notion(report: dict[str, Any]) -> tuple[bool, str]:
    """
    Push a generated daily/weekly report to Notion.
    Supports either:
      - NOTION_DATABASE_ID (creates a database entry with Name property)
      - NOTION_PARENT_PAGE_ID (creates a child page under the given page)
    """
    token = os.environ.get("NOTION_TOKEN", "").strip()
    database_id = os.environ.get("NOTION_DATABASE_ID", "").strip()
    parent_page_id = os.environ.get("NOTION_PARENT_PAGE_ID", "").strip()

    if not token or (not database_id and not parent_page_id):
        return False, "skipped (NOTION_TOKEN / NOTION_DATABASE_ID 未設定)"

    blocks = _build_report_blocks(report)
    if database_id:
        title_prop = os.environ.get("NOTION_TITLE_PROPERTY", "Name").strip() or "Name"
        counts = report.get("counts", {})
        payload: dict[str, Any] = {
            "parent": {"database_id": database_id},
            "properties": {
                title_prop: {"title": [_rich_text(report["title"])]},
                "類型": {"select": {"name": "日報" if report["type"] == "daily" else "週報"}},
                "日期": {"date": {"start": report["date"]}},
                "Google AI Pro": {"number": int(counts.get("google_ai_pro", 0))},
                "Claude Pro": {"number": int(counts.get("claude_pro", 0))},
                "AI 圈重大資訊": {"number": int(counts.get("ai_industry", 0))},
            },
            "children": blocks,
        }
    else:
        payload = {
            "parent": {"page_id": parent_page_id},
            "icon": {"type": "emoji", "emoji": "📡" if report["type"] == "daily" else "📊"},
            "properties": {
                "title": {"title": [_rich_text(report["title"])]},
            },
            "children": blocks,
        }

    try:
        created = _notion_request("POST", "/pages", token, payload)
        return True, f"synced ({created.get('url', created.get('id', 'ok'))})"
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")[:240]
        return False, f"error HTTP {exc.code}: {err_body}"
    except (urllib.error.URLError, OSError) as exc:
        return False, f"error: {exc}"
