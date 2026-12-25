"""Tencent Finance HKEX market quote, Kline, and share buyback fetcher."""

from __future__ import annotations

import json
import re
import urllib.request
from typing import Any

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


def _http_get(url: str, timeout: int = 15) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _to_float(val: Any, default: float | None = None) -> float | None:
    try:
        if val is None or val == "":
            return default
        return float(val)
    except (ValueError, TypeError):
        return default


def parse_buyback_text(text: str) -> dict[str, Any] | None:
    """Parse Tencent Kline HGcontent like '回购200.00万股，均价24.099港元'."""
    if not text or "回购" not in text:
        return None
    shares_match = re.search(r"回购\s*([\d.]+)\s*(万|亿)?股", text)
    price_match = re.search(r"均价\s*([\d.]+)\s*(?:港元|港币|HKD)?", text)
    if not shares_match:
        return {"text": text.strip()}

    raw_shares = float(shares_match.group(1))
    unit = shares_match.group(2) or ""
    if unit == "亿":
        shares_wan = raw_shares * 10000.0
    elif unit == "万":
        shares_wan = raw_shares
    else:
        shares_wan = raw_shares / 10000.0

    avg_price = float(price_match.group(1)) if price_match else None
    amount_yi = (
        round((shares_wan * 10000.0 * avg_price) / 1e8, 4)
        if avg_price is not None
        else None
    )
    return {
        "text": text.strip(),
        "shares_wan": round(shares_wan, 2),
        "avg_price": round(avg_price, 3) if avg_price is not None else None,
        "amount_hkd_yi": amount_yi,
    }


def parse_tencent_quote_line(line: str) -> dict[str, Any] | None:
    """Parse one `v_hk01810="..."` line returned by qt.gtimg.cn."""
    if '="' not in line:
        return None
    key_part, rest = line.split('="', 1)
    symbol = key_part.removeprefix("v_").strip()
    payload = rest.rstrip('"; \r\n')
    parts = payload.split("~")
    if len(parts) < 38:
        return None

    price = _to_float(parts[3])
    prev_close = _to_float(parts[4])
    high_52w = _to_float(parts[48]) if len(parts) > 48 else None
    low_52w = _to_float(parts[49]) if len(parts) > 49 else None
    turnover_hkd = _to_float(parts[37])

    pos_52w = None
    drawdown_52w = None
    if price is not None and high_52w and low_52w and high_52w > low_52w:
        pos_52w = round(((price - low_52w) / (high_52w - low_52w)) * 100.0, 1)
        drawdown_52w = round(((price - high_52w) / high_52w) * 100.0, 2)

    return {
        "symbol": symbol,
        "name": parts[1],
        "code": parts[2],
        "price": price,
        "prev_close": prev_close,
        "open": _to_float(parts[5]),
        "high": _to_float(parts[33]),
        "low": _to_float(parts[34]),
        "change": _to_float(parts[31]),
        "change_pct": _to_float(parts[32]),
        "volume": _to_float(parts[36]),
        "turnover_hkd": turnover_hkd,
        "turnover_yi": round(turnover_hkd / 1e8, 2) if turnover_hkd else None,
        "pe_ttm": _to_float(parts[39]) if len(parts) > 39 else None,
        "amplitude_pct": _to_float(parts[43]) if len(parts) > 43 else None,
        "float_cap_yi": _to_float(parts[44]) if len(parts) > 44 else None,
        "market_cap_yi": _to_float(parts[45]) if len(parts) > 45 else None,
        "english_name": parts[46] if len(parts) > 46 else "",
        "high_52w": high_52w,
        "low_52w": low_52w,
        "position_52w_pct": pos_52w,
        "drawdown_52w_pct": drawdown_52w,
        "quote_time": parts[30].replace("/", "-") if parts[30] else "",
    }


def fetch_quotes(symbols: list[str]) -> dict[str, dict[str, Any]]:
    """Fetch snapshot quotes for one or more Tencent symbols."""
    url = f"https://qt.gtimg.cn/q={','.join(symbols)}"
    raw = _http_get(url).decode("gbk", errors="replace")
    result: dict[str, dict[str, Any]] = {}
    for line in raw.strip().splitlines():
        parsed = parse_tencent_quote_line(line)
        if parsed:
            result[parsed["symbol"]] = parsed
    return result


