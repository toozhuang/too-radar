"""Southbound Stock Connect (港股通 / 北水) daily shareholding & flow fetcher."""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from collections import defaultdict
from typing import Any

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


def _http_get(url: str, timeout: int = 15) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Referer": "https://data.eastmoney.com/",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def aggregate_southbound_rows(raw_rows: list[dict[str, Any]], max_days: int = 30) -> dict[str, Any] | None:
    """Aggregate Shanghai (A00003) + Shenzhen (A00004) Southbound holdings by date."""
    by_date: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "date": "",
            "total_shares": 0.0,
            "ratio_pct": 0.0,
            "market_cap": 0.0,
            "sh_shares": 0.0,
            "sz_shares": 0.0,
            "close_price": None,
            "channels": set(),
        }
    )

    for row in raw_rows:
        date_str = str(row.get("HOLD_DATE") or "")[:10]
        if len(date_str) != 10:
            continue
        pcode = str(row.get("PARTICIPANT_CODE") or "")
        # Avoid double counting if duplicate rows exist for the same channel
        bucket = by_date[date_str]
        if pcode and pcode in bucket["channels"]:
            continue
        if pcode:
            bucket["channels"].add(pcode)

        shares = float(row.get("HOLD_NUM") or 0.0)
        ratio = float(row.get("HOLD_SHARES_RATIO") or 0.0)
        mcap = float(row.get("HOLD_MARKET_CAP") or 0.0)
        close_p = row.get("CLOSE_PRICE")

        bucket["date"] = date_str
        bucket["total_shares"] += shares
        bucket["ratio_pct"] += ratio
        bucket["market_cap"] += mcap
        if pcode == "A00003":
            bucket["sh_shares"] += shares
        elif pcode == "A00004":
            bucket["sz_shares"] += shares
        if close_p is not None:
            bucket["close_price"] = float(close_p)

    # Keep only dates with valid combined holdings (ascending order)
    sorted_dates = sorted(by_date.keys())
    if not sorted_dates:
        return None

    # Filter out incomplete single-channel dates if most dates have 2 channels
    max_ch = max(len(by_date[d]["channels"]) for d in sorted_dates)
    if max_ch >= 2:
        sorted_dates = [d for d in sorted_dates if len(by_date[d]["channels"]) >= 2]
    if not sorted_dates:
        return None

    series: list[dict[str, Any]] = []
    prev_shares: float | None = None
    for d in sorted_dates:
        b = by_date[d]
        total_shares = b["total_shares"]
        close_p = b["close_price"]
        delta_shares = (total_shares - prev_shares) if prev_shares is not None else 0.0
        net_shares_wan = round(delta_shares / 1e4, 2)
        est_net_flow_yi = (
            round((delta_shares * close_p) / 1e8, 3)
            if close_p is not None and prev_shares is not None
            else 0.0
        )
        prev_shares = total_shares
        series.append(
            {
                "date": d,
                "total_shares_yi": round(total_shares / 1e8, 2),
                "sh_shares_yi": round(b["sh_shares"] / 1e8, 2),
                "sz_shares_yi": round(b["sz_shares"] / 1e8, 2),
                "ratio_pct": round(b["ratio_pct"], 2),
                "market_cap_yi": round(b["market_cap"] / 1e8, 2),
                "close_price": round(close_p, 3) if close_p is not None else None,
                "net_shares_wan": net_shares_wan,
                "est_net_flow_yi": est_net_flow_yi,
            }
        )

    trimmed = series[-max_days:] if len(series) > max_days else series
    latest = trimmed[-1]

    def _window_flow(n_days: int) -> dict[str, Any]:
        subset = trimmed[-n_days:] if len(trimmed) >= n_days else trimmed
        net_wan = round(sum(x["net_shares_wan"] for x in subset), 2)
        net_yi = round(sum(x["est_net_flow_yi"] for x in subset), 2)
        ratio_delta = (
            round(trimmed[-1]["ratio_pct"] - trimmed[-(len(subset) + 1)]["ratio_pct"], 2)
            if len(trimmed) > len(subset)
            else round(trimmed[-1]["ratio_pct"] - trimmed[0]["ratio_pct"], 2)
        )
        return {
            "days": len(subset),
            "net_shares_wan": net_wan,
            "est_net_flow_yi": net_yi,
            "ratio_delta_pct": ratio_delta,
        }

    flow_1d = _window_flow(1)
    flow_5d = _window_flow(5)
    flow_20d = _window_flow(20)

    # Trend classification based on 5-day and 20-day net flow (HKD 亿)
    f5 = flow_5d["est_net_flow_yi"]
    f20 = flow_20d["est_net_flow_yi"]
    if f5 >= 3.0 and f20 >= 5.0:
        trend_label, trend_key = "北水持续加仓", "inflow_strong"
    elif f5 > 0.5 or f20 > 2.0:
        trend_label, trend_key = "北水温和流入", "inflow"
    elif f5 <= -3.0 and f20 <= -5.0:
        trend_label, trend_key = "北水持续减仓", "outflow_strong"
    elif f5 < -0.5 or f20 < -2.0:
        trend_label, trend_key = "北水温和流出", "outflow"
    else:
        trend_label, trend_key = "北水持仓平稳", "neutral"

    return {
        "latest_date": latest["date"],
        "total_shares_yi": latest["total_shares_yi"],
        "sh_shares_yi": latest["sh_shares_yi"],
        "sz_shares_yi": latest["sz_shares_yi"],
        "ratio_pct": latest["ratio_pct"],
        "market_cap_yi": latest["market_cap_yi"],
        "trend_label": trend_label,
        "trend_key": trend_key,
        "flow_1d": flow_1d,
        "flow_5d": flow_5d,
        "flow_20d": flow_20d,
        "history": trimmed,
    }


def fetch_southbound_data(southbound_cfg: dict[str, Any]) -> dict[str, Any] | None:
    """Fetch Southbound Stock Connect holding history from Eastmoney Datacenter."""
    stock_code = str(southbound_cfg["stock_code"]).zfill(5)
    days = int(southbound_cfg.get("days", 30))
    page_size = max(40, days * 2 + 12)

    url = "https://datacenter-web.eastmoney.com/api/data/v1/get?" + urllib.parse.urlencode(
        {
            "sortColumns": "HOLD_DATE",
            "sortTypes": "-1",
            "pageSize": str(page_size),
            "pageNumber": "1",
            "reportName": "RPT_MUTUAL_HOLD_DET",
            "columns": "HOLD_DATE,MARKET_CODE,PARTICIPANT_CODE,HOLD_NUM,HOLD_SHARES_RATIO,HOLD_MARKET_CAP,CLOSE_PRICE",
            "filter": f'(SECURITY_CODE="{stock_code}")',
        }
    )
    payload = json.loads(_http_get(url).decode("utf-8", errors="replace"))
    if not payload.get("success") or not payload.get("result"):
        return None
    rows = payload["result"].get("data") or []
    return aggregate_southbound_rows(rows, max_days=days)
