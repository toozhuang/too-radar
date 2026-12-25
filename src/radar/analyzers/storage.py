"""Persistence helpers for latest snapshots, daily history archives, and site manifest."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def save_topic_snapshot(
    docs_dir: Path,
    topic_id: str,
    date_str: str,
    snapshot: dict[str, Any],
    max_history_days: int = 180,
) -> list[str]:
    """Save latest.json, history/YYYY-MM-DD.json, and update history_index.json."""
    topic_dir = docs_dir / "data" / topic_id
    history_dir = topic_dir / "history"
    history_dir.mkdir(parents=True, exist_ok=True)

    # Save daily historical snapshot
    write_json(history_dir / f"{date_str}.json", snapshot)

    # Collect sorted available dates (newest first) and trim if needed
    dates = sorted(
        (p.stem for p in history_dir.glob("*.json") if len(p.stem) == 10),
        reverse=True,
    )
    if len(dates) > max_history_days:
        for stale in dates[max_history_days:]:
            stale_file = history_dir / f"{stale}.json"
            if stale_file.exists():
                stale_file.unlink()
        dates = dates[:max_history_days]

    snapshot_with_history = {**snapshot, "available_dates": dates}
    write_json(topic_dir / "latest.json", snapshot_with_history)
    write_json(topic_dir / "history_index.json", {"dates": dates})
    return dates


def sync_web_assets(web_dir: Path, docs_dir: Path) -> None:
    """Copy static frontend files from web/ into docs/ without touching docs/data/."""
    docs_dir.mkdir(parents=True, exist_ok=True)
    (docs_dir / ".nojekyll").write_text("", encoding="utf-8")

    for item in web_dir.iterdir():
        dest = docs_dir / item.name
        if item.is_dir():
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(item, dest)
        else:
            shutil.copy2(item, dest)