def fetch_kline(symbol: str, days: int = 60) -> list[dict[str, Any]]:
    """Fetch daily HKEX forward-adjusted Kline including buyback events."""
    url = (
        f"https://web.ifzq.gtimg.cn/appstock/app/hkfqkline/get"
        f"?param={symbol},day,,,{days},qfq"
    )
    payload = json.loads(_http_get(url).decode("utf-8", errors="replace"))
    stock_node = payload.get("data", {}).get(symbol, {})
    rows = stock_node.get("qfqday") or stock_node.get("day") or []

    parsed_rows: list[dict[str, Any]] = []
    prev_close: float | None = None
    for row in rows:
        if len(row) < 6:
            continue
        date_str = str(row[0])
        open_p = _to_float(row[1])
        close_p = _to_float(row[2])
        high_p = _to_float(row[3])
        low_p = _to_float(row[4])
        volume = _to_float(row[5])
        turnover_wan = _to_float(row[8]) if len(row) > 8 else None
        turnover_yi = round(turnover_wan / 10000.0, 2) if turnover_wan is not None else None

        change_pct = None
        if prev_close and close_p is not None:
            change_pct = round(((close_p - prev_close) / prev_close) * 100.0, 2)
        prev_close = close_p

        buyback = None
        if len(row) > 6 and isinstance(row[6], dict):
            hg = row[6].get("HGcontent")
            if hg:
                buyback = parse_buyback_text(str(hg))

        parsed_rows.append(
            {
                "date": date_str,
                "open": open_p,
                "close": close_p,
                "high": high_p,
                "low": low_p,
                "volume": volume,
                "turnover_yi": turnover_yi,
                "change_pct": change_pct,
                "buyback": buyback,
            }
        )
    return parsed_rows


def _period_return(kline: list[dict[str, Any]], lookback: int) -> float | None:
    if len(kline) <= lookback:
        return None
    latest = kline[-1].get("close")
    past = kline[-(lookback + 1)].get("close")
    if not latest or not past:
        return None
    return round(((latest - past) / past) * 100.0, 2)


def summarize_buybacks(
    kline: list[dict[str, Any]],
    current_price: float | None,
    window_days: int = 30,
) -> dict[str, Any]:
    """Summarize share buybacks over the recent N trading days."""
    window = kline[-window_days:] if len(kline) > window_days else kline
    events: list[dict[str, Any]] = []
    total_shares_wan = 0.0
    total_amount_yi = 0.0
    weighted_num = 0.0
    weighted_den = 0.0

    for row in window:
        bb = row.get("buyback")
        if not bb:
            continue
        shares_wan = bb.get("shares_wan") or 0.0
        avg_price = bb.get("avg_price")
        amount_yi = bb.get("amount_hkd_yi") or 0.0
        total_shares_wan += shares_wan
        total_amount_yi += amount_yi
        if avg_price and shares_wan:
            weighted_num += avg_price * shares_wan
            weighted_den += shares_wan
        events.append(
            {
                "date": row["date"],
                "close": row.get("close"),
                "shares_wan": shares_wan,
                "avg_price": avg_price,
                "amount_hkd_yi": round(amount_yi, 3) if amount_yi else None,
                "text": bb.get("text", ""),
            }
        )

    weighted_avg = round(weighted_num / weighted_den, 3) if weighted_den > 0 else None
    vs_current_pct = None
    if weighted_avg and current_price:
        vs_current_pct = round(((current_price - weighted_avg) / weighted_avg) * 100.0, 2)

    events.reverse()
    return {
        "window_trading_days": len(window),
        "count": len(events),
        "total_shares_wan": round(total_shares_wan, 2),
        "total_amount_hkd_yi": round(total_amount_yi, 2),
        "weighted_avg_price": weighted_avg,
        "vs_current_pct": vs_current_pct,
        "latest_date": events[0]["date"] if events else None,
        "items": events,
    }


