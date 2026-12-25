"""Eastmoney HK F10 core company financial news and latest quarterly fundamentals fetcher."""

from __future__ import annotations

import datetime as dt
import json
import urllib.request
from typing import Any

from src.radar.fetchers.news_rss import HKT

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


def fetch_eastmoney_hk_core(stock_code: str) -> dict[str, Any]:
    """Fetch curated HK stock news (gsxw) and latest quarterly metrics (zxzb)."""
    padded = str(stock_code).zfill(5)
    url = f"https://emweb.securities.eastmoney.com/PC_HKF10/CoreReading/PageAjax?code={padded}"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Referer": "https://emweb.securities.eastmoney.com/",
        },
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        payload = json.loads(resp.read().decode("utf-8", errors="replace"))

    # 1. Curated stock-specific financial news
    news_items: list[dict[str, Any]] = []
    gsxw_items = ((payload.get("gsxw") or {}).get("data") or {}).get("items") or []
    for it in gsxw_items:
        title = (it.get("title") or "").strip()
        code = (it.get("code") or "").strip()
        ts_ms = it.get("showDateTime") or it.get("publishDate") or 0
        if not title or not code:
            continue
        pub_dt = (
            dt.datetime.fromtimestamp(ts_ms / 1000.0, tz=dt.timezone.utc).astimezone(HKT)
            if ts_ms
            else None
        )
        news_items.append(
            {
                "title": title,
                "url": f"https://finance.eastmoney.com/a/{code}.html",
                "source": "东方财富网",
                "feed_name": "东方财富港股核心资讯",
                "lang": "zh-CN",
                "published_dt": pub_dt,
                "summary": "",
            }
        )

    # 2. Latest quarterly fundamentals summary (zxzb)
    zxzb = payload.get("zxzb") or {}
    fundamentals: dict[str, Any] | None = None
    if isinstance(zxzb, dict) and zxzb:
        fundamentals = {
            "report_note": (zxzb.get("bgrqsm") or "").replace("数据说明：", "").strip(),
            "eps_rmb": zxzb.get("mgsy"),
            "bps_rmb": zxzb.get("mgjzc"),
            "operating_cf_per_share": zxzb.get("mgjyxjl"),
        }

    return {
        "news": news_items,
        "fundamentals": fundamentals,
    }
