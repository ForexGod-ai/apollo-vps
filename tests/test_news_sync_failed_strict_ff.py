"""sync_failed upcoming_news.json — manual fallback + Telegram messaging."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import news_calendar_utils as ncu


FIXED_NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)


def test_upcoming_news_ff_sourced_false_on_sync_failed():
    assert ncu.upcoming_news_ff_sourced({
        "source_provider": "sync_failed",
        "sync_status": "failed",
        "events": [],
    }) is False


def test_load_high_impact_uses_manual_when_sync_failed(tmp_path, monkeypatch):
    now = datetime.now(timezone.utc)
    event_day = now + __import__("datetime").timedelta(days=2)
    upcoming = tmp_path / "upcoming_news.json"
    manual_path = tmp_path / "economic_calendar.json"
    upcoming.write_text(
        json.dumps({
            "source_provider": "sync_failed",
            "sync_status": "failed",
            "sync_note": "mirror down",
            "last_updated": now.isoformat(),
            "events": [],
        }),
        encoding="utf-8",
    )
    manual_path.write_text(
        json.dumps({
            "custom_events_december_2026": [{
                "date": event_day.strftime("%Y-%m-%d"),
                "time": "13:30",
                "datetime_utc": event_day.replace(
                    hour=13, minute=30, second=0, microsecond=0,
                ).isoformat(),
                "currency": "USD",
                "event": "Core CPI m/m",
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
    assert any(e["event"] == "Core CPI m/m" for e in events)


def test_handle_news_sync_failed_message(monkeypatch, tmp_path):
    now = datetime.now(timezone.utc)
    upcoming = tmp_path / "data" / "upcoming_news.json"
    manual_empty = tmp_path / "economic_calendar.json"
    upcoming.parent.mkdir(parents=True, exist_ok=True)
    manual_empty.write_text("{}", encoding="utf-8")
    upcoming.write_text(
        json.dumps({
            "source_provider": "sync_failed",
            "sync_status": "failed",
            "sync_note": "HTML 0 parsed",
            "last_updated": now.isoformat(),
            "events": [],
        }),
        encoding="utf-8",
    )
    monkeypatch.setattr(ncu, "UPCOMING_NEWS_FILE", upcoming)
    monkeypatch.setattr(ncu, "CALENDAR_FILE", manual_empty)
    monkeypatch.setenv("NEWS_STRICT_FF", "1")
    monkeypatch.setenv("NEWS_REFRESH_ON_CMD", "0")

    from telegram_command_center import TelegramCommandCenter

    cc = TelegramCommandCenter.__new__(TelegramCommandCenter)
    msg = cc.handle_news_command()
    assert "Eroare sincronizare calendar Forex Factory" in msg
    assert "All clear" not in msg
    assert "HTML 0 parsed" in msg