# V38 — Live Central Bank Rates: Changelog complet

**Proiect:** Glitch in Matrix / Apollo  
**Commit:** `82627e8`  
**Branch:** `cursor/v36-3-radar-live-sync`  
**Data:** 18 iunie 2026  
**Autor:** ФорексГод × Cursor  

---

## 1. Problema rezolvată

Comanda Telegram `/rates` afișa dobânzi centrale **hardcodate** din 2023–2024 (ex. NZD 5.25%, USD 4.75%, GBP 5.00%). Valorile **nu se actualizau niciodată**, deși exista cod de scraping parțial în `news_calendar_monitor.py` folosit doar luni la raportul săptămânal.

**Impact:** carry pairs greșite (ex. NZD/JPY +5.00% afișat vs ~+1.25% real în iunie 2026), decizii macro eronate.

**Ce NU era problema:** conexiunea cTrader/IC Markets pe VPS — ea furnizează **swap overnight** (pips/zi), nu rate oficiale Fed/ECB/RBNZ. V38 le combină pe ambele în același card.

---

## 2. Rezumat modificări

| Fișier | Tip | Ce s-a schimbat |
|--------|-----|-----------------|
| `macro_rates.py` | **NOU** | Serviciu central: fetch, cache, fallback, formatare Telegram, swap cTrader |
| `scripts/refresh_cb_rates.py` | **NOU** | Script cron pentru refresh zilnic pe VPS |
| `telegram_command_center.py` | Modificat | `/rates` → live via `macro_rates` (eliminat dict static) |
| `news_calendar_monitor.py` | Modificat | Weekly macro delegat la `macro_rates` (~230 linii duplicate eliminate) |
| `auto_scanner_daemon.py` | Modificat | Refresh automat zilnic 08:00 EET |
| `APOLLO_V37_RATES_BTCUSD_AUDIT.md` | **NOU** | Audit static Anomalia 1 (rates) + Anomalia 2 (BTCUSD bias — open) |

**Statistici commit:** +1052 / −260 linii, 6 fișiere.

---

## 3. Fișier nou: `macro_rates.py`

Modul central pentru toate ratele macro. Înlocuiește logica duplicată din `telegram_command_center.py` și `news_calendar_monitor.py`.

### Funcții publice

| Funcție | Rol |
|---------|-----|
| `fetch_live_cb_rates()` | Scrape investing.com/central-banks/ (8 monede G8) |
| `get_effective_rates(force_refresh, ttl_hours=6)` | Live → cache → fallback |
| `load_cache()` / `save_cache()` | Persistență `data/cb_rates_cache.json` |
| `detect_rate_changes()` | Delta ≥ 0.25% vs cache anterior |
| `get_top_carry_pairs()` | Top carry din spread oficial CB |
| `fetch_ic_markets_swaps()` | Swap live cTrader `localhost:8767/swap_info` |
| `format_rates_telegram_message()` | Card HTML pentru `/rates` |
| `format_weekly_macro_report()` | Raport săptămânal luni 09:00 |
| `refresh_rates_daily()` | Refresh forțat + alertă Telegram la schimbări |
| `is_cache_stale()` | Flag cache > 7 zile |

### Constante

| Constantă | Valoare | Descriere |
|-----------|---------|-----------|
| `FALLBACK_RATES` | iun 2026 baseline | Ultim resort când live + cache lipsesc |
| `DEFAULT_TTL_HOURS` | 6 | Re-fetch la `/rates` dacă cache mai vechi |
| `MIN_LIVE_CURRENCIES` | 6 | Minim monede parsate ca să accepte scrape |
| `SIGNIFICANT_CHANGE_PCT` | 0.25% | Prag alertă Telegram |
| `SWAP_CARRY_SYMBOLS` | GBPJPY, NZDJPY, etc. | Perechi pentru secțiune swap IC Markets |

### Parser investing.com (fix V38)

Parserul vechi citea coloana greșită (country name în col 0 — goală în layout 2026).  
Parser nou: mapare după **nume bancă centrală** în textul rândului (Federal Reserve → USD, etc.).

