"""Structured AI Research Brief generator (Gemini & OpenAI-compatible, zero external deps)."""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import urllib.error
import urllib.request
from typing import Any


def _extract_json_block(text: str) -> dict[str, Any]:
    """Robustly parse a JSON object from an LLM response (handles markdown code fences)."""
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL)
    if fence:
        cleaned = fence.group(1)
    else:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            cleaned = cleaned[start : end + 1]
    return json.loads(cleaned)


def build_prompt(snapshot: dict[str, Any]) -> str:
    """Build a compact, factual Chinese financial brief prompt from structured radar signals."""
    topic = snapshot.get("topic") or {}
    market = snapshot.get("market") or {}
    q = market.get("quote") or {}
    bb = market.get("buybacks_30d") or {}
    sb = snapshot.get("southbound") or {}
    filings = (snapshot.get("filings") or [])[:5]
    news = (snapshot.get("news") or [])[:28]

    context_lines = [
        f"标的：{topic.get('name', '')} ({market.get('display_symbol', '')})",
        f"日期：{snapshot.get('updated_at', '')}",
    ]
    if q.get("price") is not None:
        context_lines.append(
            f"行情：收盘 {q.get('price')} 港元，涨跌 {q.get('change_pct')}%，成交额 {q.get('turnover_yi')} 亿港元，PE(TTM) {q.get('pe_ttm')}。"
        )
    if bb.get("count"):
        context_lines.append(
            f"近30交易日回购：{bb.get('count')} 次，共 {bb.get('total_shares_wan')} 万股，约 {bb.get('total_amount_hkd_yi')} 亿港元，加权均价 {bb.get('weighted_avg_price')} 港元。"
        )
    if sb:
        f5 = (sb.get("flow_5d") or {}).get("est_net_flow_yi")
        f20 = (sb.get("flow_20d") or {}).get("est_net_flow_yi")
        context_lines.append(
            f"南向港股通：持股 {sb.get('total_shares_yi')} 亿股（占比 {sb.get('ratio_pct')}%），近5日净流向 {f5} 亿、近20日 {f20} 亿港元（{sb.get('trend_label')}）。"
        )

    if filings:
        context_lines.append("最新港交所公告：")
        for f in filings:
            context_lines.append(f"- [{f.get('published_at', '')[:10]}] {f.get('title', '')} ({f.get('tag_label', '')})")

    if news:
        context_lines.append("近期财经与舆情标题（按时间倒序）：")
        for idx, n in enumerate(news, 1):
            context_lines.append(
                f"{idx}. [{n.get('published_at', '')[:10]}] {n.get('title', '')} — {n.get('source', '')}"
            )

    return (
        "你是一位客观、克制的港股基本面投研助理，正在为长期重仓持有者整理今日信息简报。"
        "请严格基于以下公开数据输出纯 JSON，不要编造未出现的数字，不给出具体买卖操作建议。\n\n"
        + "\n".join(context_lines)
        + "\n\n"
        "请输出严格合法的 JSON 对象，结构如下：\n"
        "{\n"
        '  "headline": "不超过38字的一句话核心定调",\n'
        '  "stance": "偏多催化" | "中性观察" | "风险偏高",\n'
        '  "top_events": [\n'
        '    {"title": "合并同类报道后的核心事件标题", "impact": "基本面" | "资金催化" | "短期噪音", "summary": "不超过65字的客观提炼"}\n'
        "  ],\n"
        '  "bull_points": ["不超过35字的支撑/利好要点（2-3条）"],\n'
        '  "risk_points": ["不超过35字的风险/分歧要点（2-3条）"]\n'
        "}\n"
        "要求：top_events 严格输出 3 条（把多家媒体重复报道的同一件事合并为 1 条），全部使用简体中文。"
    )


DEFAULT_GEMINI_CANDIDATES = (
    "gemini-3.5-flash-lite",
    "gemini-helium",
    "gemini-3.8-flash",
    "gemini-3.5-flash",
    "gemini-2.5-flash",
)


def _discover_gemini_models(api_key: str) -> list[str]:
    """Query /v1beta/models to find available generateContent text models."""
    req = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/models",
        headers={"x-goog-api-key": api_key},
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
    candidates: list[str] = []
    skip_tokens = ("embed", "imagen", "veo", "tts", "audio", "live", "image", "omni", "robotics", "computer-use")
    for m in data.get("models") or []:
        methods = m.get("supportedGenerationMethods") or []
        if "generateContent" not in methods:
            continue
        name = str(m.get("name") or "").removeprefix("models/")
        low = name.lower()
        if not name or any(tok in low for tok in skip_tokens):
            continue
        if any(k in low for k in ("flash-lite", "helium", "flash")):
            candidates.append(name)
    return candidates


def _call_gemini_single(prompt: str, api_key: str, model: str) -> dict[str, Any]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = json.dumps(
        {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
            },
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="replace")[:260]
        except Exception:
            pass
        raise RuntimeError(f"HTTP {exc.code} ({model}): {detail or exc.reason}") from exc

    candidates = data.get("candidates") or []
    parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    if not text:
        text = "".join(p.get("text", "") for p in parts)
    return _extract_json_block(text)


