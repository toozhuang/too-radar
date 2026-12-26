"""Unit tests for Too Radar fetchers, parsers, Southbound, AI brief, push alerts, and heat analyzer."""

from __future__ import annotations

import datetime as dt
import os
import tempfile
import unittest
from pathlib import Path

from src.radar.analyzers.ai_brief import _extract_json_block, generate_ai_brief, normalize_ai_brief
from src.radar.analyzers.heat import analyze_heat, extract_analyst_signals, extract_hot_keywords
from src.radar.fetchers.hkex_filings import classify_filing
from src.radar.fetchers.news_rss import (
    HKT,
    classify_categories,
    classify_sentiment,
    is_noise,
    keyword_in_text,
    normalize_for_dedupe,
    split_title_and_source,
)
from src.radar.fetchers.southbound import aggregate_southbound_rows
from src.radar.fetchers.tencent_hk import (
    parse_buyback_text,
    parse_tencent_quote_line,
    summarize_buybacks,
)
from src.radar.notifiers.push import (
    detect_alerts,
    dispatch_notifications,
    format_notification_message,
    format_portfolio_message,
)


class TestTencentParsers(unittest.TestCase):
    def test_parse_buyback_text(self) -> None:
        res = parse_buyback_text("回购200.00万股，均价24.099港元")
        self.assertIsNotNone(res)
        assert res is not None
        self.assertAlmostEqual(res["shares_wan"], 200.0)
        self.assertAlmostEqual(res["avg_price"], 24.099)
        self.assertAlmostEqual(res["amount_hkd_yi"], 0.482, places=3)

    def test_parse_tencent_quote_line(self) -> None:
        parts = ["0"] * 55
        parts[1] = "小米集团-W"
        parts[2] = "01810"
        parts[3] = "25.280"
        parts[4] = "24.700"
        parts[5] = "24.500"
        parts[30] = "2026/12/24 11:59:59"
        parts[31] = "0.580"
        parts[32] = "2.35"
        parts[33] = "25.480"
        parts[34] = "24.480"
        parts[36] = "65641782.0"
        parts[37] = "1648690611.000"
        parts[39] = "14.11"
        parts[43] = "4.05"
        parts[45] = "6507.37"
        parts[48] = "40.600"
        parts[49] = "21.300"
        line = f'v_hk01810="{"~".join(parts)}";'
        parsed = parse_tencent_quote_line(line)
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertEqual(parsed["symbol"], "hk01810")
        self.assertAlmostEqual(parsed["price"], 25.28)
        self.assertAlmostEqual(parsed["turnover_yi"], 16.49)
        self.assertAlmostEqual(parsed["position_52w_pct"], 20.6)

    def test_summarize_buybacks(self) -> None:
        kline = [
            {
                "date": "2026-12-01",
                "close": 25.0,
                "buyback": {"shares_wan": 100.0, "avg_price": 25.0, "amount_hkd_yi": 0.25, "text": "t1"},
            },
            {
                "date": "2026-12-02",
                "close": 27.0,
                "buyback": {"shares_wan": 300.0, "avg_price": 27.0, "amount_hkd_yi": 0.81, "text": "t2"},
            },
        ]
        summary = summarize_buybacks(kline, current_price=26.5, window_days=30)
        self.assertEqual(summary["count"], 2)
        self.assertAlmostEqual(summary["total_shares_wan"], 400.0)
        self.assertAlmostEqual(summary["weighted_avg_price"], 26.5)
        self.assertAlmostEqual(summary["vs_current_pct"], 0.0)


