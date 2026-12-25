"""Multi-source RSS news fetcher with noise filtering, deduplication, and tagging."""

from __future__ import annotations

import datetime as dt
import email.utils
import hashlib
import html
import re
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

HKT = dt.timezone(dt.timedelta(hours=8))

# Common Traditional -> Simplified character map for better HK/CN deduplication
_TRAD_TO_SIMP = str.maketrans(
    {
        "團": "团",
        "購": "购",
        "車": "车",
        "報": "报",
        "億": "亿",
        "萬": "万",
        "創": "创",
        "電": "电",
        "機": "机",
        "業": "业",
        "績": "绩",
        "財": "财",
        "股": "股",
        "價": "价",
        "買": "买",
        "賣": "卖",
        "漲": "涨",
        "評": "评",
        "級": "级",
        "標": "标",
        "調": "调",
        "減": "减",
        "產": "产",
        "銷": "销",
        "廠": "厂",
        "歐": "欧",
        "國": "国",
        "際": "际",
        "發": "发",
        "佈": "布",
        "開": "开",
        "關": "关",
        "會": "会",
        "長": "长",
        "進": "进",
        "動": "动",
        "勢": "势",
        "險": "险",
        "虧": "亏",
        "損": "损",
        "預": "预",
        "強": "强",
        "勁": "劲",
        "擴": "扩",
        "張": "张",
        "讓": "让",
        "領": "领",
        "軒": "轩",
        "網": "网",
        "訊": "讯",
        "華": "华",
        "銀": "银",
        "匯": "汇",
        "豐": "丰",
        "達": "达",
        "點": "点",
        "體": "体",
        "臺": "台",
        "廣": "广",
        "東": "东",
        "總": "总",
        "額": "额",
        "數": "数",
        "據": "据",
        "與": "与",
        "為": "为",
        "這": "这",
        "個": "个",
        "來": "来",
        "說": "说",
        "對": "对",
        "於": "于",
        "後": "后",
        "將": "将",
        "從": "从",
        "時": "时",
        "間": "间",
        "應": "应",
        "該": "该",
        "經": "经",
        "濟": "济",
        "頭": "头",
        "條": "条",
        "線": "线",
        "專": "专",
        "項": "项",
        "稱": "称",
        "傳": "传",
        "聞": "闻",
    }
)


def to_simplified_approx(text: str) -> str:
    return text.translate(_TRAD_TO_SIMP)


def normalize_for_dedupe(title: str) -> str:
    """Create a canonical normalized key for cross-source title deduplication."""
    s = to_simplified_approx(title.lower())
    s = re.sub(r"[\s\-—–|｜:：,，.。!！?？()（）\[\]【】\"'“”‘’/\\]+", "", s)
    return s


def _strip_html(text: str) -> str:
    clean = re.sub(r"<[^>]+>", " ", text or "")
    clean = html.unescape(clean)
    return re.sub(r"\s+", " ", clean).strip()


def split_title_and_source(raw_title: str, xml_source: str | None = None) -> tuple[str, str]:
    """Extract clean headline and publisher name from Google News style titles."""
    cleaned = _strip_html(raw_title)
    source = (xml_source or "").strip()
    if " - " in cleaned:
        head, tail = cleaned.rsplit(" - ", 1)
        if tail and len(tail) <= 36 and len(head) >= 8:
            if not source:
                source = tail.strip()
            cleaned = head.strip()
    return cleaned, source or "公开资讯"


def parse_pub_date(raw_date: str | None) -> dt.datetime | None:
    if not raw_date:
        return None
    raw = raw_date.strip()
    try:
        parsed = email.utils.parsedate_to_datetime(raw)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(HKT)
    except Exception:
        pass
    for fmt in (
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d",
    ):
        try:
            parsed = dt.datetime.strptime(raw, fmt)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=HKT)
            return parsed.astimezone(HKT)
        except ValueError:
            continue
    return None


def is_noise(title: str, source: str, noise_patterns: list[str]) -> bool:
    combined = f"{title} - {source}"
    for pat in noise_patterns:
        if re.search(pat, combined, flags=re.IGNORECASE):
            return True
    return False


