"""CLI entry point for Too Radar multi-topic aggregation, AI brief, push alerts, and site build."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

from src.radar.analyzers.ai_brief import generate_ai_brief
from src.radar.analyzers.heat import analyze_heat
from src.radar.analyzers.storage import save_topic_snapshot, sync_web_assets, write_json
from src.radar.fetchers.eastmoney_hk import fetch_eastmoney_hk_core
from src.radar.fetchers.hkex_filings import fetch_hkex_filings
from src.radar.fetchers.news_rss import HKT, fetch_news_items
from src.radar.fetchers.southbound import fetch_southbound_data
from src.radar.fetchers.tencent_hk import fetch_market_data
from src.radar.notifiers.push import dispatch_notifications


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _load_previous_snapshot(docs_dir: Path, topic_id: str) -> dict[str, Any] | None:
    latest_path = docs_dir / "data" / topic_id / "latest.json"
    if not latest_path.exists():
        return None
    try:
        return load_json(latest_path)
    except Exception:
        return None


def run_topic(
    topic_cfg: dict[str, Any],
    now_hkt: dt.datetime,
    previous_snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run all enabled fetchers, analyzers, and AI brief for a single configured topic."""
    topic_id = topic_cfg["id"]
    warnings: list[str] = []

    market_data: dict[str, Any] | None = None
    market_cfg = topic_cfg.get("market")
    if market_cfg and market_cfg.get("provider") == "tencent_hk":
        try:
            market_data = fetch_market_data(market_cfg)
        except Exception as exc:
            warnings.append(f"行情抓取失败: {exc}")

    southbound_data: dict[str, Any] | None = None
    southbound_cfg = topic_cfg.get("southbound")
    if southbound_cfg and southbound_cfg.get("provider") == "eastmoney_southbound":
        try:
            southbound_data = fetch_southbound_data(southbound_cfg)
        except Exception as exc:
            warnings.append(f"南向资金抓取失败: {exc}")

    filings: list[dict[str, Any]] = []
    filings_cfg = topic_cfg.get("filings")
    if filings_cfg and filings_cfg.get("provider") == "hkexnews":
        try:
            filings = fetch_hkex_filings(filings_cfg, now_hkt)
        except Exception as exc:
            warnings.append(f"披露易公告抓取失败: {exc}")

    extra_news: list[dict[str, Any]] = []
    fundamentals: dict[str, Any] | None = None
    em_hk_cfg = topic_cfg.get("eastmoney_hk")
    if em_hk_cfg and em_hk_cfg.get("stock_code"):
        try:
            em_core = fetch_eastmoney_hk_core(str(em_hk_cfg["stock_code"]))
            extra_news = em_core.get("news") or []
            fundamentals = em_core.get("fundamentals")
        except Exception as exc:
            warnings.append(f"东方财富核心资讯抓取失败: {exc}")

    news_items: list[dict[str, Any]] = []
    feed_statuses: list[dict[str, Any]] = []
    if topic_cfg.get("news"):
        try:
            news_items, feed_statuses = fetch_news_items(
                topic_cfg, now_hkt, extra_raw_items=extra_news
            )
        except Exception as exc:
            warnings.append(f"资讯抓取失败: {exc}")

    heat = analyze_heat(
        market=market_data,
        filings=filings,
        news_items=news_items,
        topic_cfg=topic_cfg,
        now_hkt=now_hkt,
        southbound=southbound_data,
    )

    snapshot: dict[str, Any] = {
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
        "southbound": southbound_data,
        "fundamentals": fundamentals,
        "heat": heat,
        "filings": filings,
        "news": news_items,
        "feed_statuses": feed_statuses,
        "warnings": warnings,
    }

    prev_ai = (previous_snapshot or {}).get("ai_brief")
    snapshot["ai_brief"] = generate_ai_brief(snapshot, now_hkt, previous_brief=prev_ai)
    return snapshot


def build_all(
    root_dir: Path,
    sync_assets_only: bool = False,
    notify_mode: str = "none",
) -> dict[str, Any]:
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

    repo_slug = site_cfg.get("repo", "toozhuang/too-radar")
    owner, repo_name = repo_slug.split("/", 1) if "/" in repo_slug else ("toozhuang", "too-radar")
    site_url = f"https://{owner}.github.io/{repo_name}/"

    manifest_topics: list[dict[str, Any]] = []
    for tcfg in topics_cfg:
        tid = tcfg["id"]
        print(f"[Too Radar] Updating topic: {tid} ({tcfg['name']})...")
        prev_snap = _load_previous_snapshot(docs_dir, tid)
        snapshot = run_topic(tcfg, now_hkt, previous_snapshot=prev_snap)

        # Evaluate and optionally dispatch push notifications
        alert_state_path = docs_dir / "data" / tid / "alert_state.json"
        notify_result = dispatch_notifications(
            snapshot=snapshot,
            topic_cfg=tcfg,
            state_path=alert_state_path,
            site_url=f"{site_url}#topic={tid}",
            mode=notify_mode,
        )
        snapshot["alert_summary"] = {
            "configured_channels": notify_result["configured_channels"],
            "alerts_detected": notify_result["alerts_detected"],
            "sent_channels": notify_result["sent_channels"],
        }

        dates = save_topic_snapshot(docs_dir, tid, date_str, snapshot)

        quote = (snapshot.get("market") or {}).get("quote") or {}
        heat = snapshot.get("heat") or {}
        sb = snapshot.get("southbound") or {}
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
                "southbound_ratio_pct": sb.get("ratio_pct"),
                "news_count": len(snapshot.get("news") or []),
                "updated_at": snapshot["updated_at"],
                "available_dates": dates,
            }
        )
        ai_status = (snapshot.get("ai_brief") or {}).get("status")
        print(
            f"  -> OK: price={quote.get('price')} ({quote.get('change_pct')}%), "
            f"sb={sb.get('ratio_pct')}%, heat={heat.get('score')}/100, "
            f"news={len(snapshot.get('news') or [])}, filings={len(snapshot.get('filings') or [])}, "
            f"ai={ai_status}, push_sent={notify_result['sent_channels']}"
        )
        if snapshot["warnings"]:
            print(f"  -> Warnings: {snapshot['warnings']}")
        if notify_result["errors"]:
            print(f"  -> Push errors: {notify_result['errors']}")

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
    parser.add_argument(
        "--notify-mode",
        choices=("none", "auto", "urgent", "digest", "force"),
        default="none",
        help="Notification dispatch mode (default: none).",
    )
    args = parser.parse_args(argv)
    build_all(args.root, sync_assets_only=args.assets_only, notify_mode=args.notify_mode)
    return 0


if __name__ == "__main__":
    sys.exit(main())
