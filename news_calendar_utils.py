#!/usr/bin/env python3
"""
V39.5 — Shared economic calendar loader for executor, monitor, and fetcher.

Priority: data/upcoming_news.json → economic_calendar.json (all custom_events_* sections).
All datetimes normalized to UTC.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

SCRIPT_DIR = Path(__file__).parent.resolve()
UPCOMING_NEWS_FILE = SCRIPT_DIR / "data" / "upcoming_news.json"
CALENDAR_FILE = SCRIPT_DIR / "economic_calendar.json"

MAJOR_CURRENCIES = ["USD", "EUR", "GBP", "JPY", "AUD", "NZD", "CAD", "CHF"]

# Liquidity Sniper windows (minutes)
NEW_ENTRY_BLOCK_BEFORE_MIN = 15
BE_PROTECT_BEFORE_MIN = 2


def get_affected_currencies(symbol: str) -> Set[str]:
    """Map trading symbol to currencies affected by macro news."""
    symbol_upper = symbol.upper().replace(" ", "").replace("/", "")
    affected: Set[str] = set()
    for ccy in MAJOR_CURRENCIES:
        if ccy in symbol_upper:
            affected.add(ccy)
    if any(x in symbol_upper for x in ("BTC", "XAU", "GOLD")):
        affected.add("USD")
    return affected


def parse_event_datetime(event: Dict) -> Optional[datetime]:
    """Parse event dict to timezone-aware UTC datetime."""
    dt_str = event.get("datetime_utc") or event.get("datetime") or event.get("time_iso")
    if dt_str:
        try:
            dt = datetime.fromisoformat(str(dt_str).replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except Exception:
            pass

    date_str = event.get("date", "")
    time_str = event.get("time", "12:00")
    if not date_str:
        return None
    if str(time_str).lower() in ("tentative", "all day", "day"):
        time_str = "00:00"
    try:
        dt = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
        return dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def _normalize_event(raw: Dict, source: str) -> Optional[Dict]:
    impact = str(raw.get("impact", "High")).strip()
    if impact.lower() not in ("high", "high impact expected", "red"):
        return None

    currency = str(raw.get("currency", "")).upper()
    if currency not in MAJOR_CURRENCIES:
        return None

    event_dt = parse_event_datetime(raw)
    if event_dt is None:
        return None

    return {
        "date": event_dt.strftime("%Y-%m-%d"),
        "time": event_dt.strftime("%H:%M"),
        "datetime_utc": event_dt.isoformat(),
        "currency": currency,
        "event": raw.get("event") or raw.get("title") or "Unknown",
        "impact": "High",
        "forecast": str(raw.get("forecast", "") or ""),
        "previous": str(raw.get("previous", "") or ""),
        "source": source,
    }


def load_from_upcoming_news(days_ahead: int = 14) -> List[Dict]:
    if not UPCOMING_NEWS_FILE.exists():
        return []

    try:
        with open(UPCOMING_NEWS_FILE, "r", encoding="utf-8") as f:
            payload = json.load(f)
    except Exception:
        return []

    if isinstance(payload, dict):
        raw_events = payload.get("events", [])
    elif isinstance(payload, list):
        raw_events = payload
    else:
        return []

    now = datetime.now(timezone.utc)
    end = now + timedelta(days=days_ahead)
    events: List[Dict] = []

    for raw in raw_events:
        norm = _normalize_event(raw, raw.get("source", "upcoming_news"))
        if norm is None:
            continue
        dt = parse_event_datetime(norm)
        if dt is None or dt < now - timedelta(hours=1) or dt > end:
            continue
        events.append(norm)

    return events


def load_from_manual_calendar(days_ahead: int = 14) -> List[Dict]:
    if not CALENDAR_FILE.exists():
        return []

    try:
        with open(CALENDAR_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return []

    now = datetime.now(timezone.utc)
    end = now + timedelta(days=days_ahead)
    events: List[Dict] = []

    for key, section in data.items():
        if not key.startswith("custom_events_") or not isinstance(section, list):
            continue
        for raw in section:
            norm = _normalize_event(raw, "manual_calendar")
            if norm is None:
                continue
            dt = parse_event_datetime(norm)
            if dt is None or dt < now - timedelta(hours=1) or dt > end:
                continue
            events.append(norm)

    return events


def news_strict_ff_enabled() -> bool:
    return os.getenv("NEWS_STRICT_FF", "1").strip().lower() not in ("0", "false", "no")


def read_upcoming_news_payload() -> dict:
    if not UPCOMING_NEWS_FILE.exists():
        return {}
    try:
        with open(UPCOMING_NEWS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def news_sync_failed(payload: Optional[dict] = None) -> bool:
    """True when last JSON write recorded a failed FF sync (not a true all-clear)."""
    payload = payload if payload is not None else read_upcoming_news_payload()
    if not payload:
        return False
    provider = str(payload.get("source_provider") or "").lower()
    sync_status = str(payload.get("sync_status") or "").lower()
    if provider == "sync_failed" or sync_status == "failed":
        return True
    high_count = payload.get("high_count")
    if provider == "sync_failed" and (high_count == 0 or high_count is None):
        return True
    return False


def upcoming_news_ff_sourced(payload: dict) -> bool:
    provider = str(payload.get("source_provider") or "").lower()
    sync_status = str(payload.get("sync_status") or "").lower()
    if provider == "sync_failed" or sync_status == "failed":
        return False
    if provider in (
        "forexfactory_html",
        "forexfactory_mirror",
        "forexfactory_merged",
    ):
        return True
    raw = payload.get("events") or []
    if not raw:
        return False
    return all(
        str(e.get("source", "")).startswith("forexfactory")
        for e in raw
        if isinstance(e, dict)
    )


def load_high_impact_events(days_ahead: int = 14) -> List[Dict]:
    """
    Unified loader for /news, executor BE guard, and liquidity sniper blackout.

    Priority: data/upcoming_news.json (FF scrape/sync) → manual calendar only when not strict FF.
    All consumers should use this — do not read economic_calendar.json directly.
    """
    upcoming = load_from_upcoming_news(days_ahead=days_ahead)

    if news_strict_ff_enabled() and UPCOMING_NEWS_FILE.exists():
        try:
            with open(UPCOMING_NEWS_FILE, "r", encoding="utf-8") as f:
                payload = json.load(f)
            if isinstance(payload, dict) and upcoming_news_ff_sourced(payload):
                upcoming.sort(key=lambda e: e.get("datetime_utc", ""))
                return upcoming
        except Exception:
            pass

    manual = load_from_manual_calendar(days_ahead=days_ahead)

    seen: Set[str] = set()
    merged: List[Dict] = []

    for event in upcoming + manual:
        key = f"{event['currency']}_{event['event']}_{event['date']}_{event['time']}"
        if key in seen:
            continue
        seen.add(key)
        merged.append(event)

    merged.sort(key=lambda e: e.get("datetime_utc", ""))
    return merged


DEFAULT_NEWS_REFRESH_MAX_AGE_HOURS = 6.0


def upcoming_news_age_hours(
    now: Optional[datetime] = None,
) -> Optional[float]:
    """Hours since last_updated on upcoming_news.json; None if missing/unparseable."""
    now = now or datetime.now(timezone.utc)
    payload = read_upcoming_news_payload()
    if not payload:
        return None if not UPCOMING_NEWS_FILE.exists() else 9999.0
    lu = payload.get("last_updated")
    if not lu:
        return 9999.0
    try:
        lu_dt = datetime.fromisoformat(str(lu).replace("Z", "+00:00"))
        if lu_dt.tzinfo is None:
            lu_dt = lu_dt.replace(tzinfo=timezone.utc)
        return (now - lu_dt.astimezone(timezone.utc)).total_seconds() / 3600.0
    except Exception:
        return 9999.0


def needs_upcoming_news_live_refresh(
    days_ahead: int = 7,
    max_age_hours: float = DEFAULT_NEWS_REFRESH_MAX_AGE_HOURS,
    *,
    force: bool = False,
) -> Tuple[bool, str]:
    """
    True when live news_fetcher refresh should run before WAR MAP / reports.
    """
    if force:
        return True, "forced"

    if not UPCOMING_NEWS_FILE.exists():
        return True, "missing_file"

    payload = read_upcoming_news_payload()
    if news_sync_failed(payload):
        return True, "sync_failed"

    age = upcoming_news_age_hours()
    if age is None or age > max_age_hours:
        return True, "stale"

    horizon = load_from_upcoming_news(days_ahead=days_ahead)
    if not horizon:
        return True, "empty_window"

    return False, ""


def ensure_upcoming_news_fresh(
    days_ahead: int = 14,
    horizon_days: int = 7,
    max_age_hours: float = DEFAULT_NEWS_REFRESH_MAX_AGE_HOURS,
    *,
    force: bool = False,
    reason: str = "",
) -> Dict:
    """
    Conditionally run news_fetcher.refresh_upcoming_news (in-process, no subprocess).
    """
    need, why = needs_upcoming_news_live_refresh(
        days_ahead=horizon_days,
        max_age_hours=max_age_hours,
        force=force,
    )
    if not need:
        return {"skipped": True, "trigger": "", "reason": reason}

    from news_fetcher import refresh_upcoming_news

    note = f"{reason}:{why}" if reason else why
    result = refresh_upcoming_news(days_ahead=days_ahead, sync_note=note)
    result["skipped"] = False
    result["trigger"] = why
    result["reason"] = reason
    return result


def minutes_until_event(event: Dict, now: Optional[datetime] = None) -> Optional[float]:
    """Positive = event in future; negative = event passed."""
    dt = parse_event_datetime(event)
    if dt is None:
        return None
    now = now or datetime.now(timezone.utc)
    return (dt - now).total_seconds() / 60.0


def find_relevant_events(
    symbol: str,
    days_ahead: int = 1,
    high_only: bool = True,
) -> List[Tuple[Dict, float]]:
    """Return (event, minutes_until) for symbol's currencies."""
    currencies = get_affected_currencies(symbol)
    if not currencies:
        return []

    results: List[Tuple[Dict, float]] = []
    for event in load_high_impact_events(days_ahead=days_ahead):
        if high_only and event.get("impact", "").lower() != "high":
            continue
        if event.get("currency", "").upper() not in currencies:
            continue
        mins = minutes_until_event(event)
        if mins is None:
            continue
        results.append((event, mins))

    return results


