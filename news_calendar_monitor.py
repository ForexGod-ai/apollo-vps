#!/usr/bin/env python3
"""
🗞️ NEWS CALENDAR MONITOR V2.0 - ALWAYS-ON DAEMON
──────────────────
✨ Glitch in Matrix by ФорексГод ✨
🧠 AI-Powered • 💎 Smart Money

Forex News Calendar Monitor - Continuous Background Daemon
Monitors high-impact economic events and sends Telegram alerts
Uses ForexFactory calendar with Selenium to bypass Cloudflare

🆕 V13.2 Features:
✅ Always-On Daemon (infinite loop, never exits) — 24/7, fără excepții
✅ Știrile = combustibil, NU obstacol — ZERO trade blocking
✅ Sniper Alert minimalist: ⚡ VOLATILITY RADAR format
✅ Timezone chirurgical: Europe/Bucharest strict (EET/EEST)
✅ Auto-retry on errors (graceful degradation)
✅ Watchdog-compatible (always shows RUNNING status)

Usage:
    python3 news_calendar_monitor.py [--interval HOURS]
    
    --interval: Hours between calendar checks (default: 24)
──────────────────
"""

import os
import sys
import time
import argparse

# fcntl is Unix-only — not available on Windows
try:
    import fcntl
    HAS_FCNTL = True
except ImportError:
    HAS_FCNTL = False
from datetime import datetime, timedelta
from typing import List, Dict, Optional
from pathlib import Path
from dotenv import load_dotenv
from loguru import logger

# Try importing optional dependencies with graceful fallback
try:
    from bs4 import BeautifulSoup
    HAS_BS4 = True
except ImportError:
    logger.warning("⚠️ BeautifulSoup4 not installed - HTML parsing disabled")
    HAS_BS4 = False

try:
    import requests
    HAS_REQUESTS = True
except ImportError:
    logger.warning("⚠️ requests not installed - HTTP fetching disabled")
    HAS_REQUESTS = False

try:
    from selenium import webdriver
    from selenium.webdriver.chrome.service import Service
    from selenium.webdriver.chrome.options import Options
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC
    from webdriver_manager.chrome import ChromeDriverManager
    HAS_SELENIUM = True
except ImportError:
    logger.warning("⚠️ Selenium not installed - Web scraping disabled")
    HAS_SELENIUM = False

try:
    import pytz
    HAS_PYTZ = True
except ImportError:
    logger.warning("⚠️ pytz not installed - Timezone handling limited")
    HAS_PYTZ = False

load_dotenv()

# Configure logger (remove default, add custom)
# Windows VPS fix: wrap stdout with UTF-8 to prevent UnicodeEncodeError on emoji
import io as _io
_safe_stdout = _io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace') if hasattr(sys.stdout, 'buffer') else sys.stdout
logger.remove()
logger.add(
    _safe_stdout,
    format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {message}",
    level="INFO",
    colorize=False
)
_LOG_DIR = Path(__file__).parent / "logs"
_LOG_DIR.mkdir(exist_ok=True)
logger.add(
    str(_LOG_DIR / "news_calendar.log"),
    format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {message}",
    level="DEBUG",
    rotation="10 MB",
    retention="7 days",
    compression="zip"
)


class NewsEvent:
    """Represents a single economic news event"""
    
    def __init__(self, time: datetime, currency: str, impact: str, event: str, actual: str = "", forecast: str = "", previous: str = ""):
        self.time = time
        self.currency = currency
        self.impact = impact  # LOW, MEDIUM, HIGH
        self.event = event
        self.actual = actual
        self.forecast = forecast
        self.previous = previous
    
    def __repr__(self):
        return f"NewsEvent({self.currency} - {self.event} at {self.time})"


# ═══════════════════════════════════════════════════════════════════
# 🏦 V38 MACRO RATES — live service (macro_rates.py)
# ═══════════════════════════════════════════════════════════════════

from macro_rates import (
    CENTRAL_BANK_RATES,
    FALLBACK_RATES,
    FLAGS as _FLAGS,
    CARRY_PAIRS as _CARRY_PAIRS,
)

# Central bank names (for display / future use)
_CB_NAMES = {
    "USD": "Federal Reserve (Fed)",
    "EUR": "European Central Bank (ECB)",
    "GBP": "Bank of England (BOE)",
    "JPY": "Bank of Japan (BOJ)",
    "AUD": "Reserve Bank of Australia (RBA)",
    "NZD": "Reserve Bank of New Zealand (RBNZ)",
    "CAD": "Bank of Canada (BOC)",
    "CHF": "Swiss National Bank (SNB)",
}