### Rate live verificate (18 iun 2026)

```
USD 3.75% | EUR 2.40% | GBP 3.75% | AUD 4.35% | NZD 2.25% | CAD 2.25% | JPY 1.00% | CHF 0.00%
```

### Rate vechi vs noi

| Moneda | V11.5 hardcodat | V38 live | Delta |
|--------|-----------------|----------|-------|
| NZD | 5.25% | 2.25% | −3.00% |
| GBP | 5.00% | 3.75% | −1.25% |
| USD | 4.75% | 3.75% | −1.00% |
| EUR | 3.50% | 2.40% | −1.10% |
| AUD | 4.35% | 4.35% | 0.00% |
| CAD | 3.75% | 2.25% | −1.50% |
| CHF | 1.50% | 0.00% | −1.50% |
| JPY | 0.25% | 1.00% | +0.75% |

---

## 4. `telegram_command_center.py`

### Înainte (V11.5)

```python
# Dict static RATES = {'NZD': 5.25, 'GBP': 5.00, ...}
# ~55 linii hardcodate în handle_rates_command()
```

### După (V38)

```python
def handle_rates_command(self) -> str:
    from macro_rates import format_rates_telegram_message
    return format_rates_telegram_message(
        separator=UNIVERSAL_SEPARATOR,
        include_swaps=True,
        force_refresh=False,
    )
```

### Card Telegram nou — structură

1. **Header:** `CENTRAL BANK RATES — {an}` + timestamp + sursă (`live` / `cache` / `fallback`)
2. **Tabel rate:** 8 monede, bare vizuale, Strong/Weak, marker `*` dacă diferă de fallback
3. **TOP 3 CARRY PAIRS:** calculate din rate oficiale live
4. **IC MARKETS CARRY:** swap Long/Short în pips/zi de la cTrader (dacă online)
5. **Footer:** branding existent via `send_message()`

---

## 5. `news_calendar_monitor.py`

### Eliminat

- Dict static `CENTRAL_BANK_RATES` local (5.25, 5.00, etc.)
- `_CARRY_PAIRS`, `_FLAGS` duplicate
- ~180 linii `fetch_live_cb_rates()` + `_get_effective_rates()` + `generate_weekly_macro_report()` inline

### Adăugat

- Import din `macro_rates`: `CENTRAL_BANK_RATES`, `FALLBACK_RATES`, `FLAGS`, `CARRY_PAIRS`
- Metode delegate:
  - `fetch_live_cb_rates()` → `macro_rates.fetch_live_cb_rates()`
  - `_get_effective_rates()` → `macro_rates.get_effective_rates(force_refresh=True)`
  - `generate_weekly_macro_report()` → `macro_rates.format_weekly_macro_report()`

Raportul săptămânal (luni 09:00 EET) folosește **aceeași sursă** ca `/rates`.

---

## 6. `auto_scanner_daemon.py`

### Adăugat

| Element | Detaliu |
|---------|---------|
| `CB_RATES_REFRESH_HOUR` | 8 (08:00 București) |
| `CB_RATES_REFRESH_MINUTE` | 0 |
| `LAST_CB_RATES_REFRESH_FILE` | `data/last_cb_rates_refresh.json` |
| `run_daily_cb_rates_refresh()` | Apelează `macro_rates.refresh_rates_daily()` |
| Main loop | Trigger zilnic 08:00–08:04 EET, anti double-trigger per zi |

---

## 7. `scripts/refresh_cb_rates.py`

Script standalone pentru cron VPS.

```bash
# Refresh + alertă Telegram la schimbări
python3 scripts/refresh_cb_rates.py

# Fără notificări
python3 scripts/refresh_cb_rates.py --no-notify

# Output JSON
python3 scripts/refresh_cb_rates.py --print
```

**Cron recomandat:**

```cron
0 8 * * * cd /path/to/apollo && python3 scripts/refresh_cb_rates.py >> logs/cb_rates_refresh.log 2>&1
```

---

