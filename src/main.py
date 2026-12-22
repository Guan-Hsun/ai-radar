"""Main entrypoint for AI Radar (daily / weekly / both)."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from classifier import process_and_merge_items
from fetcher import enrich_articles_full_text, fetch_all_sources
from notion_sync import sync_report_to_notion
from report_generator import build_dashboard_bundle, generate_daily_report, generate_weekly_report
from summarizer import summarize_items

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config" / "sources.json"
DATA_PATH = ROOT / "data" / "items.json"
REPORTS_DIR = ROOT / "reports"
DOCS_DATA_DIR = ROOT / "docs" / "data"


def load_json(path: Path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="AI Radar — Google AI Pro, Claude Pro & AI Industry Tracker")
    parser.add_argument("--mode", choices=["daily", "weekly", "both"], default="daily")
    parser.add_argument("--skip-notion", action="store_true", help="Skip Notion sync even if env vars are set")
    parser.add_argument("--retranslate", action="store_true", help="Force re-translation of stored items")
    args = parser.parse_args()

    config = load_json(CONFIG_PATH, {})
    settings = config.get("settings", {})
    tz_offset = int(settings.get("timezone_offset_hours", 8))
    now_utc = datetime.now(timezone.utc)
    now_local = now_utc.astimezone(timezone(timedelta(hours=tz_offset)))

    print(f"[AI Radar] Starting run ({args.mode}) at {now_local.strftime('%Y-%m-%d %H:%M')} UTC+{tz_offset}")

    fetched, statuses = fetch_all_sources(config)
    ok_sources = sum(1 for s in statuses if s["status"] == "ok")
    print(f"[AI Radar] Sources OK: {ok_sources}/{len(statuses)}, raw fetched: {len(fetched)}")
    for s in statuses:
        if s["status"] != "ok":
            print(f"  ! {s['name']} failed: {s['error']}")

    existing = load_json(DATA_PATH, [])
    if args.retranslate:
        for it in existing:
            it["title_zh"] = ""
            it["summary"] = ""
    merged, new_items = process_and_merge_items(fetched, existing, config, now_utc.isoformat())
    enriched_count = enrich_articles_full_text(merged[:40], max_fetch=24)
    summarizer_mode = summarize_items(merged)
    save_json(DATA_PATH, merged)
    print(f"[AI Radar] New items: {len(new_items)}, full-text fetched: {enriched_count}, total stored: {len(merged)}, summarizer: {summarizer_mode}")

    generated_reports = []
    if args.mode in ("daily", "both"):
        daily_rep = generate_daily_report(
            merged,
            now_local,
            tz_offset,
            int(settings.get("daily_lookback_hours", 36)),
            REPORTS_DIR,
        )
        generated_reports.append(daily_rep)
        print(f"[AI Radar] Daily report written: {daily_rep['path']}")

    if args.mode in ("weekly", "both"):
        weekly_rep = generate_weekly_report(
            merged,
            now_local,
            tz_offset,
            int(settings.get("weekly_lookback_days", 7)),
            REPORTS_DIR,
        )
        generated_reports.append(weekly_rep)
        print(f"[AI Radar] Weekly report written: {weekly_rep['path']}")

    notion_status = "skipped (--skip-notion)"
    if not args.skip_notion:
        sync_results = []
        for rep in generated_reports:
            ok, msg = sync_report_to_notion(rep)
            sync_results.append(f"{rep['type']}: {msg}")
            print(f"[AI Radar] Notion sync ({rep['type']}): {msg}")
        notion_status = " | ".join(sync_results) if sync_results else "idle"

    bundle_path = build_dashboard_bundle(
        merged,
        statuses,
        REPORTS_DIR,
        DOCS_DATA_DIR,
        now_local,
        summarizer_mode,
        notion_status,
    )
    print(f"[AI Radar] Dashboard data updated: {bundle_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