def fetch_market_data(market_cfg: dict[str, Any]) -> dict[str, Any]:
    """Fetch complete market snapshot, benchmarks, Kline, and buybacks."""
    symbol = market_cfg["symbol"]
    benchmarks_cfg = market_cfg.get("benchmarks", [])
    kline_days = int(market_cfg.get("kline_days", 60))

    all_symbols = [symbol] + [b["symbol"] for b in benchmarks_cfg]
    quotes = fetch_quotes(all_symbols)
    main_quote = quotes.get(symbol, {})
    main_kline = fetch_kline(symbol, days=kline_days)

    current_price = main_quote.get("price") or (
        main_kline[-1]["close"] if main_kline else None
    )

    ret_5d = _period_return(main_kline, 5)
    ret_20d = _period_return(main_kline, 20)
    ret_60d = _period_return(main_kline, min(59, len(main_kline) - 1)) if len(main_kline) > 20 else None

    # Turnover heat ratios
    turnovers = [r["turnover_yi"] for r in main_kline if r.get("turnover_yi")]
    latest_turnover = main_quote.get("turnover_yi") or (turnovers[-1] if turnovers else None)
    avg_5d_turnover = (
        round(sum(turnovers[-6:-1]) / len(turnovers[-6:-1]), 2)
        if len(turnovers) >= 6
        else None
    )
    avg_20d_turnover = (
        round(sum(turnovers[-21:-1]) / len(turnovers[-21:-1]), 2)
        if len(turnovers) >= 21
        else (round(sum(turnovers[:-1]) / len(turnovers[:-1]), 2) if len(turnovers) > 1 else None)
    )
    turnover_ratio_5d = (
        round(latest_turnover / avg_5d_turnover, 2)
        if latest_turnover and avg_5d_turnover
        else None
    )
    turnover_ratio_20d = (
        round(latest_turnover / avg_20d_turnover, 2)
        if latest_turnover and avg_20d_turnover
        else None
    )

    benchmarks_out: list[dict[str, Any]] = []
    for bench in benchmarks_cfg:
        bsym = bench["symbol"]
        bquote = quotes.get(bsym, {})
        try:
            bkline = fetch_kline(bsym, days=30)
        except Exception:
            bkline = []
        b_5d = _period_return(bkline, 5)
        b_20d = _period_return(bkline, 20)
        benchmarks_out.append(
            {
                "symbol": bsym,
                "display_symbol": bench.get("display_symbol", bsym),
                "name": bench.get("name", bquote.get("name", bsym)),
                "price": bquote.get("price"),
                "change": bquote.get("change"),
                "change_pct": bquote.get("change_pct"),
                "return_5d_pct": b_5d,
                "return_20d_pct": b_20d,
                "alpha_1d_pct": (
                    round(main_quote["change_pct"] - bquote["change_pct"], 2)
                    if main_quote.get("change_pct") is not None
                    and bquote.get("change_pct") is not None
                    else None
                ),
                "alpha_5d_pct": (
                    round(ret_5d - b_5d, 2)
                    if ret_5d is not None and b_5d is not None
                    else None
                ),
                "alpha_20d_pct": (
                    round(ret_20d - b_20d, 2)
                    if ret_20d is not None and b_20d is not None
                    else None
                ),
            }
        )

    buybacks_30d = summarize_buybacks(main_kline, current_price, window_days=30)
    buybacks_60d = summarize_buybacks(main_kline, current_price, window_days=60)

    return {
        "display_symbol": market_cfg.get("display_symbol", symbol),
        "currency": market_cfg.get("currency", "HKD"),
        "quote": main_quote,
        "returns": {
            "d5_pct": ret_5d,
            "d20_pct": ret_20d,
            "d60_pct": ret_60d,
        },
        "turnover": {
            "latest_yi": latest_turnover,
            "avg_5d_yi": avg_5d_turnover,
            "avg_20d_yi": avg_20d_turnover,
            "ratio_5d": turnover_ratio_5d,
            "ratio_20d": turnover_ratio_20d,
        },
        "benchmarks": benchmarks_out,
        "buybacks_30d": buybacks_30d,
        "buybacks_60d": buybacks_60d,
        "kline_30d": main_kline[-30:],
    }