## 8. Fișiere generate la runtime (NU în git)

| Fișier | Conținut |
|--------|----------|
| `data/cb_rates_cache.json` | Rate + `fetched_at` + `source` |
| `data/last_cb_rates_refresh.json` | Ultimul refresh cron + changes |

---

## 9. Arhitectură flux date

```
Utilizator /rates          Cron 08:00 EET           Luni 09:00 macro report
       │                          │                           │
       └──────────────────────────┼───────────────────────────┘
                                  ▼
                          macro_rates.py
                                  │
              ┌───────────────────┼───────────────────┐
              ▼                   ▼                   ▼
     fetch_live_cb_rates    cb_rates_cache.json   fetch_ic_markets_swaps
     (investing.com)         (TTL 6h)              (cTrader :8767)
              │                   │                   │
              └───────────────────┴───────────────────┘
                                  ▼
                    Telegram card unificat
                    • Dobânzi centrale oficiale
                    • Top carry macro
                    • Swap IC Markets live
```

---

## 10. Deploy pe VPS

1. **Pull branch:**
   ```bash
   git pull origin cursor/v36-3-radar-live-sync
   ```

2. **Dependențe** (deja instalate în Apollo):
   - `requests`
   - `beautifulsoup4`
   - `loguru`
   - `pytz`

3. **Repornește servicii:**
   - `telegram_command_center.py` (sau watchdog)
   - `auto_scanner_daemon.py`
   - `news_calendar_monitor.py`

4. **Test manual:**
   ```bash
   python3 scripts/refresh_cb_rates.py --print
   python3 -c "from macro_rates import format_rates_telegram_message; print(format_rates_telegram_message(include_swaps=True)[:500])"
   ```

5. **Test Telegram:** trimite `/rates` în grup

6. **Verifică cTrader:** MarketDataProvider pe `:8767` trebuie online pentru secțiunea swap IC Markets

---

## 11. Comportament fallback

| Situație | Comportament |
|----------|--------------|
| Live OK | Cache actualizat, sursă `live (investing.com)` |
| Live fail, cache < 24h | Folosește cache, sursă `cache` |
| Live fail, cache lipsă/stale | `FALLBACK_RATES` iun 2026 + warning în card |
| Cache > 7 zile | Alertă Telegram stale (la refresh cron) |
| Schimbare ≥ 0.25% | Alertă Telegram `MACRO RATE CHANGE` |
| cTrader offline | Secțiunea swap IC Markets omisă; restul cardului funcționează |

---

## 12. Ce NU este inclus în V38

| Task | Status |
|------|--------|
| BTCUSD bias / Macro Anchor (Anomalia 2) | **OPEN** — vezi `APOLLO_V37_RATES_BTCUSD_AUDIT.md` |
| API key platit (Finnhub, Trading Economics) | Neimplementat — fallback scraping |
| Modificări SMC / `smc_detector.py` | Neatins |

---

## 13. Fișiere necomise (în afara commit-ului)

Aceste fișiere există local dar **nu** sunt în commit `82627e8`:

- `STATE_OF_THE_MATRIX_V37.md`
- `XAUUSD_DAILY_BIAS_AUDIT.md`
- `scripts/verify_btcusd_glitch_setup.py`
- `data/cb_rates_cache.json` (runtime)
- `data/last_cb_rates_refresh.json` (runtime)

---

## 14. Criterii de succes — verificare

- [x] `/rates` afișează valori aliniate cu piața (NZD ~2.25%, USD ~3.75%)
- [x] Card are timestamp + sursă
- [x] Secțiune swap IC Markets când cTrader online
- [x] Cache recent folosit când fetch eșuează (nu dict 2024)
- [x] Zero duplicare între `/rates` și raport săptămânal
- [x] Refresh zilnic 08:00 EET în `auto_scanner_daemon`
- [x] Script cron dedicat `scripts/refresh_cb_rates.py`

---

🔱 **AUTHORED BY ФорексГод** 🔱  
🏛 **GLITCH IN MATRIX — V38 MACRO RATES** 🏛
