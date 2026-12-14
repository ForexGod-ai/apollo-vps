# Cauză — `upcoming_news.json` fără HIGH (Forex Factory) vs Telegram ALL CLEAR / WAR MAP

**Tip:** Inspecție strict read-only (fără modificări cod, fără `data/historical_cache/`)  
**Context:** Forex Factory D1 calendar cu multe evenimente roșii (Dec 13–19); Telegram `/news` — *All clear*, *fișier present dar fără HIGH în fereastră*; WAR MAP — *Nicio știre High Impact săptămâna viitoare* (14–18 Dec 2026).  
**Fișiere inspectate:** `scripts/run_news_fetcher.ps1`, `news_fetcher.py`, `ff_calendar_scraper.py`, `news_calendar_utils.py`, `telegram_command_center.py`, `news_calendar_monitor.py`  
**Snapshot local repo:** `data/upcoming_news.json` — `events: []`, `source_provider: "sync_failed"`, `sync_note: "auto-refresh: no High events"`.

---

## Rezumat executiv

| # | Concluzie |
|---|-----------|
| 1 | Flux: PS1 → `news_fetcher.py --days 14` → HTML FF (`cloudscraper` + BS4) → opțional mirror JSON faireconomy → `save_events` → consum `/news` + WAR MAP. |
| 2 | **Bug logic major:** dacă HTML returnează HTTP 200 dar **0 rânduri parseate** (`pages_ok > 0`), merge-ul **nu mai încearcă mirror-ul** (`news_fetcher.py` ~670–676). |
| 3 | La eșec, JSON este **suprascris gol** cu `allow_empty=True` (fetcher + auto-refresh `/news`). |
| 4 | `NEWS_STRICT_FF=1` + `source_provider: sync_failed` → `/news` **nu** folosește `economic_calendar.json` manual. |
| 5 | Telegram poate afișa *All clear* cu fișier proaspăt gol — nu distinge sync eșuat de lipsă reală de știri. |

---

## 1. Flux cap-coadă

### Lansare VPS

`scripts/run_news_fetcher.ps1` (linii 1–19):

- `Set-Location` la rădăcina repo
- rezolvă `py` / `python` / `python3`
- execută: `news_fetcher.py --days 14 --debug`

### `news_fetcher.py` — pipeline

| Pas | Funcție | Linii (aprox.) |
|-----|---------|----------------|
| Merge surse | `fetch_all_merged` | 652–702 |
| ① HTML ForexFactory | `fetch_forexfactory_high_impact` → `ff_calendar_scraper` | 639–649 |
| ② Mirror JSON | `fetch_forexfactory_mirror` (faireconomy.media) | 327–359, 680–690 |
| ③ Opțional | Trading Economics dacă `ALLOW_TE_NEWS_FALLBACK=1` | 692–698 |
| Salvare | `save_events` | 731–782 |
| Eșec | `allow_empty=True`, `sys.exit(1)` | 903–922 |

---

## 2. Cerere către `forexfactory.com`

### HTML (cale primară)

**Modul:** `ff_calendar_scraper.py`

| Element | Detaliu |
|---------|---------|
| URL bază | `https://www.forexfactory.com/calendar` |
| Parametru săptămână | `?week={slug}` — ex. `dec13.2026` (duminica care începe săptămâna afișată) |
| Construire URL-uri | `build_week_urls(now, days_ahead=14)` — 46–62 |
| HTTP client | `cloudscraper.create_scraper` + `GET` — 309–328 |
| Block detectat | `is_cloudflare_block` — „just a moment”, `challenge-platform`, etc. — 65–67 |
| Parser | `beautifulsoup4` — `parse_high_impact_rows` — 197–306 |
| Debug la 0 parse | scrie `debug_ff.html` (sau `FF_DEBUG_HTML`) — 360–362 |

### Mirror JSON (fallback în cod)

| URL | Rol |
|-----|-----|
| `https://nfs.faireconomy.media/ff_calendar_thisweek.json` | obligatoriu (`FF_MIRROR_URLS`) |
| `https://nfs.faireconomy.media/ff_calendar_nextweek.json` | opțional (404 frecvent) |

- `requests.get` + `_BROWSER_HEADERS` (`news_fetcher.py` 78–87, 224–236)
- Câmp impact: `impact` → `IMPACT_MAP_FF`; în merge final rămân doar `High` (681)
- Cache local: `data/ff_mirror_cache/thisweek.json` — max 48h + validare evenimente în fereastră (157–187)

### Detectare **High Impact** (HTML)

`ff_calendar_scraper.py` — `_element_impact_level` / `_row_has_high_impact` (126–160):