def keyword_in_text(keyword: str, haystack: str) -> bool:
    """Match Chinese keywords by substring and ASCII keywords by word boundary."""
    norm_kw = to_simplified_approx(keyword.lower()).strip()
    if not norm_kw:
        return False
    if norm_kw.isascii():
        return bool(re.search(rf"(?<![a-z0-9]){re.escape(norm_kw)}(?![a-z0-9])", haystack))
    return norm_kw in haystack


def matches_required(title: str, summary: str, required_keywords: list[str]) -> bool:
    if not required_keywords:
        return True
    haystack = to_simplified_approx(f"{title} {summary}".lower())
    return any(keyword_in_text(kw, haystack) for kw in required_keywords)


def classify_categories(
    title: str,
    summary: str,
    categories_cfg: list[dict[str, Any]],
) -> list[dict[str, str]]:
    haystack = to_simplified_approx(f"{title} {summary}".lower())
    matched: list[dict[str, str]] = []
    for cat in categories_cfg:
        kws = cat.get("keywords", [])
        if any(keyword_in_text(kw, haystack) for kw in kws):
            matched.append({"id": cat["id"], "label": cat["label"]})
    if not matched:
        matched.append({"id": "general", "label": "其他动态"})
    return matched


def classify_sentiment(
    title: str,
    sentiment_cfg: dict[str, list[str]],
) -> dict[str, Any]:
    """Rule-based headline sentiment tagger for quick risk/opportunity scanning."""
    haystack = to_simplified_approx(title.lower())
    pos_hits = [
        kw for kw in sentiment_cfg.get("positive", [])
        if keyword_in_text(kw, haystack)
    ]
    neg_hits = [
        kw for kw in sentiment_cfg.get("negative", [])
        if keyword_in_text(kw, haystack)
    ]
    # Deduplicate simplified hits
    pos_unique = list(dict.fromkeys(to_simplified_approx(k) for k in pos_hits))
    neg_unique = list(dict.fromkeys(to_simplified_approx(k) for k in neg_hits))

    score = len(pos_unique) - len(neg_unique)
    if score > 0:
        label, key = "偏利好", "positive"
    elif score < 0:
        label, key = "需关注风险", "negative"
    else:
        label, key = "中性", "neutral"

    return {
        "key": key,
        "label": label,
        "score": score,
        "signals": (pos_unique + neg_unique)[:4],
    }


def _are_near_duplicates(norm_a: str, norm_b: str) -> bool:
    if norm_a == norm_b:
        return True
    if not norm_a or not norm_b:
        return False
    shorter, longer = (norm_a, norm_b) if len(norm_a) <= len(norm_b) else (norm_b, norm_a)
    if len(shorter) >= 12 and shorter in longer:
        return True
    # Bigram Jaccard similarity for near-identical reprints across outlets
    if len(shorter) >= 10:
        bg_a = {norm_a[i : i + 2] for i in range(len(norm_a) - 1)}
        bg_b = {norm_b[i : i + 2] for i in range(len(norm_b) - 1)}
        if bg_a and bg_b:
            jaccard = len(bg_a & bg_b) / len(bg_a | bg_b)
            if jaccard >= 0.72:
                return True
    return False


