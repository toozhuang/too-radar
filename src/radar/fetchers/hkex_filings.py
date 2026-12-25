"""Official HKEXnews filings fetcher (lang=ZH)."""

from __future__ import annotations

import datetime as dt
import json
import re
import urllib.parse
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


def resolve_stock_id(stock_code: str) -> int | None:
    """Resolve HKEX internal stockId from a 5-digit stock code like '01810'."""
    padded = stock_code.zfill(5)
    url = (
        "https://www1.hkexnews.hk/search/prefix.do?"
        f"&callback=callback&lang=ZH&type=A&name={urllib.parse.quote(padded)}&market=SEHK"
    )
    raw = _http_get(url).decode("utf-8", errors="replace")
    match = re.search(r"callback\((.*)\)", raw, re.DOTALL)
    if not match:
        return None
    data = json.loads(match.group(1))
    for item in data.get("stockInfo", []):
        if str(item.get("code", "")).zfill(5) == padded:
            return int(item["stockId"])
    return None


def classify_filing(title: str) -> dict[str, str]:
    """Assign a concise badge type and Chinese label for an HKEX filing."""
    t = title or ""
    if any(k in t for k in ("翌日披露", "回購", "回购", "Next Day Disclosure")):
        return {"tag": "buyback", "label": "回购/股本变动"}
    if any(k in t for k in ("業績", "业绩", "財務", "财务", "季度", "中期", "年度報告", "Results")):
        return {"tag": "earnings", "label": "业绩与财报"}
    if any(k in t for k in ("月報表", "月报表", "Monthly Return")):
        return {"tag": "monthly", "label": "月度股本报表"}
    if any(k in t for k in ("配售", "認購", "认购", "收購", "收购", "關連交易", "须予披露")):
        return {"tag": "corporate", "label": "重大交易/资本"}
    return {"tag": "notice", "label": "官方公告"}


def _parse_hkex_datetime(raw: str) -> str:
    """Convert '11/12/2026 18:27' into '2026-12-11 18:27'."""
    try:
        parsed = dt.datetime.strptime(raw.strip(), "%d/%m/%Y %H:%M")
        return parsed.strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return raw.strip()


def fetch_hkex_filings(
    filings_cfg: dict[str, Any],
    now_hkt: dt.datetime,
) -> list[dict[str, Any]]:
    """Fetch recent official HKEXnews announcements for a listed company."""
    stock_id = filings_cfg.get("stock_id")
    if not stock_id and filings_cfg.get("stock_code"):
        stock_id = resolve_stock_id(str(filings_cfg["stock_code"]))
    if not stock_id:
        return []

    days_back = int(filings_cfg.get("days_back", 45))
    max_items = int(filings_cfg.get("max_items", 15))
    from_date = (now_hkt - dt.timedelta(days=days_back)).strftime("%Y%m%d")
    to_date = (now_hkt + dt.timedelta(days=1)).strftime("%Y%m%d")

    params = urllib.parse.urlencode(
        {
            "sortDir": "0",
            "sortByOptions": "DateTime",
            "category": "0",
            "market": "SEHK",
            "stockId": str(stock_id),
            "documentType": "-1",
            "fromDate": from_date,
            "toDate": to_date,
            "title": "",
            "searchType": "0",
            "t1code": "-2",
            "t2Gcode": "-2",
            "t2code": "-2",
            "rowRange": str(max_items),
            "lang": "ZH",
        }
    )
    url = f"https://www1.hkexnews.hk/search/titleSearchServlet.do?{params}"
    payload = json.loads(_http_get(url).decode("utf-8", errors="replace"))
    raw_result = payload.get("result", "[]")
    items = json.loads(raw_result) if isinstance(raw_result, str) else raw_result

    filings: list[dict[str, Any]] = []
    for item in items[:max_items]:
        title = (item.get("TITLE") or "").strip()
        file_link = (item.get("FILE_LINK") or "").strip()
        full_url = (
            f"https://www1.hkexnews.hk{file_link}"
            if file_link.startswith("/")
            else file_link
        )
        cls = classify_filing(title)
        filings.append(
            {
                "id": str(item.get("NEWS_ID") or ""),
                "title": title,
                "published_at": _parse_hkex_datetime(item.get("DATE_TIME") or ""),
                "tag": cls["tag"],
                "tag_label": cls["label"],
                "file_type": (item.get("FILE_TYPE") or "PDF").upper(),
                "file_size": item.get("FILE_INFO") or "",
                "url": full_url,
            }
        )
    return filings
