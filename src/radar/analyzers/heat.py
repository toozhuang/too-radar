"""Multi-factor heat score, analyst rating extraction, keyword extraction, and brief synthesis."""

from __future__ import annotations

import datetime as dt
import re
from collections import Counter
from typing import Any

from src.radar.fetchers.news_rss import HKT, keyword_in_text, to_simplified_approx

BROKERS: list[tuple[str, list[str]]] = [
    ("高盛", ["高盛", "goldman sachs", "goldman"]),
    ("摩根士丹利", ["摩根士丹利", "大摩", "morgan stanley"]),
    ("摩根大通", ["摩根大通", "小摩", "jpmorgan", "jp morgan"]),
    ("花旗", ["花旗", "citigroup", "citi"]),
    ("瑞银", ["瑞银", "ubs"]),
    ("中金", ["中金", "cicc"]),
    ("汇丰", ["汇丰", "hsbc"]),
    ("美银证券", ["美银", "bofa", "bank of america"]),
    ("招银国际", ["招银", "cmbi"]),
    ("交银国际", ["交银", "bocom"]),
    ("建银国际", ["建银", "ccbi"]),
    ("里昂", ["里昂", "clsa"]),
    ("野村", ["野村", "nomura"]),
    ("富瑞", ["富瑞", "jefferies"]),
    ("大和", ["大和", "daiwa"]),
    ("星展", ["星展", "dbs"]),
    ("华泰", ["华泰", "huatai"]),
    ("中信证券", ["中信证券", "中信里昂"]),
]

RATING_ACTIONS = ["上调", "下调", "首予", "重申", "维持", "升", "降", "upgrade", "downgrade", "reiterate"]
RATING_STANCES = ["买入", "跑赢大市", "增持", "推荐", "强烈推荐", "中性", "持有", "减持", "沽售", "buy", "outperform", "overweight", "neutral"]


def _clamp(value: float, low: float = 0.0, high: float = 100.0) -> int:
    return int(round(max(low, min(high, value))))


def extract_analyst_signals(news_items: list[dict[str, Any]], max_items: int = 10) -> list[dict[str, Any]]:
    """Extract structured broker ratings and target prices mentioned in financial headlines."""
    signals: list[dict[str, Any]] = []
    for item in news_items:
        title = item.get("title") or ""
        norm = to_simplified_approx(title).lower()

        matched_broker = None
        for canonical, aliases in BROKERS:
            if any(keyword_in_text(alias, norm) for alias in aliases):
                matched_broker = canonical
                break

        has_rating_kw = any(
            kw in norm for kw in ("目标价", "评级", "研报", "target price", "rating")
        )
        if not matched_broker and not has_rating_kw:
            continue

        tp_match = re.search(
            r"(?:目标价|升至|降至|看高至|调高至|调低至|至|target\s*price\s*(?:of|to)?)\s*(?:hk\$|hkd|港元|港币)?\s*(\d+(?:\.\d+)?)\s*(?:港元|港币|元|hk\$|hkd)?",
            norm,
            flags=re.IGNORECASE,
        )
        target_price = None
        if tp_match:
            val = float(tp_match.group(1))
            if 5.0 <= val <= 500.0:
                target_price = round(val, 2)

        action = next((a for a in RATING_ACTIONS if keyword_in_text(a, norm)), "")
        stance = next((s for s in RATING_STANCES if keyword_in_text(s, norm)), "")

        signals.append(
            {
                "broker": matched_broker or "机构观点",
                "action": action,
                "stance": stance,
                "target_price_hkd": target_price,
                "title": title,
                "source": item.get("source") or "",
                "published_at": item.get("published_at") or "",
                "url": item.get("url") or "",
            }
        )
        if len(signals) >= max_items:
            break
    return signals


def extract_hot_keywords(
    news_items: list[dict[str, Any]],
    dictionary: list[str],
    top_n: int = 12,
) -> list[dict[str, Any]]:
    """Count occurrences of configured domain keywords across recent headlines."""
    counts: Counter[str] = Counter()
    for item in news_items:
        norm_title = to_simplified_approx(item.get("title", "")).lower()
        for kw in dictionary:
            if keyword_in_text(kw, norm_title):
                counts[kw] += 1
    return [
        {"keyword": kw, "count": cnt}
        for kw, cnt in counts.most_common(top_n)
        if cnt > 0
    ]


def build_daily_buzz(
    news_items: list[dict[str, Any]],
    now_hkt: dt.datetime,
    days: int = 7,
) -> list[dict[str, Any]]:
    """Count news volume per HKT calendar day over the last N days."""
    day_counts: Counter[str] = Counter()
    for item in news_items:
        d = item.get("published_date")
        if d:
            day_counts[d] += 1

    series: list[dict[str, Any]] = []
    for offset in range(days - 1, -1, -1):
        d_obj = (now_hkt - dt.timedelta(days=offset)).date()
        full_str = d_obj.strftime("%Y-%m-%d")
        series.append(
            {
                "date": d_obj.strftime("%m-%d"),
                "full_date": full_str,
                "count": int(day_counts.get(full_str, 0)),
            }
        )
    return series