class NewsCalendarMonitor:
    """
    Monitors forex economic calendar and sends alerts — V12.2 Intelligence Preemptiv
    
    Scheduler:
      • Sunday 23:00 EET  → 📋 WAR MAP (weekly High Impact grouped by day)
      • Every minute       → ⚠️ 15-MIN SNIPER ALERT before any High Impact event
      • Monday 09:00 EET  → 🏦 MACRO WEEKLY TABLE (central bank rates)
    """

    def __init__(self):
        self.bot_token = os.getenv('TELEGRAM_BOT_TOKEN')
        self.chat_id = os.getenv('TELEGRAM_CHAT_ID')

        if HAS_REQUESTS:
            self.base_url = f"https://api.telegram.org/bot{self.bot_token}"

        # 🏦 V11.0 MACRO: last sent date tracker (avoid double-send on same Monday)
        self._macro_last_sent_date: Optional[str] = None
        # Persistent fail-safe: survives restarts — stores last sent date on disk
        self._macro_sent_file = Path(__file__).parent / 'data' / 'macro_report_last_sent.txt'
        self._load_macro_sent_date()  # restore from disk on startup
        # Live rates override (populated by fetch_live_cb_rates)
        self._live_rates: Dict[str, float] = {}

        # ━━━ V12.2: SNIPER ALERT state ━━━
        # Set of (event_date_str, currency, event_name) already alerted — prevents duplicate fires
        # V13.4: persistent on disk — survives watchdog restarts
        self._sniper_alerted: set = set()
        self._sniper_alerted_file = Path(__file__).parent / 'data' / 'sniper_alerted.json'
        self._load_sniper_alerted()  # restore from disk
        # War Map: ISO-date of Monday already sent (Sunday night report covers upcoming Mon-Fri)
        self._war_map_sent_week: Optional[str] = None
        self._war_map_sent_file = Path(__file__).parent / 'data' / 'war_map_last_sent.txt'
        self._load_war_map_sent_week()  # restore from disk
        self._pending_news_retry_file = (
            Path(__file__).parent / 'data' / 'pending_news_retry.json'
        )
        self._last_news_scheduled_slot: Optional[str] = None
        self._last_periodic_news_refresh: Optional[datetime] = None
        self._war_map_retry_minutes = int(
            os.getenv("WAR_MAP_NEWS_RETRY_MIN", "20"),
        )
        self._war_map_max_retries = int(
            os.getenv("WAR_MAP_NEWS_MAX_RETRIES", "24"),
        )
        
        # Timezone for Romania (Europe/Bucharest — EET/EEST automatic)
        if HAS_PYTZ:
            self.local_tz = pytz.timezone('Europe/Bucharest')
            self.utc_tz = pytz.UTC
        else:
            self.local_tz = None
            self.utc_tz = None

        if not self.bot_token or not self.chat_id:
            logger.warning("⚠️ TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID not set - alerts disabled")
            self.alerts_enabled = False
        else:
            self.alerts_enabled = True
        
        # Critical news keywords to highlight
        self.critical_keywords = [
            # Super critical - major market movers
            'NFP', 'Non-Farm', 'Payroll',
            'FOMC', 'Fed', 'Interest Rate', 'Bank Rate', 'Official Bank Rate',
            'CPI', 'Inflation', 'Core CPI', 'Median CPI', 'Trimmed CPI',
            'GDP', 'Gross Domestic',
            
            # Central banks & policy decisions
            'Central Bank', 'ECB', 'BOE', 'BOJ',
            'Monetary Policy', 'MPC', 'Rate Decision',
            'Main Refinancing', 'Refinancing Rate',
            
            # Employment & labor
            'Employment', 'Unemployment', 'Claimant Count',
            'ADP', 'Weekly Employment', 'Hourly Earnings', 'Average Earnings',
            
            # Key economic indicators
            'Retail Sales', 'Core Retail Sales',
            'PMI', 'Flash PMI', 'Manufacturing PMI', 'Services PMI',
            'Flash Manufacturing', 'Flash Services',
            
            # Central bank officials (governors)
            'Bailey', 'Lagarde', 'Powell'
        ]
        
        # Major currencies we trade
        self.major_currencies = ['USD', 'EUR', 'GBP', 'JPY', 'AUD', 'NZD', 'CAD', 'CHF']

    def _format_ro_time(self, dt) -> tuple:
        """Convert event time to Romania local — returns (HH:MM, EET|EEST)."""
        if self.local_tz:
            if dt.tzinfo is None:
                dt = self.utc_tz.localize(dt)
            local = dt.astimezone(self.local_tz)
            label = local.tzname() or 'RO'
            return local.strftime('%H:%M'), label
        return dt.strftime('%H:%M'), 'RO'

    def _load_calendar_events(self, days_ahead: int = 7) -> List['NewsEvent']:
        """V37.15: upcoming_news.json (UTC ISO) → manual calendar → cTrader."""
        events = self.fetch_upcoming_news_json(days_ahead=days_ahead)
        if events:
            logger.info(f"📡 Using upcoming_news.json ({len(events)} events)")
            return events
        events = self.fetch_manual_calendar(days_ahead=days_ahead)
        if events:
            return events
        return self.fetch_ctrader_calendar(days_ahead=days_ahead)

    def fetch_upcoming_news_json(self, days_ahead: int = 7) -> List['NewsEvent']:
        """Load events from data/upcoming_news.json (datetime_utc from news_fetcher)."""
        try:
            import json as _json
            news_file = Path(__file__).parent / 'data' / 'upcoming_news.json'
            if not news_file.exists():
                return []

            with open(news_file, 'r', encoding='utf-8') as f:
                payload = _json.load(f)

            if isinstance(payload, dict):
                raw_events = payload.get('events', [])
            elif isinstance(payload, list):
                raw_events = payload
            else:
                return []

            if not raw_events:
                return []

            now = datetime.now(self.local_tz) if self.local_tz else datetime.now()
            end_date = now + timedelta(days=days_ahead)
            events = []

            for e in raw_events:
                try:
                    impact_raw = str(e.get('impact', '')).strip()
                    impact_norm = impact_raw.lower()
                    if impact_norm not in ('high', 'high impact expected', 'red'):
                        continue

                    currency = e.get('currency', '')
                    if currency not in self.major_currencies:
                        continue

                    dt_str = e.get('datetime_utc') or e.get('datetime', '')
                    if not dt_str:
                        continue

                    event_dt = datetime.fromisoformat(str(dt_str).replace('Z', '+00:00'))
                    if event_dt.tzinfo is None:
                        event_dt = self.utc_tz.localize(event_dt)
                    event_local = event_dt.astimezone(self.local_tz)

                    if event_local < now or event_local > end_date:
                        continue

                    impact = 'High Impact Expected' if impact_norm != 'high impact expected' else impact_raw
                    events.append(NewsEvent(
                        time=event_local,
                        currency=currency,
                        impact=impact,
                        event=e.get('event', 'Unknown'),
                        actual='',
                        forecast=str(e.get('forecast', '') or ''),
                        previous=str(e.get('previous', '') or ''),
                    ))
                except Exception as ex:
                    logger.debug(f"upcoming_news parse skip: {ex}")
                    continue

            logger.info(f"✅ Loaded {len(events)} events from upcoming_news.json")
            return events
        except Exception as e:
            logger.warning(f"⚠️ upcoming_news.json unavailable: {e}")
            return []

    def fetch_manual_calendar(self, days_ahead: int = 7) -> List[NewsEvent]:
        """
        Fetch events from local JSON file
        Most reliable method - manually curated events
        """
        try:
            import json
            from pathlib import Path
            
            logger.info("📅 Loading manual calendar from economic_calendar.json...")
            
            calendar_file = Path(__file__).parent / 'economic_calendar.json'
            
            if not calendar_file.exists():
                logger.error("❌ economic_calendar.json not found!")
                return []
            
            now = datetime.now()  # Define now BEFORE using it
            
            with open(calendar_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            # Try current month + next month (needed when days_ahead spans month boundary)
            current_month = now.strftime("%B_%Y").lower()  # e.g., "march_2026"
            section_name = f'custom_events_{current_month}'
            
            # Calculate next month key
            from calendar import monthrange
            next_month_dt = now.replace(day=1) + timedelta(days=32)
            next_month_key = f'custom_events_{next_month_dt.strftime("%B_%Y").lower()}'
            
            custom_events = data.get(section_name, [])
            next_events = data.get(next_month_key, [])
            
            if custom_events:
                logger.info(f"✅ Using events from '{section_name}' ({len(custom_events)} total events)")
            if next_events:
                logger.info(f"✅ Also loading next month '{next_month_key}' ({len(next_events)} total events)")
                custom_events = custom_events + next_events
            
            if not custom_events:
                # Scan available sections for the most recent one
                available = sorted([k for k in data.keys() if k.startswith('custom_events_')], reverse=True)
                fallback_section = available[0] if available else None
                if fallback_section:
                    custom_events = data.get(fallback_section, [])
                    logger.warning(f"⚠️ Section '{section_name}' not found — using fallback: '{fallback_section}'")
                else:
                    logger.error(f"❌ No event sections found in economic_calendar.json!")
            elif not data.get(section_name):
                logger.warning(f"⚠️ Section '{section_name}' empty — using '{next_month_key}'")
            
            # Use timezone-aware now
            now = datetime.now(self.local_tz)
            end_date = now + timedelta(days=days_ahead)
            
            events = []
            for e in custom_events:
                try:
                    event_date = datetime.strptime(e['date'], '%Y-%m-%d')
                    
                    # Add time if specified
                    if 'time' in e and e['time'] not in ('All Day', '', None):
                        time_parts = e['time'].split(':')
                        event_date = event_date.replace(
                            hour=int(time_parts[0]),
                            minute=int(time_parts[1])
                        )
                        # V37.15: economic_calendar.json stores UTC/GMT times (see add_monthly_events.py).
                        # Use tz:'EET' or tz:'RO' only if the time is already Romania local.
                        tz_field = e.get('tz', 'UTC').upper()
                        if tz_field in ('EET', 'EEST', 'RO', 'BUCHAREST', 'LOCAL'):
                            event_date = self.local_tz.localize(event_date)
                        else:
                            event_date = self.utc_tz.localize(event_date).astimezone(self.local_tz)
                    else:
                        event_date = event_date.replace(hour=9, minute=0)
                        event_date = self.local_tz.localize(event_date)
                    
                    # Check if within date range
                    if event_date < now or event_date > end_date:
                        continue
                    
                    event = NewsEvent(
                        time=event_date,
                        currency=e['currency'],
                        impact=e.get('impact', 'High'),
                        event=e['event'],
                        actual='',
                        forecast=e.get('forecast', ''),
                        previous=e.get('previous', '')
                    )
                    
                    # Mark as critical
                    event.is_critical = e.get('impact') == 'High'
                    
                    events.append(event)
                    
                except Exception as ex:
                    logger.debug(f"Error parsing event: {ex}")
                    continue
            
            logger.info(f"✅ Loaded {len(events)} events from manual calendar")
            return events
            
        except Exception as e:
            logger.error(f"❌ Error loading manual calendar: {e}")
            return []
    
    def fetch_ctrader_calendar(self, days_ahead: int = 7) -> List[NewsEvent]:
        """
        Fetch economic calendar from cTrader Desktop via EconomicCalendarBot
        Much more reliable than web scraping!
        """
        try:
            logger.info("📅 Fetching calendar from cTrader Desktop...")
            
            response = requests.get('http://localhost:8768/calendar', timeout=10)
            
            if response.status_code != 200:
                logger.error(f"❌ Failed to fetch calendar: HTTP {response.status_code}")
                return []
            
            data = response.json()
            
            if not data.get('success'):
                logger.error(f"❌ Calendar fetch failed: {data.get('error', 'Unknown error')}")
                return []
            
            raw_events = data.get('events', [])
            logger.info(f"📊 Received {len(raw_events)} events from cTrader")
            
            # Convert to NewsEvent objects
            events = []
            for e in raw_events:
                try:
                    event_time = datetime.strptime(e['time'], '%Y-%m-%d %H:%M:%S')
                    if self.utc_tz and event_time.tzinfo is None:
                        event_time = self.utc_tz.localize(event_time).astimezone(self.local_tz)

                    event = NewsEvent(
                        time=event_time,
                        currency=e['currency'],
                        impact=e['impact'],
                        event=e['event'],
                        actual=str(e['actual']) if e['actual'] else '',
                        forecast=str(e['forecast']) if e['forecast'] else '',
                        previous=str(e['previous']) if e['previous'] else ''
                    )
                    
                    # Mark critical events
                    event.is_critical = any(
                        keyword.lower() in e['event'].lower() 
                        for keyword in self.critical_keywords
                    )
                    
                    events.append(event)
                except Exception as ex:
                    logger.debug(f"Error parsing event: {ex}")
                    continue
            
            logger.info(f"✅ Parsed {len(events)} calendar events")
            return events
            
        except requests.exceptions.ConnectionError:
            logger.error("❌ Cannot connect to cTrader Desktop on localhost:8768")
            logger.error("💡 Make sure EconomicCalendarBot is running in cTrader!")
            return []
        except Exception as e:
            logger.error(f"❌ Error fetching calendar: {e}")
            return []
    
    def fetch_forexfactory_calendar(self, days_ahead: int = 2) -> List[NewsEvent]:
        """
        Fetch upcoming news from ForexFactory calendar using Selenium
        Uses real browser to bypass Cloudflare protection
        
        IMPORTANT: ForexFactory returns blank/limited data when scraping WEEK view for bots.
        Must scrape EACH DAY individually (day=dec15.2025 instead of week=dec14.2025)
        """
        driver = None
        all_events = []
        
        try:
            logger.info("📰 Fetching ForexFactory calendar...")
            
            # Calculate individual days to fetch
            now = datetime.now()
            days_to_fetch = []
            
            for day_offset in range(days_ahead + 1):
                fetch_date = now + timedelta(days=day_offset)
                day_param = fetch_date.strftime('%b%d.%Y').lower()  # e.g., "dec15.2025"
                days_to_fetch.append((fetch_date, day_param))
            
            logger.info(f"📅 Will fetch {len(days_to_fetch)} day(s): {', '.join([d[1] for d in days_to_fetch])}")
            
            # Setup Chrome options for headless browsing
            chrome_options = Options()
            chrome_options.add_argument('--headless')
            chrome_options.add_argument('--no-sandbox')
            chrome_options.add_argument('--disable-dev-shm-usage')
            chrome_options.add_argument('--disable-blink-features=AutomationControlled')
            chrome_options.add_experimental_option("excludeSwitches", ["enable-automation"])
            chrome_options.add_experimental_option('useAutomationExtension', False)
            chrome_options.add_argument('user-agent=Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')
            
            # Initialize driver once for all days
            service = Service(ChromeDriverManager().install())
            driver = webdriver.Chrome(service=service, options=chrome_options)
            
            # Fetch each day individually (not week view!)
            for i, (fetch_date, day_param) in enumerate(days_to_fetch):
                # Add delay between requests to avoid rate limiting (except first request)
                if i > 0:
                    delay = 3  # 3 seconds between requests
                    logger.info(f"⏳ Waiting {delay}s before next request...")
                    time.sleep(delay)
                
                url = f"https://www.forexfactory.com/calendar?day={day_param}"
                
                logger.info(f"🌐 Loading {fetch_date.strftime('%a %b %d')}: {url}")
                
                try:
                    driver.get(url)
                    
                    # Wait for calendar table
                    WebDriverWait(driver, 15).until(
                        EC.presence_of_element_located((By.CLASS_NAME, "calendar__table"))
                    )
                    time.sleep(2)  # Extra wait for dynamic content
                except Exception as e:
                    logger.warning(f"⚠️ Failed to load {day_param}: {e}")
                    continue
                
                # Get page source and parse
                html = driver.page_source
                logger.info(f"📥 Received {len(html)} bytes for {day_param}")
                
                soup = BeautifulSoup(html, 'html.parser')
                
                events = []
                current_date = None
                
                # Parse calendar table
                calendar_rows = soup.find_all('tr', class_='calendar__row')
                
                for row in calendar_rows:
                    try:
                        # Get date
                        date_cell = row.find('td', class_='calendar__date')
                        if date_cell and date_cell.text.strip():
                            date_str = date_cell.text.strip()
                            try:
                                # ForexFactory format: "Sun Dec 14" or "Mon Dec 15"
                                # FIX V13.2: use fetch_date.year NOT datetime.now().year
                                # Motivul: dacă scrape-ul e pe 31 Dec la 23:59 și
                                # evenimentul e pe 1 Ian — .now().year ar da anul greșit.
                                if len(date_str.split()) == 3:  # e.g., "Sun Dec 14"
                                    current_date = datetime.strptime(f"{date_str} {fetch_date.year}", "%a %b %d %Y")
                                else:  # e.g., "Dec 14"
                                    current_date = datetime.strptime(f"{date_str} {fetch_date.year}", "%b %d %Y")
                            except Exception as e:
                                logger.debug(f"Error parsing date '{date_str}': {e}")
                        
                        if not current_date:
                            continue
                        
                        # Get time
                        time_cell = row.find('td', class_='calendar__time')
                        if not time_cell:
                            continue
                        
                        time_str = time_cell.text.strip()
                        
                        # Handle different time formats
                        if not time_str or time_str == "All Day" or time_str == "Tentative" or time_str == "":
                            # Use noon as default time for events without specific time
                            event_time = current_date.replace(hour=12, minute=0)
                        else:
                            try:
                                event_time = datetime.strptime(f"{current_date.strftime('%Y-%m-%d')} {time_str}", "%Y-%m-%d %I:%M%p")
                            except Exception as e:
                                logger.debug(f"Error parsing time '{time_str}': {e}")
                                # Default to noon if time parsing fails
                                event_time = current_date.replace(hour=12, minute=0)
                        
                        # Get currency
                        currency_cell = row.find('td', class_='calendar__currency')
                        currency = currency_cell.text.strip() if currency_cell else ""
                        
                        # Get impact - check CSS class for red icon (HIGH impact)
                        impact_cell = row.find('td', class_='calendar__impact')
                        impact = ""
                        is_high_impact = False
                        
                        if impact_cell:
                            impact_span = impact_cell.find('span')
                            if impact_span:
                                # Check if has red impact class
                                span_classes = impact_span.get('class', [])
                                if 'icon--ff-impact-red' in span_classes:
                                    impact = "High Impact Expected"
                                    is_high_impact = True
                                elif 'icon--ff-impact-ora' in span_classes:
                                    impact = "Medium Impact Expected"
                                elif 'icon--ff-impact-yel' in span_classes:
                                    impact = "Low Impact Expected"
                                
                                # Fallback to title attribute
                                if not impact and 'title' in impact_span.attrs:
                                    impact = impact_span['title']
                                    # 🚨 FIX: Use exact match for ForexFactory format
                                    if impact in ["High Impact Expected", "High"]:
                                        is_high_impact = True
                        
                        # Get event name
                        event_cell = row.find('td', class_='calendar__event')
                        event_name = event_cell.text.strip() if event_cell else ""
                        
                        # Get actual, forecast, previous
                        actual_cell = row.find('td', class_='calendar__actual')
                        forecast_cell = row.find('td', class_='calendar__forecast')
                        previous_cell = row.find('td', class_='calendar__previous')
                        
                        actual = actual_cell.text.strip() if actual_cell else ""
                        forecast = forecast_cell.text.strip() if forecast_cell else ""
                        previous = previous_cell.text.strip() if previous_cell else ""
                        
                        # Create event object
                        if event_name and currency:
                            event = NewsEvent(
                                time=event_time,
                                currency=currency,
                                impact=impact,
                                event=event_name,
                                actual=actual,
                                forecast=forecast,
                                previous=previous
                            )
                            events.append(event)
                    
                    except Exception as e:
                        logger.debug(f"Error parsing row: {e}")
                        continue
                
                # Add events from this day to all_events
                all_events.extend(events)
                logger.info(f"✅ Found {len(events)} events on {day_param}")
            
            # Filter events within next N days
            now = datetime.now()
            cutoff = now + timedelta(days=days_ahead)
            
            filtered_events = [
                e for e in all_events
                if now <= e.time <= cutoff
            ]
            
            logger.info(f"✅ Total: {len(all_events)} events, filtered to {len(filtered_events)} upcoming events")
            return filtered_events
        
        except Exception as e:
            logger.error(f"❌ Error fetching ForexFactory calendar: {e}")
            return []
        finally:
            if driver:
                try:
                    driver.quit()
                except:
                    pass
    
    def filter_high_impact_events(self, events: List[NewsEvent]) -> List[NewsEvent]:
        """
        Filter only HIGH impact events for major currencies
        🔥 FIX by ФорексГод: STRICT ForexFactory classification - NO keyword override!
        Critical keywords only ADD warning flags, NOT promote to HIGH
        """
        high_impact = []
        
        for event in events:
            # Check if major currency
            if event.currency not in self.major_currencies:
                continue
            
            # 🚨 STRICT FIX: ONLY accept events ForexFactory marked as HIGH (red icon)
            # Use EXACT match - must be official ForexFactory format
            is_ff_high = event.impact in ["High Impact Expected", "High"]
            
            # Only accept ForexFactory HIGH events
            if is_ff_high:
                # Check if contains critical keywords (for warning flags only)
                is_critical = any(keyword.lower() in event.event.lower() for keyword in self.critical_keywords)
                event.is_critical = is_critical  # Mark for extra warnings in message
                high_impact.append(event)
        
        return high_impact
    
    def format_telegram_message(self, events: List[NewsEvent]) -> str:
        """Format news events into professional Telegram message - COMPACT v4.0"""
        if not events:
            return """✅ *ALL CLEAR*
🟢 *Status:* SAFE TO TRADE
📊 *Next 48h:* No major events
💎 *Risk:* LOW
╼╼╼╼╼╼╼╼
✨ *Glitch in Matrix*
👑 ФорексГод
╼╼╼╼╼╼╼╼"""
        
        # Currency flag emojis
        flags = {
            'USD': '🇺🇸', 'EUR': '🇪🇺', 'GBP': '🇬🇧', 'JPY': '🇯🇵',
            'AUD': '🇦🇺', 'NZD': '🇳🇿', 'CAD': '🇨🇦', 'CHF': '🇨🇭'
        }
        
        # Count critical events
        critical_count = sum(1 for e in events if any(keyword.lower() in e.event.lower() for keyword in ['NFP', 'FOMC', 'CPI', 'Interest Rate', 'GDP']))
        
        # Header - COMPACT
        now = datetime.now(self.local_tz) if self.local_tz else datetime.now()
        message = f"⚡ *NEWS* • {now.strftime('%H:%M')} EET\n"
        message += f"📅 {now.strftime('%a %b %d')}\n"
        if critical_count > 0:
            message += f"🔥 *{critical_count} CRITICAL*\n"
        message += f"📊 {len(events)} HIGH impact (48h)\n"
        message += "╼╼╼╼╼╼╼╼\n"
        
        # Group by date
        events_by_date = {}
        for event in events:
            date_key = event.time.strftime("%A, %B %d")
            if date_key not in events_by_date:
                events_by_date[date_key] = []
            events_by_date[date_key].append(event)
        
        # Display each day
        for date, date_events in events_by_date.items():
            message += f"📍 *{date}*\n"
            message += "╼╼╼╼╼╼╼╼\n"
            for event in date_events:
                flag = flags.get(event.currency, '🏴')
                time_str = event.time.strftime("%H:%M")
                
                # Time until event - SIMPLIFIED
                now = datetime.now(self.local_tz)
                if event.time.tzinfo is None:
                    event_time_aware = self.local_tz.localize(event.time)
                else:
                    event_time_aware = event.time.astimezone(self.local_tz)
                
                time_diff = event_time_aware - now
                hours = int(time_diff.total_seconds() // 3600)
                
                # Countdown with urgency
                if hours < 0:
                    countdown_emoji = "🔴"
                    countdown = "LIVE NOW"
                elif hours < 1:
                    countdown_emoji = "🔴"
                    countdown = f"< 1 HOUR"
                elif hours < 3:
                    countdown_emoji = "🟠"
                    countdown = f"{hours}h"
                elif hours < 12:
                    countdown_emoji = "🟡"
                    countdown = f"{hours}h"
                else:
                    countdown_emoji = "🟢"
                    days = hours // 24
                    if days > 0:
                        countdown = f"{days}d {hours % 24}h"
                    else:
                        countdown = f"{hours}h"
                
                # Detect CRITICAL events
                is_critical = any(keyword.lower() in event.event.lower() 
                                for keyword in ['NFP', 'Non-Farm', 'Payroll', 'FOMC', 'Interest Rate', 'CPI', 'GDP'])
                
                critical_marker = "⚠️" if is_critical else ""
                # Format event line - COMPACT
                message += f"{critical_marker}{flag} *{event.currency}* {event.event}\n"
                message += f"🕐 {time_str} • {countdown_emoji} {countdown}\n"
                if event.forecast:
                    message += f"📊 F:`{event.forecast}` P:`{event.previous or 'N/A'}`\n"
                # Add warnings for CRITICAL
                if is_critical:
                    if 'NFP' in event.event.upper() or 'PAYROLL' in event.event.upper():
                        message += f"💥 *EXTREME VOL*\n"
                    elif 'FOMC' in event.event.upper():
                        message += f"💥 *FED DECISION*\n"
                    elif 'CPI' in event.event.upper():
                        message += f"📊 *INFLATION*\n"
                message += "\n"
        
        # Summary by currency - COMPACT
        message += "╼╼╼╼╼╼╼╼\n"
        message += "📊 *SUMMARY:*\n"
        currency_counts = {}
        for event in events:
            if event.currency not in currency_counts:
                currency_counts[event.currency] = {'total': 0, 'critical': 0}
            currency_counts[event.currency]['total'] += 1
            if any(k.lower() in event.event.lower() for k in ['NFP', 'FOMC', 'CPI', 'Interest Rate']):
                currency_counts[event.currency]['critical'] += 1
        sorted_currencies = sorted(currency_counts.items(), key=lambda x: x[1]['total'], reverse=True)
        for currency, counts in sorted_currencies:
            flag = flags.get(currency, '🏴')
            crit = f"⚠️{counts['critical']}" if counts['critical'] > 0 else ""
            message += f"{flag}{currency}:{counts['total']} {crit}\n"
        
        # Footer - COMPACT STAMP
        message += "╼╼╼╼╼╼╼╼\n"
        message += "🏛️ Matrix Hunting 24/7\n"
        message += "╼╼╼╼╼╼╼╼\n"
        message += "💡 Updates: 8am,2pm,8pm,2am EET\n"
        message += "─────────────────\n"
        message += "🔱 *AUTHORED BY ФорексГод* 🔱\n"
        message += "🏛️ *Глитч Ин Матрикс* 🏛️"
        
        return message
    
    def send_telegram_alert(self, message: str) -> bool:
        """Send alert to Telegram"""
        try:
            import requests
            url = f"{self.base_url}/sendMessage"
            data = {
                'chat_id': self.chat_id,
                'text': message,
                'parse_mode': 'Markdown'
            }
            response = requests.post(url, data=data, timeout=10)
            
            if response.status_code == 200:
                logger.info("✅ Telegram alert sent successfully")
                return True
            else:
                logger.error(f"❌ Telegram error: {response.text}")
                return False
                
        except Exception as e:
            logger.error(f"❌ Error sending Telegram: {e}")
            return False
    
    # ═══════════════════════════════════════════════════════════════════
    # 🏦 V11.0 MACRO WEEKLY TABLE
    # ═══════════════════════════════════════════════════════════════════

    def fetch_live_cb_rates(self) -> Dict[str, float]:
        """Delegate to macro_rates service (V38)."""
        from macro_rates import fetch_live_cb_rates
        return fetch_live_cb_rates()

    def _get_effective_rates(self):
        """Delegate to macro_rates service (V38)."""
        from macro_rates import get_effective_rates
        rates, source, _fetched_at, changes = get_effective_rates(force_refresh=True)
        self._live_rates = rates
        if changes:
            for ccy, old, new in changes:
                logger.warning(f"🚨 RATE CHANGE DETECTED: {ccy} {old}% → {new}%")
        return rates, changes

    def generate_weekly_macro_report(self) -> str:
        """V38 — weekly macro table via unified macro_rates service."""
        from macro_rates import format_weekly_macro_report
        return format_weekly_macro_report(local_tz=self.local_tz)

    def _load_macro_sent_date(self):
        """Load last sent date from disk (fail-safe: survives process restarts)."""
        try:
            if self._macro_sent_file.exists():
                stored = self._macro_sent_file.read_text().strip()
                self._macro_last_sent_date = stored if stored else None
                logger.debug(f"📂 Macro last sent: {stored}")
        except Exception:
            pass

    def _save_macro_sent_date(self, date_str: str):
        """Persist last sent date to disk so fail-safe works after restarts."""
        try:
            self._macro_sent_file.parent.mkdir(parents=True, exist_ok=True)
            self._macro_sent_file.write_text(date_str)
        except Exception as e:
            logger.warning(f"⚠️ Could not save macro sent date: {e}")

    def _should_send_macro_report(self) -> bool:
        """
        V11.8 STRICT SCHEDULER — Europe/Bucharest (EET/EEST)
        Sends EVERY Monday at 09:00 EET sharp.
        FAIL-SAFE: if missed 09:00 (restart/crash), sends immediately on next wake.
        """
        now = datetime.now(self.local_tz) if self.local_tz else datetime.now()
        is_monday = (now.weekday() == 0)          # 0 = Monday
        is_after_9am = (now.hour >= 9)            # EET — already local tz
        today_str = now.strftime("%Y-%m-%d")
        already_sent = (self._macro_last_sent_date == today_str)
        # Fail-safe: fire if Monday + ≥09:00 and NOT yet sent today
        return is_monday and is_after_9am and not already_sent

    # ═══════════════════════════════════════════════════════════════════
    # 📋 V12.2 WAR MAP — Sunday 23:00 EET Weekly High Impact Report
    # ═══════════════════════════════════════════════════════════════════

    def _load_sniper_alerted(self):
        """Load sent sniper alerts from disk — survives process restarts."""
        try:
            if self._sniper_alerted_file.exists():
                import json as _json
                with open(self._sniper_alerted_file, 'r') as f:
                    data = _json.load(f)
                # data = {"key": "YYYY-MM-DD"} — filter out entries older than today
                today = datetime.now().strftime('%Y-%m-%d')
                self._sniper_alerted = {
                    k for k, d in data.items() if d >= today
                }
                logger.debug(f"📂 Loaded {len(self._sniper_alerted)} sniper dedup keys from disk")
        except Exception as e:
            logger.warning(f"⚠️ Could not load sniper_alerted.json: {e}")
            self._sniper_alerted = set()

    def _save_sniper_alerted(self):
        """Save sent sniper alerts to disk."""
        try:
            self._sniper_alerted_file.parent.mkdir(parents=True, exist_ok=True)
            import json as _json
            today = datetime.now().strftime('%Y-%m-%d')
            # Store as dict key→date so we can expire old entries
            data = {k: today for k in self._sniper_alerted}
            with open(self._sniper_alerted_file, 'w') as f:
                _json.dump(data, f, indent=2)
        except Exception as e:
            logger.warning(f"⚠️ Could not save sniper_alerted.json: {e}")

    def _load_war_map_sent_week(self):
        """Restore last war-map ISO week string from disk (survives restarts)."""
        try:
            if self._war_map_sent_file.exists():
                stored = self._war_map_sent_file.read_text().strip()
                self._war_map_sent_week = stored if stored else None
                logger.debug(f"📂 War Map last sent week: {stored}")
        except Exception:
            pass

    def _save_war_map_sent_week(self, week_str: str):
        """Persist war-map week string to disk."""
        try:
            self._war_map_sent_file.parent.mkdir(parents=True, exist_ok=True)
            self._war_map_sent_file.write_text(week_str)
        except Exception as e:
            logger.warning(f"⚠️ Could not save war map sent week: {e}")

    def _war_map_week_key(self, now: datetime) -> str:
        if now.weekday() == 6:
            coming_monday = now + timedelta(days=1)
        else:
            coming_monday = now - timedelta(days=now.weekday())
        return coming_monday.strftime("%Y-W%W")

    def _load_pending_news_retry(self) -> Optional[dict]:
        try:
            if not self._pending_news_retry_file.exists():
                return None
            import json as _json
            with open(self._pending_news_retry_file, 'r', encoding='utf-8') as f:
                data = _json.load(f)
            return data if isinstance(data, dict) else None
        except Exception as e:
            logger.warning(f"⚠️ pending_news_retry load failed: {e}")
            return None

    def _save_pending_news_retry(self, data: Optional[dict]) -> None:
        try:
            self._pending_news_retry_file.parent.mkdir(parents=True, exist_ok=True)
            if not data:
                if self._pending_news_retry_file.exists():
                    self._pending_news_retry_file.unlink()
                return
            import json as _json
            with open(self._pending_news_retry_file, 'w', encoding='utf-8') as f:
                _json.dump(data, f, indent=2)
        except Exception as e:
            logger.warning(f"⚠️ pending_news_retry save failed: {e}")

    def _arm_war_map_news_retry(self, now: datetime, attempts: int = 0) -> None:
        week_key = self._war_map_week_key(now)
        next_retry = now + timedelta(minutes=self._war_map_retry_minutes)
        self._save_pending_news_retry({
            "week_key": week_key,
            "attempts": attempts,
            "next_retry_at": next_retry.isoformat(),
            "created_at": now.isoformat(),
        })
        logger.info(
            f"📋 WAR MAP deferred (news empty, mirror may lag) — "
            f"retry #{attempts + 1} at {next_retry.strftime('%Y-%m-%d %H:%M')} EET"
        )

    def _pending_war_map_retry_due(self, now: datetime, pending: dict) -> bool:
        raw = pending.get("next_retry_at")
        if not raw:
            return True
        try:
            due = datetime.fromisoformat(str(raw))
            if due.tzinfo is None and self.local_tz:
                due = self.local_tz.localize(due)
            elif due.tzinfo and self.local_tz:
                due = due.astimezone(self.local_tz)
            return now >= due
        except Exception:
            return True

    def _ensure_news_cache_fresh(
        self,
        reason: str,
        *,
        force: bool = False,
        max_age_hours: float = 6.0,
    ) -> dict:
        from news_calendar_utils import ensure_upcoming_news_fresh

        result = ensure_upcoming_news_fresh(
            days_ahead=14,
            horizon_days=7,
            max_age_hours=max_age_hours,
            force=force,
            reason=reason,
        )
        if result.get("skipped"):
            return result
        logger.info(
            f"📰 News auto-refresh ({reason}) trigger={result.get('trigger')} "
            f"events={result.get('event_count')} ok={result.get('ok')}"
        )
        return result

    def _scheduled_news_refresh_slot(self, now: datetime) -> Optional[str]:
        """Sunday 22:55 EET; Monday 01:00 & 07:00 EET (2-minute fire window)."""
        if now.minute >= 2:
            return None
        if now.weekday() == 6 and now.hour == 22:
            return f"sun_2255_{now.strftime('%Y-%m-%d')}"
        if now.weekday() == 0 and now.hour in (1, 7):
            return f"mon_{now.hour:02d}00_{now.strftime('%Y-%m-%d')}"
        return None

    def _run_scheduled_news_refresh(self, now: datetime) -> None:
        slot = self._scheduled_news_refresh_slot(now)
        if not slot or slot == self._last_news_scheduled_slot:
            return
        self._last_news_scheduled_slot = slot
        self._ensure_news_cache_fresh(f"schedule:{slot}", force=True)

    def _run_periodic_news_refresh(self, now: datetime) -> None:
        due = (
            self._last_periodic_news_refresh is None
            or (now - self._last_periodic_news_refresh).total_seconds() >= 6 * 3600
        )
        if not due:
            return
        self._ensure_news_cache_fresh("daemon_6h", max_age_hours=6.0)
        self._last_periodic_news_refresh = now

    def _filter_war_map_hi_events(self, events: List['NewsEvent']):
        """High-impact events in the next 7 days (same window as format_war_map)."""
        now = datetime.now(self.local_tz) if self.local_tz else datetime.now()
        cutoff_start = now
        cutoff_end = now + timedelta(days=7)
        hi_events = []
        for e in events:
            if e.impact not in ("High Impact Expected", "High"):
                continue
            et = e.time
            if et.tzinfo is None and self.local_tz:
                et = self.local_tz.localize(et)
            elif et.tzinfo and self.local_tz:
                et = et.astimezone(self.local_tz)
            if et < cutoff_start or et > cutoff_end:
                continue
            hi_events.append((et, e))
        hi_events.sort(key=lambda x: x[0])
        return hi_events

    def _send_war_map_telegram(self, war_msg: str, week_key: str) -> bool:
        if not self.alerts_enabled:
            logger.warning("📋 WAR MAP skipped — Telegram not configured")
            return False
        import requests as _req
        resp = _req.post(
            f"{self.base_url}/sendMessage",
            data={'chat_id': self.chat_id, 'text': war_msg, 'parse_mode': 'HTML'},
            timeout=15,
        )
        if resp.status_code == 200:
            self._war_map_sent_week = week_key
            self._save_war_map_sent_week(week_key)
            self._save_pending_news_retry(None)
            logger.success(f"✅ WAR MAP sent for week {week_key}")
            return True
        logger.error(f"❌ WAR MAP Telegram error: {resp.status_code} {resp.text[:80]}")
        return False

    def _war_map_tick(self, now: datetime) -> None:
        """
        Auto-refresh news before WAR MAP; defer when empty but sync OK (mirror lag).
        """
        from news_calendar_utils import news_sync_failed, read_upcoming_news_payload

        pending = self._load_pending_news_retry()
        is_retry = pending is not None
        if is_retry:
            if not self._pending_war_map_retry_due(now, pending):
                return
            if self._war_map_sent_week == pending.get("week_key"):
                self._save_pending_news_retry(None)
                return
            self._ensure_news_cache_fresh("war_map_retry", force=True)
        elif not self._should_send_war_map():
            return
        else:
            self._ensure_news_cache_fresh("pre_war_map")

        week_key = self._war_map_week_key(now)
        raw_wm = self._load_calendar_events(days_ahead=7)
        hi_pairs = self._filter_war_map_hi_events(raw_wm)
        payload = read_upcoming_news_payload()
        sync_fail = news_sync_failed(payload)

        if not hi_pairs and not sync_fail:
            attempts = int((pending or {}).get("attempts", 0))
            if attempts < self._war_map_max_retries:
                self._arm_war_map_news_retry(now, attempts=attempts + 1)
                return
            logger.info(
                f"📋 WAR MAP max retries ({self._war_map_max_retries}) — sending ALL CLEAR"
            )

        war_msg = self.format_war_map(raw_wm)
        logger.info("📋 Sending WAR MAP...")
        self._send_war_map_telegram(war_msg, week_key)

    def _should_send_war_map(self) -> bool:
        """
        V12.3 TRIGGER cu FAIL-SAFE — Sunday 23:00 EET SAU Monday oricând dacă
        săptămâna curentă nu a fost trimisă (laptop suspendat / restart ratat).
        Uses the ISO week number of the *current* Monday as dedup key.
        """
        if not self.local_tz:
            return False
        now = datetime.now(self.local_tz)
        is_sunday = (now.weekday() == 6)       # 6 = Sunday
        is_23h    = (now.hour == 23 and now.minute < 2)  # 23:00 – 23:01

        # Key = ISO week de luni (dacă e duminică, coming Monday = mâine;
        # dacă e luni, această săptămână = azi)
        if is_sunday:
            coming_monday = now + timedelta(days=1)
        else:
            # Calculează luni-ul curent (ziua 0 a săptămânii)
            days_since_monday = now.weekday()
            coming_monday = now - timedelta(days=days_since_monday)
        week_key = coming_monday.strftime("%Y-W%W")
        already_sent = (self._war_map_sent_week == week_key)

        # Trigger primar: Duminică 23:00 EET
        primary_trigger = is_sunday and is_23h and not already_sent

        # FAIL-SAFE: Luni dimineața (00:00–11:59) — dacă war map nu a fost trimis
        is_monday = (now.weekday() == 0)
        failsafe_trigger = is_monday and (now.hour < 12) and not already_sent

        return primary_trigger or failsafe_trigger

    def format_war_map(self, events: List['NewsEvent']) -> str:
        """
        📋 WAR MAP — High Impact events for the coming week, grouped by day.
        Only days with at least one High Impact event are shown.
        """
        SEP  = "────────────────"
        now  = datetime.now(self.local_tz) if self.local_tz else datetime.now()

        hi_events = self._filter_war_map_hi_events(events)

        # Group by day
        days: Dict[str, list] = {}
        day_labels: Dict[str, str] = {}
        for et, e in hi_events:
            dk = et.strftime("%Y-%m-%d")
            label = et.strftime("%A, %d %b").upper()   # e.g. MONDAY, 07 APR
            days.setdefault(dk, [])
            day_labels[dk] = label
            days[dk].append((et, e))

        coming_monday = (now + timedelta(days=1))
        week_str = f"W{coming_monday.strftime('%W')} • {coming_monday.strftime('%d %b')} – {(coming_monday + timedelta(days=4)).strftime('%d %b %Y')}"

        msg  = f"📋 <b>WAR MAP — {week_str}</b>\n"
        _hdr_time, _hdr_tz = self._format_ro_time(now)
        msg += f"🕐 <i>Emis Duminică {_hdr_time} {_hdr_tz}</i>\n"
        msg += SEP + "\n"

        if not days:
            try:
                from news_calendar_utils import news_sync_failed, read_upcoming_news_payload
                _payload = read_upcoming_news_payload()
                if news_sync_failed(_payload):
                    msg += (
                        "\n⚠️ <b>Eroare sincronizare calendar Forex Factory</b> "
                        "(nu s-au putut prelua știrile)\n"
                    )
                    _note = _payload.get("sync_note") or ""
                    if _note:
                        msg += f"<i>{_note}</i>\n"
                    msg += (
                        "<i>Rulează <code>scripts/run_news_fetcher.ps1</code> pe VPS.</i>\n"
                    )
                else:
                    msg += "\n✅ <b>ALL CLEAR</b> — Nicio știre High Impact săptămâna viitoare.\n"
                    msg += "🟢 Condiții optime de tranzacționare.\n"
            except Exception:
                msg += "\n✅ <b>ALL CLEAR</b> — Nicio știre High Impact săptămâna viitoare.\n"
                msg += "🟢 Condiții optime de tranzacționare.\n"
        else:
            for dk in sorted(days.keys()):
                label  = day_labels[dk]
                devts  = days[dk]
                msg   += f"\n📅 <b>{label}</b>\n"
                msg   += SEP + "\n"
                for et, e in devts:
                    flag = _FLAGS.get(e.currency, "🏴")
                    tstr, tz_label = self._format_ro_time(et)
                    # Critical badge
                    is_critical = any(
                        kw.lower() in e.event.lower()
                        for kw in ['NFP','Non-Farm','Payroll','FOMC','CPI','GDP',
                                   'Interest Rate','Bank Rate','Official Bank Rate']
                    )
                    badge = "🔥 " if is_critical else "⚠️ "
                    fc_str = f" · F:<code>{e.forecast}</code>" if e.forecast else ""
                    msg += f"{badge}{flag} <b>{e.currency}</b> — {e.event}\n"
                    msg += f"   🕐 <code>{tstr} {tz_label}</code>{fc_str}\n"
                msg += "\n"

        msg += SEP + "\n"
        msg += "⚡ <b>Matrix Hunting 24/7 — Știrile sunt combustibil.</b>\n"
        msg += SEP + "\n"
        msg += "─────────────────\n"
        msg += "🔱 <b>AUTHORED BY ФорексГод</b> 🔱\n"
        msg += "🏛️ <b>Глитч Ин Матрикс</b> 🏛️"
        return msg

    # ═══════════════════════════════════════════════════════════════════
    # ⚠️ V12.2 SNIPER ALERTS — 15-Min Blackout Trigger
    # ═══════════════════════════════════════════════════════════════════

    def _send_sniper_alerts(self, events: List['NewsEvent']):
        """
        V13.2 VOLATILITY RADAR — format minimalist ultra-compact.
        Fires a Telegram alert for every upcoming High Impact event that is
        exactly 15 minutes away (window: 14:00 – 15:59 minutes before start).
        Each (date, currency, event) fires only ONCE per session.
        Știrile = combustibil. Matrix execută 24/7, fără blocare.
        """
        if not self.alerts_enabled:
            return

        now = datetime.now(self.local_tz) if self.local_tz else datetime.now()

        for e in events:
            if e.impact not in ("High Impact Expected", "High"):
                continue

            et = e.time
            if et.tzinfo is None and self.local_tz:
                et = self.local_tz.localize(et)
            elif et.tzinfo and self.local_tz:
                et = et.astimezone(self.local_tz)

            delta_s = (et - now).total_seconds()
            # Window: 14 min 00 s  ≤  delta  <  15 min 00 s  (1 minut — o singură iterație)
            # V24.8 FIX DUPLICATE: fereastra era 14-16 min (2 iterații × 60s = 2 alerte identice)
            if not (840 <= delta_s < 900):
                continue

            dedup_key = (et.strftime("%Y-%m-%d %H:%M"), e.currency, e.event[:30])
            if dedup_key in self._sniper_alerted:
                logger.debug(f"⏭️ SNIPER DEDUP: {dedup_key} already sent — skip")
                continue

            # V24.8: Pre-mark ÎNAINTE de send — previne re-trimitere dacă loop-ul rulează rapid
            self._sniper_alerted.add(dedup_key)
            self._save_sniper_alerted()

            flag = _FLAGS.get(e.currency, "🏴")
            tstr = et.strftime("%H:%M")

            # ── V39.5 FORMAT — VOLATILITY RADAR + LIQUIDITY SNIPER ──────────
            msg  = "⚡ <b>VOLATILITY RADAR</b>\n"
            msg += "━━━━━━━━━━━━━━\n"
            msg += f"📅 <b>Event:</b> {e.event}\n"
            msg += f"🌍 <b>Impact:</b> {flag} {e.currency}\n"
            msg += "⏳ <b>Timer:</b> 15 Minutes\n"
            msg += f"🎯 <b>Mode:</b> Liquidity Sniper Active\n"
            msg += "   • Open ITM → BE+commission @ T-2min\n"
            msg += "   • New entries blocked (spread guard)\n"
            msg += "   • Scanner stays ON — Protect & Ride\n"
            msg += "━━━━━━━━━━━━━━\n"
            msg += "🔱 <b>AUTHORED BY ФорексГод</b> 🔱\n"
            msg += "🏛️ <b>Глитч Ин Матрикс</b> 🏛️"

            try:
                import requests as _req
                resp = _req.post(
                    f"{self.base_url}/sendMessage",
                    data={'chat_id': self.chat_id, 'text': msg, 'parse_mode': 'HTML'},
                    timeout=10,
                )
                if resp.status_code == 200:
                    logger.success(f"⚡ VOLATILITY RADAR sent: {e.currency} {e.event} @ {tstr} EET")
                    # dedup_key already added before send (V24.8 pre-mark)
                else:
                    logger.warning(f"⚠️ Sniper alert HTTP {resp.status_code}: {resp.text[:80]}")
                    # Remove from alerted if send failed — va retry la urmatoarea iteratie
                    self._sniper_alerted.discard(dedup_key)
                    self._save_sniper_alerted()
            except Exception as ex:
                logger.error(f"❌ Sniper alert failed: {ex}")

    def run_daily_check(self):
        """Main function to run daily news check"""

        logger.info("🚀 Starting Daily News Check...")
        logger.info(f"⏰ Current time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        
        # Try manual calendar first (most reliable - updated monthly)
        logger.info("📖 Loading manual economic calendar...")
        all_events = self._load_calendar_events(days_ahead=7)
        
        # NO ForexFactory fallback - it crashes Chrome and has Cloudflare protection
        # Manual calendar should be updated monthly using add_monthly_events.py
        
        if not all_events:
            logger.error("❌ No events found! Update economic_calendar.json or start cTrader Desktop")
            logger.error("💡 Run: python3 add_monthly_events.py")
            return
        
        # Filter high impact only
        high_impact = self.filter_high_impact_events(all_events)
        
        logger.info(f"📊 Total events: {len(all_events)}")
        logger.info(f"🚨 High impact: {len(high_impact)}")
        
        if not high_impact:
            logger.warning("⚠️ No high impact events in next 7 days — sending ALL CLEAR")
            message = self.format_telegram_message([])  # sends "ALL CLEAR" message
        else:
            message = self.format_telegram_message(high_impact)
        self.send_telegram_alert(message)
        
        logger.info("✅ Daily news check complete!")
    
    def run_daemon(self):
        """
        🔥 V12.2 INTELLIGENCE PREEMPTIV — Minute-by-Minute Daemon

        Scheduler (Europe/Bucharest):
          • Every minute      → ⚠️ 15-MIN SNIPER ALERT check (High Impact events)
          • Sunday 23:00 EET  → 📋 WAR MAP — weekly High Impact battle plan
          • Monday  09:00 EET → 🏦 MACRO WEEKLY TABLE — CB rates & carry

        The 6-hour periodic report has been REMOVED (redundant with targeted alerts).
        """
        logger.info("\n" + "="*60)
        logger.info("🗞️ NEWS CALENDAR MONITOR V13.2 — VOLATILITY RADAR")
        logger.info("⏱️  Minute-by-minute scheduler active | 24/7 NO BLOCK")
        logger.info(f"📊 Alerts enabled: {self.alerts_enabled}")
        logger.info("📋 Sunday  22:55 EET → news_fetcher pre-sync (before WAR MAP)")
        logger.info("📋 Sunday  23:00 EET → WAR MAP (weekly battle plan)")
        logger.info("📰 Monday  01:00 / 07:00 EET → news_fetcher safety sync")
        logger.info("📰 Every 6h          → news_fetcher periodic refresh")
        logger.info("⚡ Every minute     → VOLATILITY RADAR (15 min before High Impact)")
        logger.info("🏦 Monday  09:00 EET → MACRO WEEKLY TABLE")
        logger.info("🔥 Știrile = combustibil. Matrix Hunting 24/7.")
        logger.info("="*60 + "\n")

        # Pre-load event cache at startup and refresh every 4 hours (in-memory sniper list)
        cached_events: List['NewsEvent'] = []
        last_cache_refresh: Optional[datetime] = None
        CACHE_TTL_SECONDS = 4 * 3600  # 4 hours

        # Warm upcoming_news.json on startup if stale / failed
        try:
            self._ensure_news_cache_fresh("daemon_startup")
        except Exception as su:
            logger.warning(f"⚠️ Startup news refresh skipped: {su}")

        iteration = 0

        while True:
            iteration += 1
            now = datetime.now(self.local_tz) if self.local_tz else datetime.now()

            # ━━━ Refresh event cache every 4 hours ━━━
            needs_refresh = (
                last_cache_refresh is None
                or (now - last_cache_refresh).total_seconds() >= CACHE_TTL_SECONDS
            )
            if needs_refresh:
                logger.info(f"🔄 Refreshing event cache (iteration #{iteration})...")
                try:
                    raw = self._load_calendar_events(days_ahead=8)
                    if not raw:
                        raw = self.fetch_ctrader_calendar(days_ahead=8)
                    cached_events = self.filter_high_impact_events(raw)
                    last_cache_refresh = now
                    logger.success(f"✅ Cache refreshed: {len(cached_events)} High Impact events")
                except Exception as ce:
                    logger.error(f"❌ Cache refresh failed: {ce}")

            # ━━━ 📰 Scheduled + periodic news_fetcher sync ━━━
            try:
                self._run_scheduled_news_refresh(now)
                self._run_periodic_news_refresh(now)
            except Exception as ne:
                logger.warning(f"⚠️ Scheduled news refresh failed: {ne}")

            # ━━━ ⚠️ SNIPER ALERTS — 15-min blackout trigger ━━━
            try:
                self._send_sniper_alerts(cached_events)
            except Exception as se:
                logger.error(f"❌ Sniper alert check failed: {se}")

            # ━━━ 📋 WAR MAP — Sunday 23:00 EET (+ pending_news_retry) ━━━
            try:
                self._war_map_tick(now)
            except Exception as we:
                logger.error(f"❌ WAR MAP send failed: {we}")

            # ━━━ 🏦 MACRO WEEKLY TABLE — Monday 09:00 EET ━━━
            try:
                if self._should_send_macro_report():
                    logger.info("🏦 Monday 09:00+ detected — sending Macro Weekly Table...")
                    macro_msg = self.generate_weekly_macro_report()
                    import requests as _req
                    _req.post(
                        f"{self.base_url}/sendMessage",
                        data={'chat_id': self.chat_id, 'text': macro_msg, 'parse_mode': 'HTML'},
                        timeout=10,
                    )
                    date_str = now.strftime("%Y-%m-%d")
                    self._macro_last_sent_date = date_str
                    self._save_macro_sent_date(date_str)
                    logger.success("✅ Macro Weekly Table sent to Telegram!")
            except Exception as me:
                logger.error(f"❌ Macro report send failed: {me}")

            # ━━━ Heartbeat (every 60 iterations = ~1 hour) ━━━
            if iteration % 60 == 0:
                logger.info(
                    f"💓 HEARTBEAT | iter=#{iteration} "
                    f"| alerts={'ON' if self.alerts_enabled else 'OFF'} "
                    f"| cached_events={len(cached_events)} "
                    f"| ts={now.strftime('%Y-%m-%d %H:%M:%S')}"
                )

            # ━━━ Sleep 60 seconds (minute-by-minute granularity) ━━━
            try:
                time.sleep(60)
            except KeyboardInterrupt:
                logger.warning("\n⚠️ Daemon interrupted by user (Ctrl+C)")
                logger.info("🛑 Shutting down gracefully...")
                break
            except Exception as e:
                logger.error(f"❌ Sleep error: {e}")
                time.sleep(60)


def main():
    """Entry point for V12.2 Intelligence Preemptiv Daemon"""
    parser = argparse.ArgumentParser(
        description='News Calendar Monitor V12.2 — Intelligence Preemptiv'
    )
    # No --interval argument: V12.2 runs minute-by-minute with targeted schedulers
    parser.parse_args()

    # ✅ V10.9 SINGLE-INSTANCE LOCK: Prevent duplicate processes
    _lock_path = Path(__file__).parent / "process_news_calendar_monitor.lock"
    try:
        _lock_fd = open(_lock_path, 'w')
        if HAS_FCNTL:
            fcntl.flock(_lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        else:
            # Windows fallback: write PID to lock file (best-effort)
            _lock_fd.write(str(os.getpid()))
            _lock_fd.flush()
    except BlockingIOError:
        logger.error("🔒 Another news_calendar_monitor.py instance is already running. Exiting.")
        sys.exit(0)

    try:
        logger.info("🚀 Starting News Calendar Monitor V12.2 — Intelligence Preemptiv...")
        monitor = NewsCalendarMonitor()
        monitor.run_daemon()

    except KeyboardInterrupt:
        logger.warning("\n⚠️ Daemon stopped by user")
        sys.exit(0)

    except Exception as e:
        logger.error(f"❌ Fatal error: {e}")
        logger.debug("Stack trace:", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