class TestSouthbound(unittest.TestCase):
    def test_aggregate_sh_and_sz_channels(self) -> None:
        rows = [
            {"HOLD_DATE": "2026-12-23 00:00:00", "PARTICIPANT_CODE": "A00003", "HOLD_NUM": 2000000000, "HOLD_SHARES_RATIO": 8.0, "HOLD_MARKET_CAP": 50000000000, "CLOSE_PRICE": 25.0},
            {"HOLD_DATE": "2026-12-23 00:00:00", "PARTICIPANT_CODE": "A00004", "HOLD_NUM": 2000000000, "HOLD_SHARES_RATIO": 8.0, "HOLD_MARKET_CAP": 50000000000, "CLOSE_PRICE": 25.0},
            {"HOLD_DATE": "2026-12-24 00:00:00", "PARTICIPANT_CODE": "A00003", "HOLD_NUM": 2010000000, "HOLD_SHARES_RATIO": 8.04, "HOLD_MARKET_CAP": 50250000000, "CLOSE_PRICE": 25.0},
            {"HOLD_DATE": "2026-12-24 00:00:00", "PARTICIPANT_CODE": "A00004", "HOLD_NUM": 2010000000, "HOLD_SHARES_RATIO": 8.04, "HOLD_MARKET_CAP": 50250000000, "CLOSE_PRICE": 25.0},
        ]
        res = aggregate_southbound_rows(rows, max_days=30)
        self.assertIsNotNone(res)
        assert res is not None
        self.assertEqual(res["latest_date"], "2026-12-24")
        self.assertAlmostEqual(res["total_shares_yi"], 40.2)
        self.assertAlmostEqual(res["ratio_pct"], 16.08)
        self.assertAlmostEqual(res["flow_1d"]["net_shares_wan"], 2000.0)
        self.assertAlmostEqual(res["flow_1d"]["est_net_flow_yi"], 5.0)


class TestNewsAndHeat(unittest.TestCase):
    def test_ascii_word_boundary(self) -> None:
        self.assertFalse(keyword_in_text("ai", "chinese billionaire lei jun invests"))
        self.assertTrue(keyword_in_text("ai", "xiaomi launches new ai model"))
        self.assertFalse(keyword_in_text("ev", "xiaomi revenue beats estimates"))
        self.assertTrue(keyword_in_text("ev", "xiaomi ev deliveries hit record"))

    def test_split_title_and_source(self) -> None:
        title, src = split_title_and_source("小米斥7.8億增持中創新航 - 信報網站")
        self.assertEqual(title, "小米斥7.8億增持中創新航")
        self.assertEqual(src, "信報網站")

    def test_dedupe_trad_simp(self) -> None:
        a = normalize_for_dedupe("小米斥7.8億增持中創新航")
        b = normalize_for_dedupe("小米斥7.8亿增持中创新航")
        self.assertEqual(a, b)

    def test_noise_filter(self) -> None:
        self.assertTrue(is_noise("黃小米辦紀念父親音樂會", "澳門日報", ["黃小米"]))
        self.assertFalse(is_noise("小米集团回购200万股", "财联社", ["黃小米"]))

    def test_filing_classification(self) -> None:
        self.assertEqual(classify_filing("翌日披露報表")["tag"], "buyback")
        self.assertEqual(classify_filing("二零二六年第三季度業績公告")["tag"], "earnings")

    def test_analyst_signal_extraction(self) -> None:
        news = [
            {
                "title": "高盛上调小米集团目标价至38.5港元，重申买入评级",
                "source": "财联社",
                "published_at": "2026-12-25 10:00",
                "url": "https://example.com/1",
            }
        ]
        signals = extract_analyst_signals(news)
        self.assertEqual(len(signals), 1)
        self.assertEqual(signals[0]["broker"], "高盛")
        self.assertAlmostEqual(signals[0]["target_price_hkd"], 38.5)
        self.assertEqual(signals[0]["stance"], "买入")

    def test_categories_and_sentiment(self) -> None:
        cats = classify_categories(
            "高盛上调小米目标价",
            "",
            [{"id": "analyst_rating", "label": "大行研报", "keywords": ["高盛", "目标价"]}],
        )
        self.assertEqual(cats[0]["id"], "analyst_rating")
        sent = classify_sentiment("小米回购创纪录且盈利超预期", {"positive": ["回购", "创纪录"], "negative": ["暴跌"]})
        self.assertEqual(sent["key"], "positive")

    def test_heat_analysis(self) -> None:
        now = dt.datetime(2026, 12, 25, 18, 0, tzinfo=HKT)
        news = [
            {
                "title": "小米回购创纪录",
                "published_date": "2026-12-25",
                "published_iso": now.isoformat(),
                "category_ids": ["buyback_earnings"],
                "sentiment": "positive",
            }
        ]
        cfg = {
            "categories": [{"id": "buyback_earnings", "label": "回购与财报"}],
            "hot_keywords_dictionary": ["回购", "小米汽车"],
        }
        heat = analyze_heat(None, [], news, cfg, now)
        self.assertGreaterEqual(heat["score"], 0)
        self.assertLessEqual(heat["score"], 100)
        self.assertEqual(extract_hot_keywords(news, ["回购"])[0]["keyword"], "回购")