def build_summary_lines(
    market: dict[str, Any] | None,
    southbound: dict[str, Any] | None,
    filings: list[dict[str, Any]],
    news_items: list[dict[str, Any]],
    heat_score: int,
    heat_label: str,
    hot_keywords: list[dict[str, Any]],
    sentiment_summary: dict[str, Any],
) -> list[str]:
    """Synthesize 4 concise Chinese insights from live structured signals."""
    lines: list[str] = []

    if market and market.get("quote"):
        q = market["quote"]
        price = q.get("price")
        chg_pct = q.get("change_pct")
        turnover_yi = market.get("turnover", {}).get("latest_yi")
        benchmarks = market.get("benchmarks", [])
        hstech = next((b for b in benchmarks if b.get("display_symbol") == "HSTECH"), None)

        if price is not None and chg_pct is not None:
            sign = "+" if chg_pct >= 0 else ""
            alpha_part = ""
            if hstech and hstech.get("alpha_1d_pct") is not None:
                a1 = hstech["alpha_1d_pct"]
                rel = "跑赢" if a1 >= 0 else "跑输"
                alpha_part = f"，当日{rel}恒生科技 {abs(a1):.2f}%"
            turn_part = f"，成交额 {turnover_yi:.2f} 亿港元" if turnover_yi else ""
            lines.append(
                f"最新收盘 {price:.2f} 港元（{sign}{chg_pct:.2f}%）{turn_part}{alpha_part}。"
            )

        bb = market.get("buybacks_30d") or {}
        if bb.get("count", 0) > 0:
            avg_p = bb.get("weighted_avg_price")
            vs_cur = bb.get("vs_current_pct")
            vs_txt = ""
            if avg_p and vs_cur is not None:
                rel = "高于" if vs_cur >= 0 else "低于"
                vs_txt = f"，现价{rel}回购均价（{avg_p:.2f} 港元）{abs(vs_cur):.2f}%"
            lines.append(
                f"近 {bb['window_trading_days']} 个交易日累计回购 {bb['count']} 次，"
                f"共 {bb['total_shares_wan']:.1f} 万股（约 {bb['total_amount_hkd_yi']:.2f} 亿港元）{vs_txt}。"
            )

    if southbound:
        f5 = (southbound.get("flow_5d") or {}).get("est_net_flow_yi", 0.0)
        f20 = (southbound.get("flow_20d") or {}).get("est_net_flow_yi", 0.0)
        sign5 = "+" if f5 >= 0 else ""
        sign20 = "+" if f20 >= 0 else ""
        lines.append(
            f"南向港股通合计持股 {southbound['total_shares_yi']:.2f} 亿股（占总股本 {southbound['ratio_pct']:.2f}%），"
            f"近 5 日估算净流向 {sign5}{f5:.2f} 亿、近 20 日 {sign20}{f20:.2f} 亿港元（{southbound['trend_label']}）。"
        )

    if news_items:
        top_kws = "、".join(k["keyword"] for k in hot_keywords[:4]) or "日常动态"
        lines.append(
            f"近 7 日收录高相关财经资讯 {len(news_items)} 条，当前雷达热度 {heat_score}/100（{heat_label}），"
            f"焦点集中在「{top_kws}」，舆情情绪{sentiment_summary['bias_label']}。"
        )
    elif filings:
        latest = filings[0]
        lines.append(
            f"港交所披露易最新公告：{latest['published_at'][:10]}《{latest['title']}》（{latest['tag_label']}）。"
        )

    return lines