def liquidity_sniper_blocks_new_entry(symbol: str) -> str:
    """
    Block NEW entries 15 minutes before HIGH impact (spread/slippage protection).
    Returns block reason or empty string if clear.
    """
    for event, mins in find_relevant_events(symbol, days_ahead=1):
        if 0 <= mins <= NEW_ENTRY_BLOCK_BEFORE_MIN:
            name = event.get("event", "Unknown")
            ccy = event.get("currency", "")
            return (
                f"LIQUIDITY SNIPER: {ccy} {name} in {mins:.0f}min "
                f"— new entry blocked (spread protection, scanner active)"
            )
    return ""


def liquidity_sniper_be_candidates(symbol: Optional[str] = None) -> List[Tuple[Dict, float]]:
    """
    Events in T-2min window for BE protection on open positions.
    Optional symbol filter.
    """
    candidates: List[Tuple[Dict, float]] = []
    seen_keys: Set[str] = set()

    events = load_high_impact_events(days_ahead=1)
    now = datetime.now(timezone.utc)

    for event in events:
        key = f"{event['currency']}_{event['event']}_{event['date']}_{event['time']}"
        if key in seen_keys:
            continue

        dt = parse_event_datetime(event)
        if dt is None:
            continue

        mins = (dt - now).total_seconds() / 60.0
        # Window: 1.5 to 2.5 minutes before event (executor polls ~5s)
        if not (BE_PROTECT_BEFORE_MIN - 0.5 <= mins <= BE_PROTECT_BEFORE_MIN + 0.5):
            continue

        if symbol:
            currencies = get_affected_currencies(symbol)
            if event.get("currency", "").upper() not in currencies:
                continue

        seen_keys.add(key)
        candidates.append((event, mins))

    return candidates