- clase CSS: `impact-icon--high`, `impact--high`, `ff-impact-red`, `icon--ff-impact-red`
- `title` / `aria-label`: „high impact expected”
- rânduri: `tr.calendar__row`, `data-event-id`, `calendar__row--event`
- Documentație header `news_fetcher.py`: `calendar__impact-icon--high` (linia 11)

### Dată, an 2026, fus orar

| Pas | Funcție | Note |
|-----|---------|------|
| An pagină | `parse_page_year` — primul `20\d{2}` în HTML | 70–74 |
| Zi | day-breaker / coloană dată — `Dec 14` + `year_guess` | 163–172, 223–237 |
| Oră | `_parse_event_time` — am/pm; `tentative` → 12:00 local | 99–117 |
| Timezone | regex „Calendar Time Zone:” → EET/EEST → `Europe/Bucharest` | 77–96 |
| Fereastră 14 zile | `event_in_horizon` / `horizon_end` | `news_fetcher.py` 103–112 |

Pentru **14 Dec 2026**, `build_week_urls` include `week=dec13.2026` (și săptămâna următoare) — aliniat cu FF „Dec 13 – Dec 19”.

### Format salvat `data/upcoming_news.json`

Structură (`save_events`, ~758–765):

```json
{
  "last_updated": "<ISO UTC>",
  "source_provider": "forexfactory_html | forexfactory_mirror | sync_failed",
  "event_count": <N>,
  "high_count": <N>,
  "medium_count": 0,
  "events": [ ... ],
  "sync_note": "<opțional>"
}
```

Per eveniment (HTML / mirror):

- `date`, `time`, `datetime_utc`, `currency`, `event`, `impact: "High"`, `forecast`, `previous`, `source`

`save_events` păstrează doar `impact == "High"` (742). Fără `allow_empty=True`, refuză scrierea listei goale (744–746).

---

## 3. Telegram `/news` — „fișier present dar fără HIGH în fereastră”

**Modul:** `telegram_command_center.py`

| Piesă | Linii | Rol |
|-------|-------|-----|
| `handle_news_command` | 1430–1561 | `/news` — 14 zile |
| `_refresh_upcoming_news_cache` | 1400–1428 | fetch + `save_events`; la eșec `allow_empty=True` + `sync_note` |
| Mesaj All clear | 1546–1547 | fișier există, cache ≤48h, zero evenimente în fereastră |
| Sufix utilizator | 1549–1550 | `(fișier present dar fără HIGH în fereastră)` |
| Strict FF | 1559–1560 | mesaj hardcodat pip/cloudscraper/PS1 |

**Refresh la comandă:** doar dacă `NEWS_REFRESH_ON_CMD=1` (default `0`) — 1469–1492.

---

## 4. `news_calendar_utils.py` — strict FF blochează manualul

```python
# upcoming_news_ff_sourced (157–160)
provider in ("forexfactory_html", "forexfactory_mirror", "sync_failed") → True

# load_high_impact_events (180–186)
NEWS_STRICT_FF=1 (default) + ff_sourced → returnează doar upcoming (poate fi [])
# FĂRĂ merge economic_calendar.json
```

`_normalize_event` (65–88): `impact` High + `currency` major + `datetime_utc` valid — schema aliniată cu fetcher-ul.

---

## 5. WAR MAP (`news_calendar_monitor.py`)

| Pas | Funcție | Linii |
|-----|---------|-------|
| Încărcare | `_load_calendar_events` | 233–242 |
| 1 | `fetch_upcoming_news_json` — dacă `events` gol, return `[]` | 244–310, 262–263 |
| 2 | `fetch_manual_calendar` | fallback |
| 3 | `fetch_ctrader_calendar` | fallback |

`format_war_map` (997–1064): doar High, fereastră **7 zile**, grupare pe zi; header `W50 • 14 Dec – 18 Dec 2026` (1034–1035).

**Nu** folosește `load_high_impact_events` / strict FF, dar dacă JSON FF e gol și manualul nu acoperă săptămâna → **ALL CLEAR** (ca în captură).

---

## 6. Probleme identificate în cod (cauze probabile)

### A) HTML 200 + parse 0 → mirror oprit

```670:676:news_fetcher.py
    if pages_ok > 0:
        LAST_SOURCE_PROVIDER = "forexfactory_html"
        ...
        return []
```

DOM FF schimbat / HTML parțial → 0 High parseat, **faireconomy nu mai e apelat** deși calendarul live are roșu.

**Verificare VPS:** `logs/news_fetcher.log`, `debug_ff.html`.

### B) Suprascriere goală explicită

