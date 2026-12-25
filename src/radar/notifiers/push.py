"""Multi-channel mobile/iPad push alerts (ntfy, Bark, Telegram) with alert deduplication."""

from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


def load_alert_state(state_path: Path) -> dict[str, Any]:
    if not state_path.exists():
        return {}
    try:
        return json.loads(state_path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_alert_state(state_path: Path, state: dict[str, Any]) -> None:
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def detect_alerts(
    snapshot: dict[str, Any],
    topic_cfg: dict[str, Any],
    prev_state: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Detect new high-signal events (new filing, new buyback, big price move, heat spike, big southbound flow)."""
    alerts_cfg = topic_cfg.get("alerts") or {}
    price_thresh = float(alerts_cfg.get("price_move_threshold_pct", 4.0))
    heat_thresh = int(alerts_cfg.get("heat_score_threshold", 80))
    sb_thresh = float(alerts_cfg.get("southbound_flow_threshold_yi", 5.0))

    new_state = dict(prev_state)
    events: list[dict[str, Any]] = []
    today = snapshot.get("date") or ""

    # 1. Brand-new HKEX filing
    filings = snapshot.get("filings") or []
    if filings:
        latest_f = filings[0]
        fid = str(latest_f.get("id") or latest_f.get("title") or "")
        prev_fid = prev_state.get("last_filing_id")
        if prev_fid and fid and fid != prev_fid:
            events.append(
                {
                    "type": "filing",
                    "priority": "high",
                    "text": f"港交所新公告：{latest_f.get('title')}（{latest_f.get('tag_label')}）",
                }
            )
        if fid:
            new_state["last_filing_id"] = fid

    # 2. Brand-new share buyback recorded in Kline
    bb = ((snapshot.get("market") or {}).get("buybacks_30d") or {})
    latest_bb_date = bb.get("latest_date")
    prev_bb_date = prev_state.get("last_buyback_date")
    if prev_bb_date and latest_bb_date and latest_bb_date > prev_bb_date:
        bb_item = (bb.get("items") or [{}])[0]
        events.append(
            {
                "type": "buyback",
                "priority": "high",
                "text": f"新回购记录（{latest_bb_date}）：{bb_item.get('text', '')}",
            }
        )
    if latest_bb_date:
        new_state["last_buyback_date"] = latest_bb_date

    # 3. Single-day price swing exceeding threshold
    q = ((snapshot.get("market") or {}).get("quote") or {})
    chg_pct = q.get("change_pct")
    quote_date = str(q.get("quote_time") or "")[:10] or today
    if (
        chg_pct is not None
        and abs(float(chg_pct)) >= price_thresh
        and prev_state.get("last_price_alert_date") != quote_date
    ):
        sign = "+" if float(chg_pct) >= 0 else ""
        events.append(
            {
                "type": "price_move",
                "priority": "high",
                "text": f"股价大幅波动：{q.get('price')} 港元（{sign}{float(chg_pct):.2f}%）",
            }
        )
        new_state["last_price_alert_date"] = quote_date

    # 4. Heat score spike
    heat = snapshot.get("heat") or {}
    heat_score = heat.get("score")
    if (
        heat_score is not None
        and int(heat_score) >= heat_thresh
        and prev_state.get("last_heat_alert_date") != today
    ):
        events.append(
            {
                "type": "heat_spike",
                "priority": "default",
                "text": f"雷达热度升温至 {heat_score}/100（{heat.get('label', '')}）",
            }
        )
        new_state["last_heat_alert_date"] = today

    # 5. Large 1-day Southbound net flow
    sb = snapshot.get("southbound") or {}
    sb_date = sb.get("latest_date")
    sb_1d = (sb.get("flow_1d") or {}).get("est_net_flow_yi")
    if (
        sb_date
        and sb_1d is not None
        and abs(float(sb_1d)) >= sb_thresh
        and prev_state.get("last_southbound_alert_date") != sb_date
    ):
        direction = "净流入" if float(sb_1d) > 0 else "净流出"
        events.append(
            {
                "type": "southbound_flow",
                "priority": "default",
                "text": f"北水单日大额{direction}：{abs(float(sb_1d)):.2f} 亿港元（{sb_date}）",
            }
        )
        new_state["last_southbound_alert_date"] = sb_date

    return events, new_state


def format_notification_message(
    snapshot: dict[str, Any],
    alerts: list[dict[str, Any]],
    site_url: str,
    is_digest: bool = False,
) -> tuple[str, str, str]:
    """Build (title, body, priority) for mobile/iPad push delivery."""
    topic = snapshot.get("topic") or {}
    short_name = topic.get("short_name") or topic.get("name") or "Too Radar"
    q = ((snapshot.get("market") or {}).get("quote") or {})
    heat = snapshot.get("heat") or {}
    sb = snapshot.get("southbound") or {}
    ai = snapshot.get("ai_brief") or {}

    price_str = f"{q['price']:.2f}" if q.get("price") is not None else "--"
    chg_val = q.get("change_pct")
    chg_str = f"{'+' if chg_val >= 0 else ''}{chg_val:.2f}%" if chg_val is not None else "--"

    if alerts:
        title = f"[信号预警] {short_name} {price_str} ({chg_str})"
        priority = "high"
    else:
        title = f"[Too Radar 日报] {short_name} {price_str} ({chg_str})"
        priority = "default"

    lines: list[str] = []
    if alerts:
        lines.append("【触发预警】")
        for a in alerts:
            lines.append(f"• {a['text']}")
        lines.append("")

    if ai.get("status") == "ready" and ai.get("headline"):
        lines.append(f"AI 定调：{ai['headline']}")
        for ev in (ai.get("top_events") or [])[:2]:
            lines.append(f"• [{ev.get('impact', '')}] {ev.get('title', '')}")
    else:
        for s in (heat.get("summary_lines") or [])[:3]:
            lines.append(f"• {s}")

    if sb and sb.get("flow_5d") and not any("南向" in l for l in lines):
        f5 = sb["flow_5d"].get("est_net_flow_yi", 0.0)
        lines.append(f"北水近5日：{'+' if f5 >= 0 else ''}{f5:.2f} 亿港元（持股 {sb.get('ratio_pct')}%）")

    lines.append(f"热度：{heat.get('score', '--')}/100 ({heat.get('label', '')})")
    lines.append(f"看板：{site_url}")
    return title, "\n".join(lines), priority


def _send_ntfy(url: str, title: str, body: str, click_url: str, priority: str) -> None:
    req = urllib.request.Request(
        url,
        data=body.encode("utf-8"),
        headers={
            "Title": title.encode("utf-8"),
            "Click": click_url,
            "Priority": "4" if priority == "high" else "3",
            "Tags": "chart_with_upwards_trend,bell",
            "Content-Type": "text/plain; charset=utf-8",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        resp.read()


def _send_bark(base_url: str, title: str, body: str, click_url: str, priority: str) -> None:
    endpoint = base_url.rstrip("/")
    payload = json.dumps(
        {
            "title": title,
            "body": body,
            "url": click_url,
            "group": "Too Radar",
            "level": "timeSensitive" if priority == "high" else "active",
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=payload,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        resp.read()


def _send_telegram(token: str, chat_id: str, title: str, body: str) -> None:
    endpoint = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = urllib.parse.urlencode(
        {
            "chat_id": chat_id,
            "text": f"{title}\n\n{body}",
            "disable_web_page_preview": "true",
        }
    ).encode("utf-8")
    req = urllib.request.Request(endpoint, data=payload, method="POST")
    with urllib.request.urlopen(req, timeout=15) as resp:
        resp.read()


def dispatch_notifications(
    snapshot: dict[str, Any],
    topic_cfg: dict[str, Any],
    state_path: Path,
    site_url: str,
    mode: str = "auto",
) -> dict[str, Any]:
    """Evaluate alerts and dispatch to any configured channels (ntfy, Bark, Telegram).

    mode:
      - 'none': update state only, do not send
      - 'urgent': send only if new high-signal alert triggered
      - 'digest': always send daily digest (deduped once per day) or alerts
      - 'force': send immediately regardless of dedupe (for manual test)
      - 'auto': send if new alerts triggered OR post-market HKT digest window (>=17:00 HKT, once/day)
    """
    prev_state = load_alert_state(state_path)
    alerts, new_state = detect_alerts(snapshot, topic_cfg, prev_state)

    ntfy_url = os.environ.get("NTFY_URL", "").strip()
    bark_url = os.environ.get("BARK_URL", "").strip()
    tg_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    tg_chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()

    configured_channels: list[str] = []
    if ntfy_url:
        configured_channels.append("ntfy")
    if bark_url:
        configured_channels.append("bark")
    if tg_token and tg_chat:
        configured_channels.append("telegram")

    today = snapshot.get("date") or ""
    updated_at = snapshot.get("updated_at") or ""
    hour_hkt = 0
    try:
        hour_hkt = int(updated_at.split(" ")[1].split(":")[0])
    except Exception:
        hour_hkt = 0

    should_send_digest = False
    if mode == "force":
        should_send_digest = True
    elif mode == "digest" and prev_state.get("last_digest_date") != today:
        should_send_digest = True
    elif mode == "auto" and hour_hkt >= 17 and prev_state.get("last_digest_date") != today:
        should_send_digest = True

    should_send = mode != "none" and (bool(alerts) or should_send_digest)
    sent_channels: list[str] = []
    errors: list[str] = []

    if should_send and configured_channels:
        title, body, priority = format_notification_message(
            snapshot=snapshot,
            alerts=alerts,
            site_url=site_url,
            is_digest=should_send_digest,
        )
        if ntfy_url:
            try:
                _send_ntfy(ntfy_url, title, body, site_url, priority)
                sent_channels.append("ntfy")
            except Exception as exc:
                errors.append(f"ntfy: {exc}")
        if bark_url:
            try:
                _send_bark(bark_url, title, body, site_url, priority)
                sent_channels.append("bark")
            except Exception as exc:
                errors.append(f"bark: {exc}")
        if tg_token and tg_chat:
            try:
                _send_telegram(tg_token, tg_chat, title, body)
                sent_channels.append("telegram")
            except Exception as exc:
                errors.append(f"telegram: {exc}")
        if sent_channels and should_send_digest:
            new_state["last_digest_date"] = today

    save_alert_state(state_path, new_state)
    return {
        "configured_channels": configured_channels,
        "alerts_detected": alerts,
        "sent_channels": sent_channels,
        "errors": errors,
    }