class TestAiAndPush(unittest.TestCase):
    def test_ai_json_extract_and_fallback(self) -> None:
        raw = _extract_json_block('```json\n{"headline": "回购支撑股价", "stance": "偏多催化", "top_events": [], "bull_points": ["回购持续"], "risk_points": ["竞争加剧"]}\n```')
        norm = normalize_ai_brief(raw, "gemini", "gemini-2.5-flash", "2026-12-25 21:00 HKT")
        self.assertEqual(norm["status"], "ready")
        self.assertEqual(norm["headline"], "回购支撑股价")

        old_g, old_o = os.environ.pop("GEMINI_API_KEY", None), os.environ.pop("OPENAI_API_KEY", None)
        try:
            res = generate_ai_brief({}, dt.datetime(2026, 12, 25, 21, 0, tzinfo=HKT))
            self.assertEqual(res["status"], "unconfigured")
        finally:
            if old_g is not None:
                os.environ["GEMINI_API_KEY"] = old_g
            if old_o is not None:
                os.environ["OPENAI_API_KEY"] = old_o

    def test_alert_detection_and_dedupe(self) -> None:
        snap = {
            "topic": {"name": "小米集团", "short_name": "小米 1810.HK"},
            "date": "2026-12-25",
            "updated_at": "2026-12-25 17:30 HKT",
            "market": {
                "quote": {"price": 26.5, "change_pct": 4.8, "quote_time": "2026-12-25 16:00:00"},
                "buybacks_30d": {"latest_date": "2026-12-25", "items": [{"text": "回购200万股"}]},
            },
            "filings": [{"id": "NEW_999", "title": "翌日披露報表", "tag_label": "回购/股本变动"}],
            "heat": {"score": 82, "label": "高度聚焦", "summary_lines": ["测试摘要"]},
            "southbound": {"latest_date": "2026-12-25", "ratio_pct": 18.9, "flow_1d": {"est_net_flow_yi": 6.2}, "flow_5d": {"est_net_flow_yi": 10.5}},
        }
        prev = {"last_filing_id": "OLD_100", "last_buyback_date": "2026-12-24"}
        alerts, next_state = detect_alerts(snap, {}, prev)
        types = {a["type"] for a in alerts}
        self.assertEqual(types, {"filing", "buyback", "price_move", "heat_spike", "southbound_flow"})
        # Second run with updated state should produce zero duplicate alerts
        alerts2, _ = detect_alerts(snap, {}, next_state)
        self.assertEqual(alerts2, [])

        title, body, prio = format_notification_message(snap, alerts, "https://toozhuang.github.io/too-radar/")
        self.assertIn("信号预警", title)
        self.assertEqual(prio, "high")
        self.assertIn("新回购记录", body)

        with tempfile.TemporaryDirectory() as tmp:
            res = dispatch_notifications(snap, {}, Path(tmp) / "state.json", "https://example.com", mode="none")
            self.assertEqual(res["sent_channels"], [])

    def test_portfolio_consolidated_push(self) -> None:
        entries = [
            {
                "snapshot": {
                    "topic": {"name": "小米集团", "short_name": "小米 1810"},
                    "market": {"quote": {"price": 25.28, "change_pct": 2.35}, "buybacks_30d": {"count": 12}},
                    "southbound": {"flow_5d": {"est_net_flow_yi": 5.07}},
                    "heat": {"score": 76, "hot_keywords": [{"keyword": "雷军"}]},
                    "ai_brief": {"status": "ready", "headline": "回购与北水托底"},
                },
                "alerts": [],
            },
            {
                "snapshot": {
                    "topic": {"name": "金山软件", "short_name": "金山 3888"},
                    "market": {"quote": {"price": 19.86, "change_pct": -1.97}, "buybacks_30d": {"count": 0}},
                    "southbound": {"flow_5d": {"est_net_flow_yi": 0.4}},
                    "heat": {"score": 68, "hot_keywords": [{"keyword": "WPS"}]},
                    "ai_brief": {"status": "ready", "headline": "雷军增持与WPS AI受关注"},
                },
                "alerts": [{"type": "filing", "priority": "high", "text": "港交所新公告：权益披露"}],
            },
        ]
        title, body, prio = format_portfolio_message(entries, "https://toozhuang.github.io/too-radar/", "evening")
        self.assertIn("2 标的", title)
        self.assertEqual(prio, "high")
        self.assertIn("小米 1810", body)
        self.assertIn("金山 3888", body)
        self.assertIn("重点信号预警", body)


if __name__ == "__main__":
    unittest.main()