- `news_fetcher.py` main: `allow_empty=True` la eșec (903–915)
- `telegram_command_center`: refresh `/news` la fel (1412–1417)
- Test: `test_save_events_allow_empty_clears_stale` — comportament intenționat curent

### C) `sync_failed` tratat ca sursă FF pentru strict mode

`/news` → All clear + „fișier present” în loc de eroare sync sau fallback manual.

### D) Selectori HTML vs producție FF

Fixture `tests/fixtures/ff_calendar_week_oct2026.html` parsează OK (`test_ff_calendar_scraper.py`). Producția 2026 poate diferi → 0 rânduri fără eșec HTTP.

### E) Parametri operaționali

- `NEWS_REFRESH_ON_CMD=0` — `/news` citește cache; ultimul fetch gol + timestamp recent → mesaj din screenshot

### F) Aliniere câmpuri

Consumatorii așteaptă `datetime_utc`, `impact: "High"`, `event`, `currency` — **OK** când fetcher populează; problema e lista goală, nu schema.

---

## 7. Propunere completă (raport only — pentru promptul de fix)

### Ordine surse recomandată

1. **Primary:** `ff_calendar_thisweek.json` (+ next week când există) — structură stabilă, câmp `impact: "High"`.
2. **Secondary:** HTML `forexfactory.com` + regulă: `pages_ok > 0` și `len(events)==0` ⇒ **parse failure** → continuă mirror, nu return gol.
3. **Opțional:** `ALLOW_TE_NEWS_FALLBACK=1` + API key.

FF nu are în repo un feed JSON „oficial” documentat; **faireconomy** e mirror-ul folosit.

### Anti-suprascriere goală

- `save_events`: refuză `[]` dacă fișierul existent are `high_count > 0` și nu există flag explicit de confirmare.
- Extinde JSON: `sync_status`, `sync_note`, `last_successful_high_count`.
- Telegram: **⚠️ Sync eșuat** vs **✅ All clear** (nu același text).

### `fetch_all_merged`

- Elimină sau condiționează blocul 670–676.
- Alertă dacă mirror live are rânduri `High` în fereastră dar output final gol.

### `news_calendar_utils`

- `sync_failed` sau `high_count == 0` → **nu** bloca manualul la `/news`, sau forțează mesaj de eroare (nu All clear).

### Verificare VPS (read-only)

```powershell
.\scripts\run_news_fetcher.ps1
type logs\news_fetcher.log
type data\upcoming_news.json
REM primele KB din debug_ff.html — Cloudflare vs calendar real
```

Compară `debug_ff.html` cu `tests/fixtures/ff_calendar_week_oct2026.html` (clase `calendar__row`, impact roșu).

### Contract format (păstrat)

Schema actuală din `save_events` — aliniată cu WAR MAP, `news_reminder_engine`, executor. Mirror deja mapează în `parse_ff_mirror_items` (313–323).

---

## 8. Mapare simptome capturi → cod

| Ce vezi (Telegram / FF) | Explicație în repo |
|-------------------------|-------------------|
| All clear 14 zile + „fișier present dar fără HIGH” | JSON recent, `events: []`, branch `handle_news_command` 1546–1550 |
| WAR MAP ALL CLEAR 14–18 Dec | `_load_calendar_events` fără HIGH (JSON + manual/cTrader goale) |
| FF web plin de roșu | Date la sursă; lanț fetch/parse/merge nu le scrie în JSON |
| `sync_failed` în JSON | `fetch_all_merged` fără evenimente; `LAST_SOURCE_PROVIDER` 700–701 |

**Ipoteză ordonată pentru fix:**

1. Parse HTML 0 + **mirror sărit** (`pages_ok > 0`).
2. **Scriere goală permisă** + timestamp proaspăt.
3. **Strict FF + `sync_failed`** maschează lipsa ca All clear.

---

## 9. Fișiere cheie pentru mega-prompt

| Fișier | Rol la fix |
|--------|------------|
| `news_fetcher.py` | `fetch_all_merged`, `save_events`, `main` |
| `ff_calendar_scraper.py` | selectori High, URL săptămână, timezone |
| `news_calendar_utils.py` | `upcoming_news_ff_sourced`, `load_high_impact_events` |
| `telegram_command_center.py` | `/news`, `_refresh_upcoming_news_cache`, mesaje |
| `news_calendar_monitor.py` | WAR MAP (fallback manual deja existent) |
| `tests/test_news_fetcher_merge.py` | test mirror fallback doar când `pages_ok==0` — va trebui test nou pentru HTML gol + mirror |
| `tests/test_ff_calendar_scraper.py` | regression parse HTML |

---

*Generat: audit read-only. Următorul pas: prompt implementare pe baza secțiunii 7.*