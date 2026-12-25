"""CLI entry point for Too Radar multi-topic aggregation and site build."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

from src.radar.analyzers.heat import analyze_heat
from src.radar.analyzers.storage import save_topic_snapshot, sync_web_assets, write_json
from src.radar.fetchers.hkex_filings import fetch_hkex_filings
from src.radar.fetchers.news_rss import HKT, fetch_news_items
from src.radar.fetchers.tencent_hk import fetch_market_data


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def run_topic(topic_cfg: dict[str, Any], now_hkt: dt.datetime) -> dict[str, Any]:
    """Run all enabled fetchers and analyzers for a single configured topic."""
    topic_id = topic_cfg["id"]
    warnings: list[str] = []

    market_data: dict[str, Any] | None = None
    market_cfg = topic_cfg.get("market")
    if market_cfg and market_cfg.get("provider") == "tencent_hk":
        try:
            market_data = fetch_market_data(market_cfg)
        except Exception as exc:
            warnings.append(f"行情抓取失败: {exc}")

    filings: list[dict[str, Any]] = []
    filings_cfg = topic_cfg.get("filings")
    if filings_cfg and filings_cfg.get("provider") == "hkexnews":
        try:
            filings = fetch_hkex_filings(filings_cfg, now_hkt)
        except Exception as exc:
            warnings.append(f"披露易公告抓取失败: {exc}")

    news_items: list[dict[str, Any]] = []
    feed_statuses: list[dict[str, Any]] = []
    if topic_cfg.get("news"):
        try:
            news_items, feed_statuses = fetch_news_items(topic_cfg, now_hkt)
        except Exception as exc:
            warnings.append(f"资讯抓取失败: {exc}")

    heat = analyze_heat(
        market=market_data,
        filings=filings,
        news_items=news_items,
        topic_cfg=topic_cfg,
        now_hkt=now_hkt,
    )

    return {
        "topic": {
            "id": topic_id,
            "name": topic_cfg["name"],
            "short_name": topic_cfg.get("short_name", topic_cfg["name"]),
            "subtitle": topic_cfg.get("subtitle", ""),
            "accent": topic_cfg.get("accent", "#e05a2b"),
        },
        "updated_at": now_hkt.strftime("%Y-%m-%d %H:%M HKT"),
        "updated_iso": now_hkt.isoformat(),
        "date": now_hkt.strftime("%Y-%m-%d"),
        "market": market_data,
        "heat": heat,
        "filings": filings,
        "news": news_items,
        "feed_statuses": feed_statuses,
        "warnings": warnings,
    }


def build_all(root_dir: Path, sync_assets_only: bool = False) -> dict[str, Any]:
    config_dir = root_dir / "config"
    web_dir = root_dir / "web"
    docs_dir = root_dir / "docs"

    site_cfg = load_json(config_dir / "site.json")
    if web_dir.exists():
        sync_web_assets(web_dir, docs_dir)
    if sync_assets_only:
        return {"synced": True}

    now_hkt = dt.datetime.now(tz=HKT)
    date_str = now_hkt.strftime("%Y-%m-%d")

    topic_files = sorted((config_dir / "topics").glob("*.json"))
    topics_cfg = [load_json(p) for p in topic_files]
    topics_cfg = [t for t in topics_cfg if t.get("enabled", True)]
    topics_cfg.sort(key=lambda t: int(t.get("order", 999)))

    manifest_topics: list[dict[str, Any]] = []
    for tcfg in topics_cfg:
        tid = tcfg["id"]
        print(f"[Too Radar] Updating topic: {tid} ({tcfg['name']})...")
        snapshot = run_topic(tcfg, now_hkt)
        dates = save_topic_snapshot(docs_dir, tid, date_str, snapshot)

        quote = (snapshot.get("market") or {}).get("quote") or {}
        heat = snapshot.get("heat") or {}
        manifest_topics.append(
            {
                "id": tid,
                "name": tcfg["name"],
                "short_name": tcfg.get("short_name", tcfg["name"]),
                "subtitle": tcfg.get("subtitle", ""),
                "accent": tcfg.get("accent", "#e05a2b"),
                "display_symbol": (snapshot.get("market") or {}).get("display_symbol"),
                "price": quote.get("price"),
                "change_pct": quote.get("change_pct"),
                "heat_score": heat.get("score"),
                "heat_label": heat.get("label"),
                "news_count": len(snapshot.get("news") or []),
                "updated_at": snapshot["updated_at"],
                "available_dates": dates,
            }
        )
        print(
            f"  -> OK: price={quote.get('price')} ({quote.get('change_pct')}%), "
            f"heat={heat.get('score')}/100 ({heat.get('label')}), "
            f"news={len(snapshot.get('news') or [])}, filings={len(snapshot.get('filings') or [])}"
        )
        if snapshot["warnings"]:
            print(f"  -> Warnings: {snapshot['warnings']}")

    manifest = {
        "site": site_cfg,
        "updated_at": now_hkt.strftime("%Y-%m-%d %H:%M HKT"),
        "updated_iso": now_hkt.isoformat(),
        "topics": manifest_topics,
    }
    write_json(docs_dir / "data" / "manifest.json", manifest)
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Too Radar data pipeline.")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[2],
        help="Repository root directory.",
    )
    parser.add_argument(
        "--assets-only",
        action="store_true",
        help="Only copy web/ assets into docs/ without fetching live data.",
    )
    args = parser.parse_args(argv)
    build_all(args.root, sync_assets_only=args.assets_only)
    return 0


if __name__ == "__main__":
    sys.exit(main())