def _fetch_single_rss(feed_cfg: dict[str, Any], timeout: int = 15) -> list[dict[str, Any]]:
    req = urllib.request.Request(feed_cfg["url"], headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()

    root = ET.fromstring(data)
    items: list[dict[str, Any]] = []

    # RSS 2.0
    rss_items = root.findall(".//item")
    for item in rss_items:
        raw_title = item.findtext("title") or ""
        link = (item.findtext("link") or "").strip()
        pub_raw = item.findtext("pubDate")
        source_el = item.find("source")
        xml_source = source_el.text if source_el is not None and source_el.text else ""
        desc_raw = item.findtext("description") or ""
        title, source = split_title_and_source(raw_title, xml_source or feed_cfg.get("default_source"))
        if source == "公开资讯" and "Google News" not in feed_cfg.get("name", ""):
            source = feed_cfg.get("name", source)
        items.append(
            {
                "title": title,
                "url": link,
                "source": source,
                "feed_name": feed_cfg.get("name", ""),
                "lang": feed_cfg.get("lang", "zh-CN"),
                "published_dt": parse_pub_date(pub_raw),
                "summary": _strip_html(desc_raw)[:180],
            }
        )

    # Atom fallback
    if not rss_items:
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        for entry in root.findall("atom:entry", ns):
            raw_title = entry.findtext("atom:title", default="", namespaces=ns)
            link_el = entry.find("atom:link", ns)
            link = link_el.attrib.get("href", "") if link_el is not None else ""
            pub_raw = (
                entry.findtext("atom:updated", default="", namespaces=ns)
                or entry.findtext("atom:published", default="", namespaces=ns)
            )
            desc_raw = entry.findtext("atom:summary", default="", namespaces=ns)
            title, source = split_title_and_source(raw_title, feed_cfg.get("name"))
            items.append(
                {
                    "title": title,
                    "url": link,
                    "source": source,
                    "feed_name": feed_cfg.get("name", ""),
                    "lang": feed_cfg.get("lang", "zh-CN"),
                    "published_dt": parse_pub_date(pub_raw),
                    "summary": _strip_html(desc_raw)[:180],
                }
            )

    return items


def fetch_news_items(
    topic_cfg: dict[str, Any],
    now_hkt: dt.datetime,
    extra_raw_items: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Fetch, filter, deduplicate, categorize, and score news across all feeds."""
    news_cfg = topic_cfg.get("news", {})
    feeds = news_cfg.get("feeds", [])
    lookback_days = int(news_cfg.get("lookback_days", 7))
    max_items = int(news_cfg.get("max_items", 60))
    required_kws = news_cfg.get("required_keywords", [])
    noise_patterns = news_cfg.get("noise_patterns", [])
    categories_cfg = topic_cfg.get("categories", [])
    sentiment_cfg = topic_cfg.get("sentiment", {})

    cutoff = now_hkt - dt.timedelta(days=lookback_days)
    raw_collected: list[dict[str, Any]] = list(extra_raw_items or [])
    feed_statuses: list[dict[str, Any]] = []
    if extra_raw_items:
        feed_statuses.append(
            {"name": "东方财富港股核心资讯", "status": "ok", "fetched": len(extra_raw_items)}
        )

    for feed in feeds:
        try:
            fetched = _fetch_single_rss(feed)
            raw_collected.extend(fetched)
            feed_statuses.append(
                {"name": feed["name"], "status": "ok", "fetched": len(fetched)}
            )
        except Exception as exc:
            feed_statuses.append(
                {"name": feed["name"], "status": "error", "error": str(exc), "fetched": 0}
            )

    # Sort newest first before deduplication so fresher items win
    raw_collected.sort(
        key=lambda x: x["published_dt"] or dt.datetime(1970, 1, 1, tzinfo=HKT),
        reverse=True,
    )

    accepted: list[dict[str, Any]] = []
    seen_norms: list[str] = []

    for item in raw_collected:
        title = item["title"]
        source = item["source"]
        pub_dt: dt.datetime | None = item["published_dt"]
        if not title or not item["url"]:
            continue
        if pub_dt and pub_dt < cutoff:
            continue
        if is_noise(title, source, noise_patterns):
            continue
        if not matches_required(title, item["summary"], required_kws):
            continue

        norm = normalize_for_dedupe(title)
        if any(_are_near_duplicates(norm, existing) for existing in seen_norms):
            continue
        seen_norms.append(norm)

        cats = classify_categories(title, item["summary"], categories_cfg)
        sent = classify_sentiment(title, sentiment_cfg)
        item_id = hashlib.sha1(f"{title}|{item['url']}".encode("utf-8")).hexdigest()[:12]

        accepted.append(
            {
                "id": item_id,
                "title": title,
                "url": item["url"],
                "source": source,
                "feed_name": item["feed_name"],
                "lang": item["lang"],
                "published_at": pub_dt.strftime("%Y-%m-%d %H:%M") if pub_dt else "",
                "published_date": pub_dt.strftime("%Y-%m-%d") if pub_dt else "",
                "published_iso": pub_dt.isoformat() if pub_dt else "",
                "categories": cats,
                "category_ids": [c["id"] for c in cats],
                "sentiment": sent["key"],
                "sentiment_label": sent["label"],
                "sentiment_signals": sent["signals"],
            }
        )
        if len(accepted) >= max_items:
            break

    return accepted, feed_statuses
