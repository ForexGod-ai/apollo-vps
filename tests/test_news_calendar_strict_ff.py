"""Strict FF loader — no manual merge when upcoming_news is FF-sourced."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import news_calendar_utils as ncu

def test_load_high_impact_skips_manual_when_ff_sourced(tmp_path, monkeypatch):
    now = datetime.now(timezone.utc)
    future = now + __import__("datetime").timedelta(days=3)
    manual_day = now + __import__("datetime").timedelta(days=5)
    upcoming = tmp_path / "upcoming_news.json"
    manual_path = tmp_path / "economic_calendar.json"
    upcoming.write_text(
        json.dumps({
            "source_provider": "forexfactory_html",
            "sync_status": "ok",
            "last_updated": now.isoformat(),
            "events": [{
                "date": future.strftime("%Y-%m-%d"),
                "time": "07:35",
                "datetime_utc": future.replace(
                    hour=7, minute=35, second=0, microsecond=0,
                ).isoformat(),
                "currency": "JPY",
                "event": "BOJ Gov Ueda Speaks",
                "impact": "High",
                "forecast": "",
                "previous": "",
                "source": "forexfactory_html",
            }],
        }),
        encoding="utf-8",
    )
    manual_path.write_text(
        json.dumps({
            "custom_events_manual": [{
                "date": manual_day.strftime("%Y-%m-%d"),
                "time": "12:30",
                "datetime_utc": manual_day.replace(
                    hour=12, minute=30, second=0, microsecond=0,
                ).isoformat(),
                "currency": "USD",
                "event": "Unemployment Claims",
                "impact": "High",
                "forecast": "",
                "previous": "",
            }],
        }),
        encoding="utf-8",
    )
    monkeypatch.setattr(ncu, "UPCOMING_NEWS_FILE", upcoming)
    monkeypatch.setattr(ncu, "CALENDAR_FILE", manual_path)

    events = ncu.load_high_impact_events(days_ahead=14)
    titles = {e["event"] for e in events}
    assert "BOJ Gov Ueda Speaks" in titles
    assert "Unemployment Claims" not in titles
