"""Pluggable summarizer + Traditional Chinese translator (zero-key by default, optional Gemini API)."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any

from translator import is_mostly_chinese, translate_batch_zh_tw


def _rule_summarize_raw(item: dict[str, Any]) -> tuple[str, list[str]]:
    raw = (item.get("raw_summary") or "").strip()
    if not raw:
        tags_str = "、".join(item.get("tags", []))
        return f"來自 {item['source_name']} 的最新更新（{tags_str}），點擊原文查看完整內容。", []

    lines = [ln.strip(" -*•\t") for ln in raw.splitlines() if len(ln.strip()) > 12]
    highlights: list[str] = []
    for ln in lines:
        if ln.startswith("#"):
            continue
        cleaned = re.sub(r"\s+", " ", ln).strip()
        if cleaned and cleaned not in highlights:
            highlights.append(cleaned[:180] + ("…" if len(cleaned) > 180 else ""))
        if len(highlights) >= 3:
            break

    compact = re.sub(r"\s+", " ", raw).strip()
    if len(compact) > 240:
        cut = compact[:240]
        last_sep = max(cut.rfind("."), cut.rfind("。"), cut.rfind(" "))
        summary = (cut[:last_sep] if last_sep > 120 else cut).strip() + "…"
    else:
        summary = compact

    return summary, highlights


def _gemini_summarize(item: dict[str, Any], api_key: str) -> tuple[str, str, list[str]] | None:
    """Optional Gemini API summarizer (activated only when GEMINI_API_KEY is set)."""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
    prompt = (
        "請用繁體中文精簡翻譯並整理這則 AI 更新，回傳 JSON："
        "{\"title_zh\": \"繁體中文標題\", \"summary\": \"70字內繁中重點\", \"highlights\": [\"要點1\", \"要點2\"]}。\n"
        f"分類: {item['category']}\n標題: {item['title']}\n內容: {item.get('raw_summary', '')[:900]}"
    )
    payload = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json"},
    }).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        parsed = json.loads(text)
        return (
            str(parsed.get("title_zh", "")).strip(),
            str(parsed.get("summary", "")).strip(),
            [str(h).strip() for h in parsed.get("highlights", [])][:3],
        )
    except (urllib.error.URLError, KeyError, IndexError, json.JSONDecodeError, OSError):
        return None


def summarize_items(items: list[dict[str, Any]], max_ai_calls: int = 15) -> str:
    """Populate Traditional Chinese title_zh, summary, and highlights in place."""
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    mode = "gemini-zh-TW" if gemini_key else "rule+translate-zh-TW"
    ai_used = 0

    need_title_tr: list[dict[str, Any]] = []
    need_summary_tr: list[dict[str, Any]] = []

    for item in items:
        if not item.get("summary"):
            if gemini_key and ai_used < max_ai_calls:
                res = _gemini_summarize(item, gemini_key)
                if res and res[1]:
                    item["title_zh"] = res[0] or item["title"]
                    item["summary"] = res[1]
                    item["highlights"] = res[2]
                    ai_used += 1
                    continue
            item["summary"], item["highlights"] = _rule_summarize_raw(item)

        if not item.get("title_zh") or not is_mostly_chinese(item["title_zh"]):
            if is_mostly_chinese(item["title"]):
                item["title_zh"] = item["title"]
            else:
                need_title_tr.append(item)

        if item.get("summary") and not is_mostly_chinese(item["summary"]):
            need_summary_tr.append(item)

    if need_title_tr:
        translated_titles = translate_batch_zh_tw([it["title"] for it in need_title_tr], chunk_size=14)
        for it, tr in zip(need_title_tr, translated_titles):
            it["title_zh"] = tr

    if need_summary_tr:
        translated_summaries = translate_batch_zh_tw([it["summary"] for it in need_summary_tr], chunk_size=8)
        for it, tr in zip(need_summary_tr, translated_summaries):
            it["summary"] = tr

    # Translate full article bodies into Traditional Chinese paragraphs for top recent items
    body_targets: list[tuple[dict[str, Any], list[str]]] = []
    for item in items[:60]:
        if item.get("content_zh") and is_mostly_chinese(item["content_zh"]):
            continue
        source_body = (item.get("full_text") or item.get("raw_summary") or "").strip()
        if len(source_body) < 120:
            continue
        paras = [p.strip() for p in re.split(r"\n{2,}", source_body) if len(p.strip()) >= 15][:16]
        if not paras:
            continue
        if is_mostly_chinese(source_body):
            item["content_zh"] = "\n\n".join(paras)
        else:
            body_targets.append((item, paras))
        if len(body_targets) >= 24:
            break

    if body_targets:
        flat_paras: list[str] = []
        slices: list[tuple[dict[str, Any], int, int]] = []
        for item, paras in body_targets:
            start = len(flat_paras)
            flat_paras.extend(paras)
            slices.append((item, start, len(flat_paras)))

        translated_paras = translate_batch_zh_tw(flat_paras, chunk_size=6, max_workers=6)
        for item, start, end in slices:
            joined = "\n\n".join(p for p in translated_paras[start:end] if p)
            if joined and is_mostly_chinese(joined):
                item["content_zh"] = joined

    return mode