def analyze_heat(
    market: dict[str, Any] | None,
    filings: list[dict[str, Any]],
    news_items: list[dict[str, Any]],
    topic_cfg: dict[str, Any],
    now_hkt: dt.datetime,
    southbound: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute composite heat score, breakdowns, sentiment, analyst signals, and buzz series."""
    daily_buzz = build_daily_buzz(news_items, now_hkt, days=7)

    # 1) News velocity & volume heat (0-100)
    cutoff_24h = now_hkt - dt.timedelta(hours=24)
    cutoff_48h = now_hkt - dt.timedelta(hours=48)
    count_24h = 0
    count_48h = 0
    for item in news_items:
        iso = item.get("published_iso")
        if not iso:
            continue
        try:
            pub_dt = dt.datetime.fromisoformat(iso).astimezone(HKT)
        except ValueError:
            continue
        if pub_dt >= cutoff_24h:
            count_24h += 1
        if pub_dt >= cutoff_48h:
            count_48h += 1

    avg_daily = len(news_items) / 7.0 if news_items else 0.0
    recent_daily_rate = max(float(count_24h), count_48h / 2.0)
    velocity_ratio = (recent_daily_rate / avg_daily) if avg_daily > 0 else 0.0
    intensity_pts = min(55.0, recent_daily_rate * 3.0)
    velocity_pts = min(45.0, velocity_ratio * 18.0)
    news_heat = _clamp(intensity_pts + velocity_pts)

    # 2) Market capital/volume heat (0-100), incorporating southbound activity if present
    volume_heat = None
    if market and market.get("quote"):
        q = market["quote"]
        t_ratio = (market.get("turnover") or {}).get("ratio_20d") or 1.0
        amp = abs(q.get("amplitude_pct") or 0.0)
        abs_chg = abs(q.get("change_pct") or 0.0)
        sb_bonus = 0.0
        if southbound:
            sb_5d_abs = abs((southbound.get("flow_5d") or {}).get("est_net_flow_yi") or 0.0)
            sb_bonus = min(15.0, sb_5d_abs * 1.5)
        volume_heat = _clamp(t_ratio * 35.0 + amp * 4.0 + abs_chg * 4.5 + sb_bonus)

    # 3) Catalyst heat: buybacks + recent HKEX filings (0-100)
    recent_filings_14d = 0
    cutoff_14d = (now_hkt - dt.timedelta(days=14)).strftime("%Y-%m-%d")
    for f in filings:
        if (f.get("published_at") or "")[:10] >= cutoff_14d:
            recent_filings_14d += 1
    bb_count_30d = ((market or {}).get("buybacks_30d") or {}).get("count", 0)
    catalyst_heat = _clamp(recent_filings_14d * 14.0 + bb_count_30d * 4.5)

    if volume_heat is not None:
        composite = _clamp(news_heat * 0.45 + volume_heat * 0.35 + catalyst_heat * 0.20)
    else:
        composite = _clamp(news_heat * 0.75 + catalyst_heat * 0.25)

    if composite >= 76:
        level, label = "hot", "高度聚焦"
    elif composite >= 56:
        level, label = "warm", "升温活跃"
    elif composite >= 31:
        level, label = "normal", "常规关注"
    else:
        level, label = "cool", "冷静观望"

    pos = sum(1 for n in news_items if n.get("sentiment") == "positive")
    neg = sum(1 for n in news_items if n.get("sentiment") == "negative")
    neu = len(news_items) - pos - neg
    total = len(news_items)
    pos_pct = round((pos / total) * 100.0, 1) if total else 0.0
    neg_pct = round((neg / total) * 100.0, 1) if total else 0.0
    net_bias = pos - neg
    if net_bias >= 3 or (total > 0 and pos_pct - neg_pct >= 12):
        bias_label = "偏暖"
    elif net_bias <= -3 or (total > 0 and neg_pct - pos_pct >= 12):
        bias_label = "偏谨慎"
    else:
        bias_label = "中性均衡"

    sentiment_summary = {
        "positive": pos,
        "neutral": neu,
        "negative": neg,
        "total": total,
        "positive_pct": pos_pct,
        "negative_pct": neg_pct,
        "bias_label": bias_label,
    }

    cat_counter: Counter[str] = Counter()
    for item in news_items:
        for cid in item.get("category_ids", []):
            cat_counter[cid] += 1
    category_counts = [
        {"id": c["id"], "label": c["label"], "count": int(cat_counter.get(c["id"], 0))}
        for c in topic_cfg.get("categories", [])
    ]
    if cat_counter.get("general", 0) > 0:
        category_counts.append(
            {"id": "general", "label": "其他动态", "count": int(cat_counter["general"])}
        )

    hot_keywords = extract_hot_keywords(
        news_items,
        topic_cfg.get("hot_keywords_dictionary", []),
        top_n=12,
    )
    analyst_signals = extract_analyst_signals(news_items, max_items=10)

    summary_lines = build_summary_lines(
        market=market,
        southbound=southbound,
        filings=filings,
        news_items=news_items,
        heat_score=composite,
        heat_label=label,
        hot_keywords=hot_keywords,
        sentiment_summary=sentiment_summary,
    )

    return {
        "score": composite,
        "level": level,
        "label": label,
        "components": {
            "news_heat": news_heat,
            "volume_heat": volume_heat,
            "catalyst_heat": catalyst_heat,
        },
        "news_metrics": {
            "count_24h": count_24h,
            "count_48h": count_48h,
            "count_7d": len(news_items),
            "avg_daily_7d": round(avg_daily, 1),
        },
        "sentiment": sentiment_summary,
        "daily_buzz": daily_buzz,
        "hot_keywords": hot_keywords,
        "analyst_signals": analyst_signals,
        "category_counts": category_counts,
        "summary_lines": summary_lines,
    }
