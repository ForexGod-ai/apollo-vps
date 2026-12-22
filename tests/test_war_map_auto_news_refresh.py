"""WAR MAP auto-refresh via news_fetcher before building the message."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest

import news_calendar_utils as ncu
from news_calendar_monitor import NewsCalendarMonitor


def test_needs_refresh_on_empty_window(tmp_path, monkeypatch):
    upcoming = tmp_path / "upcoming_news.json"
    upcoming.write_text(
        json.dumps({
            "last_updated": datetime.now(timezone.utc).isoformat(),
            "sync_status": "ok",
            "source_provider": "forexfactory_mirror",
            "events": [],
            "high_count": 0,
        }),
        encoding="utf-8",
    )
    monkeypatch.setattr(ncu, "UPCOMING_NEWS_FILE", upcoming)
    need, why = ncu.needs_upcoming_news_live_refresh(days_ahead=7)
    assert need is True
    assert why == "empty_window"


def test_ensure_refresh_calls_fetcher(tmp_path, monkeypatch):
    upcoming = tmp_path / "upcoming_news.json"
    monkeypatch.setattr(ncu, "UPCOMING_NEWS_FILE", upcoming)
    calls = []

    def _fake_refresh(days_ahead=14, debug=False, *, sync_note=None):
        calls.append(sync_note)
        return {
            "saved": True,
            "ok": True,
            "event_count": 3,
            "sync_failed": False,
            "source_provider": "forexfactory_mirror",
        }

    import news_fetcher as nf

    monkeypatch.setattr(nf, "refresh_upcoming_news", _fake_refresh)
    result = ncu.ensure_upcoming_news_fresh(reason="test_war_map", horizon_days=7)
    assert not result.get("skipped")
    assert calls
    assert "test_war_map:missing_file" in calls[0]


def test_war_map_tick_refreshes_before_send_when_stale(monkeypatch):
    monitor = NewsCalendarMonitor()
    monitor.alerts_enabled = False
    now = datetime(2026, 1, 4, 23, 0, 0)  # Sunday

    refresh_calls = []

    def _fake_ensure(reason, force=False, max_age_hours=6.0):
        refresh_calls.append({"reason": reason, "force": force})
        return {"skipped": False, "ok": True, "event_count": 0}

    monkeypatch.setattr(monitor, "_ensure_news_cache_fresh", _fake_ensure)
    monkeypatch.setattr(monitor, "_load_pending_news_retry", lambda: None)
    monkeypatch.setattr(monitor, "_should_send_war_map", lambda: True)
    monkeypatch.setattr(monitor, "_load_calendar_events", lambda days_ahead=7: [])
    monkeypatch.setattr(
        ncu,
        "read_upcoming_news_payload",
        lambda: {
            "sync_status": "ok",
            "source_provider": "forexfactory_mirror",
            "events": [],
        },
    )
    monkeypatch.setattr(ncu, "news_sync_failed", lambda _p: False)

    armed = []
    monkeypatch.setattr(
        monitor,
        "_arm_war_map_news_retry",
        lambda n, attempts=0: armed.append(attempts),
    )
    monkeypatch.setattr(monitor, "_send_war_map_telegram", MagicMock())

    monitor._war_map_tick(now)

    assert refresh_calls and refresh_calls[0]["reason"] == "pre_war_map"
    assert armed == [1]
    monitor._send_war_map_telegram.assert_not_called()


def test_war_map_tick_sends_after_retry_when_events_appear(monkeypatch):
    monitor = NewsCalendarMonitor()
    monitor.alerts_enabled = False
    now = datetime(2026, 1, 5, 0, 20, 0)

    monkeypatch.setattr(
        monitor,
        "_load_pending_news_retry",
        lambda: {
            "week_key": "2026-W01",
            "attempts": 1,
            "next_retry_at": (now - timedelta(minutes=1)).isoformat(),
        },
    )
    monkeypatch.setattr(monitor, "_war_map_sent_week", None)

    refresh_calls = []
    monkeypatch.setattr(
        monitor,
        "_ensure_news_cache_fresh",
        lambda reason, force=False, max_age_hours=6.0: refresh_calls.append(force),
    )

    class _Ev:
        impact = "High"
        currency = "USD"
        event = "CPI"
        forecast = ""
        time = datetime(2026, 1, 6, 12, 0, 0)

    monkeypatch.setattr(
        monitor,
        "_load_calendar_events",
        lambda days_ahead=7: [_Ev()],
    )
    monkeypatch.setattr(
        monitor,
        "_filter_war_map_hi_events",
        lambda _events: [(now + timedelta(days=1), _Ev())],
    )
    monkeypatch.setattr(
        ncu,
        "read_upcoming_news_payload",
        lambda: {"sync_status": "ok", "events": [{"impact": "High"}]},
    )
    monkeypatch.setattr(ncu, "news_sync_failed", lambda _p: False)

    sent = []
    monkeypatch.setattr(
        monitor,
        "_send_war_map_telegram",
        lambda msg, wk: sent.append(wk) or True,
    )

    monitor._war_map_tick(now)

    assert refresh_calls == [True]
    assert sent == ["2026-W01"]