def _call_gemini(prompt: str, api_key: str, preferred_model: str = "") -> tuple[dict[str, Any], str]:
    """Call Gemini with automatic fallback across current Flash models + live discovery."""
    tried: list[str] = []
    queue: list[str] = []
    if preferred_model:
        queue.append(preferred_model)
    for m in DEFAULT_GEMINI_CANDIDATES:
        if m not in queue:
            queue.append(m)

    last_err: Exception | None = None
    for model in queue:
        tried.append(model)
        try:
            return _call_gemini_single(prompt, api_key, model), model
        except Exception as exc:
            last_err = exc
            # Retry next model on 404 (not found / retired) or 429 (quota)
            if "HTTP 404" in str(exc) or "HTTP 429" in str(exc):
                continue
            raise

    # Live model discovery fallback if all static candidates failed
    try:
        discovered = _discover_gemini_models(api_key)
        for model in discovered:
            if model in tried:
                continue
            try:
                return _call_gemini_single(prompt, api_key, model), model
            except Exception as exc:
                last_err = exc
                continue
    except Exception:
        pass

    raise RuntimeError(str(last_err or "No available Gemini model found"))


def _call_openai_compat(
    prompt: str,
    api_key: str,
    base_url: str,
    model: str,
) -> dict[str, Any]:
    endpoint = base_url.rstrip("/") + "/chat/completions"
    body = json.dumps(
        {
            "model": model,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "system",
                    "content": "你是严谨客观的港股投研信息整理助手，始终输出合法 JSON。",
                },
                {"role": "user", "content": prompt},
            ],
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=40) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
    content = data["choices"][0]["message"]["content"]
    return _extract_json_block(content)


def normalize_ai_brief(
    raw: dict[str, Any],
    provider: str,
    model: str,
    generated_at: str,
) -> dict[str, Any]:
    """Validate and normalize structured AI brief fields."""
    events: list[dict[str, str]] = []
    for ev in (raw.get("top_events") or [])[:4]:
        if not isinstance(ev, dict):
            continue
        title = str(ev.get("title") or "").strip()
        summary = str(ev.get("summary") or "").strip()
        impact = str(ev.get("impact") or "基本面").strip()
        if title and summary:
            events.append({"title": title, "impact": impact, "summary": summary})

    bulls = [str(x).strip() for x in (raw.get("bull_points") or []) if str(x).strip()][:4]
    risks = [str(x).strip() for x in (raw.get("risk_points") or []) if str(x).strip()][:4]

    return {
        "status": "ready",
        "provider": provider,
        "model": model,
        "generated_at": generated_at,
        "headline": str(raw.get("headline") or "").strip(),
        "stance": str(raw.get("stance") or "中性观察").strip(),
        "top_events": events,
        "bull_points": bulls,
        "risk_points": risks,
    }


def generate_ai_brief(
    snapshot: dict[str, Any],
    now_hkt: dt.datetime,
    previous_brief: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate AI research brief with automatic failover across Gemini and OpenAI-compatible providers."""
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()
    provider_pref = os.environ.get("AI_PROVIDER", "auto").strip().lower() or "auto"
    generated_at = now_hkt.strftime("%Y-%m-%d %H:%M HKT")

    if not gemini_key and not openai_key:
        return {
            "status": "unconfigured",
            "provider": None,
            "model": None,
            "generated_at": generated_at,
            "headline": "",
            "stance": "未配置",
            "top_events": [],
            "bull_points": [],
            "risk_points": [],
            "setup_hint": "在 GitHub 仓库 Settings → Secrets 中添加 GEMINI_API_KEY（或 OPENAI_API_KEY + OPENAI_BASE_URL），下次运行即自动生成 AI 投研简报。",
        }

    # Build ordered provider chain for failover
    chain: list[str] = []
    if provider_pref == "openai":
        if openai_key:
            chain.append("openai")
        if gemini_key:
            chain.append("gemini")
    elif provider_pref == "gemini":
        if gemini_key:
            chain.append("gemini")
        if openai_key:
            chain.append("openai")
    else:
        if gemini_key:
            chain.append("gemini")
        if openai_key:
            chain.append("openai")

    prompt = build_prompt(snapshot)
    errors: list[str] = []
    for prov in chain:
        try:
            if prov == "gemini":
                preferred = os.environ.get("GEMINI_MODEL", "").strip()
                raw, used_model = _call_gemini(prompt, gemini_key, preferred)
                return normalize_ai_brief(raw, "gemini", used_model, generated_at)
            else:
                base_url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").strip() or "https://api.openai.com/v1"
                model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
                raw = _call_openai_compat(prompt, openai_key, base_url, model)
                return normalize_ai_brief(raw, "openai_compat", model, generated_at)
        except Exception as exc:
            errors.append(f"{prov}: {exc}")
            continue

    combined_err = " | ".join(errors)
    if previous_brief and previous_brief.get("status") == "ready":
        return {
            **previous_brief,
            "stale_warning": f"本次 AI 简报刷新失败（已保留上次有效简报）：{combined_err}",
        }
    return {
        "status": "error",
        "provider": chain[0] if chain else None,
        "model": None,
        "generated_at": generated_at,
        "headline": "",
        "stance": "暂不可用",
        "top_events": [],
        "bull_points": [],
        "risk_points": [],
        "error": combined_err,
    }
