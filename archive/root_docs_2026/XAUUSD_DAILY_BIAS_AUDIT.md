# Audit de urgență: XAUUSD — Daily BIAS & Setup-uri

**Proiect:** Glitch in Matrix / Apollo V37  
**Data auditului:** 11 iunie 2026  
**Scope:** Audit static — `daily_scanner.py`, `smc_detector.py`  
**Simbol:** XAUUSD (Gold / IC Markets)  
**Status cod:** Fără modificări — doar diagnostic  

---

## 1. Context și simptom

De la lansarea versiunilor stabile V37, algoritmul **nu a generat niciun setup Daily, nici Daily BIAS vizibil pentru Aur (XAUUSD)**, deși perechile Forex au activitate normală în scanarea de dimineață.

**Simptom raportat:** unghi mort în faza de scanare macro pentru XAUUSD.

**Obiectiv audit:** testarea a 4 ipoteze de blocaj + identificarea liniei exacte de reject.

---

## 2. Metodologie

| Pas | Acțiune |
|-----|---------|
| 1 | Citire statică `daily_scanner.py` — flux date, alias simbol, error handling, bias fallback |
| 2 | Citire statică `smc_detector.py` — CHoCH/BOS, pip_size, FVG, P/D zone, reject paths |
| 3 | Verificare `pairs_config.json`, `pip_utils.py`, `MarketDataProvider.cs` |
| 4 | Reproducere locală pe cache D1/H4: `data/historical_cache/XAUUSD_D1_20250206_20260201.csv` (365 bare) |

---

## 3. Verdict executiv

| Ipoteză | Status | Impact real |
|---------|--------|-------------|
| **1 — Alias / date D1** | Parțial | Poate bloca tot scanul (inclusiv fallback), dar improbabil dacă Forex merge pe același cBot |
| **2 — pip_size** | **Respins** | `0.10` corect în calcule SL/TP; bug doar în log-uri debug |
| **3 — Body Close Only** | Secundar | Poate lipsi CHoCH în faze de sweep; pe date reale: 14 CHoCH + 15 BOS detectate |
| **4 — validate_fvg_in_pd_zone** | **Respins** | Funcția e `validate_fvg_zone()` — V10.8 nu mai respinge (bypass informativ) |

### Cauza dominantă (în afara celor 4 ipoteze)

**Crash `AttributeError` la linia 4251 din `smc_detector.py`:**

Metoda `calculate_premium_discount()` **nu există** (a rămas doar `calculate_premium_discount_zones()`). Se apelează pe setup-uri **CONTINUATION** — profilul tipic al Aurului într-un trend bullish (ultimul semnal = BOS, nu CHoCH).

`daily_scanner.py` prinde excepția → `setup = None` → raportul Telegram de dimineață **nu listează XAUUSD**.

---

## 4. Analiza celor 4 ipoteze

### 4.1 IPOTEZA 1 — Structura datelor și numele simbolului (alias error)

**Fișiere:** `daily_scanner.py`, `ctrader_cbot_client.py`, `MarketDataProvider.cs`, `pairs_config.json`

**Constatări:**

- Simbol folosit: **`XAUUSD`** din `pairs_config.json` → câmp `mt5_symbol` (nu `GOLD`).
- Nu există mapare alias XAU în `daily_scanner.py` (spre deosebire de BTC/XTI în radar).
- Timeframe `"D1"` e mapat corect la `TimeFrame.Daily` în cBot (`MarketDataProvider.cs:343`).
- **Nu există `except: pass` silențios.** Erorile sunt logate via loguru / `scanner_errors.log`.

**Pericol real — skip total al perechii:**

```python
# daily_scanner.py ~302
if df_daily is None or df_daily.empty:
    print(f"⚠️  Skipping {symbol} - no Daily data")
    continue   # ← iesire TOTALĂ: fără scan, fără bias fallback V31.0
```

Dacă cBot returnează `{"error":"Symbol not found: XAUUSD"}` → perechea e sărită complet.

**Verdict:** Posibil dar **secundar** — doar dacă datele D1 lipsesc pe VPS. Dacă Forex funcționează pe același port 8010, alias-ul XAUUSD pe IC Markets e standard.

---

### 4.2 IPOTEZA 2 — Regula pip_size în calcule macro

**Fișiere:** `smc_detector.py`, `pip_utils.py`

**Unde e corect (XAU = 0.10):**

```python
# smc_detector.py ~2577-2578, ~2710-2711
elif any(x in symbol.upper() for x in ['XAU', 'XAG', 'GOLD']):
    pip_size = 0.10    # XAUUSD IC Markets: 1 pip = $0.10

# Cap SL XAU: 1000 pips = $100 @ $0.10/pip (~2612-2613)
_max_sl_pips = 1000
```

`pip_utils.get_pip_size('XAUUSD')` → `0.10` — delegat corect prin `_get_pip_size()`.

**Unde e greșit (doar afișare, NU logică de reject):**

```python
# smc_detector.py ~2842-2843
pip_size_final = 0.01 if 'JPY' in symbol else 0.0001
print(f"   📐 SL dist={abs(entry-stop_loss)/pip_size_final:.1f} pips | ...")
```

Pe test local: SL real ~59.1$ apare ca **`591100.0 pips`** — artefact de log.

Similar la ~2650 (mesaj ATR fallback TP): `min_tp_distance / 0.0001` → valori absurde în log; filtrul TP folosește **dolari**, nu pips convertiți greșit.

**Verdict:** **Respins ca blocker.** Nu există path unde `MAX_SL_PIPS` respinge XAU din cauza hardcodării 0.0001 în calculele structurale (V34 acceptă SL larg).

---

### 4.3 IPOTEZA 3 — Regula strictă „Body Close Only” pe Daily

**Fișier:** `smc_detector.py` — `detect_choch_and_bos()` (~1596-1813)

**Mecanism (V36.0 FIX B1):**

- Pivotii swing = wick absolut (`high` / `low`).
- Confirmarea break = **close dincolo de body-ul pivotului anterior** (`max(open,close)` / `min(open,close)`).
- Wick-only sweep fără close confirmat → `pass` la ~1686-1688 — **break ignorat**.

**Poarta principală când nu există niciun break confirmat:**

```python
# smc_detector.py ~3136-3139
else:
    if debug:
        print(f"❌ REJECTED: No Daily CHoCH or BOS found")
    return None
```

**Test pe cache local (365 bare D1, close ~4885):**

| Metrică | Valoare |
|---------|---------|
| CHoCH detectate | 14 |
| BOS detectate | 15 |
| `determine_daily_trend()` | `bullish` |
| Ultimul semnal | BOS bullish @ bar 340 |

**Verdict:** Validă mecanic în perioade de range + sweep-uri (close în interior). **Nu explică blackout total** cât timp Aur e în trend clar cu BOS-uri confirmate. Factor **secundar**.

---

### 4.4 IPOTEZA 4 — Scutul `validate_fvg_in_pd_zone`

**Notă:** în cod funcția se numește **`validate_fvg_zone()`** (`smc_detector.py` ~392-546). Referința `validate_fvg_in_pd_zone` apare doar în documentație.

**Toleranța 20% față de Equilibrium:**

```python
# BULLISH — smc_detector.py ~506-507
eq_threshold_bullish = equilibrium * 1.20
is_valid = fvg_bottom <= eq_threshold_bullish

# BEARISH — ~461-462
eq_threshold_bearish = equilibrium * 0.80
is_valid = fvg_top >= eq_threshold_bearish
```

**Dar din V10.8, respingerea e dezactivată:**

```python
# smc_detector.py ~3359-3362
if not is_valid_zone:
    print(f"[V10.8 INFO: FVG în afara zonă ... — continuăm oricum]")
    # ✅ V10.8: NICIUN return None
```

**Verdict:** **Eliminat** — nu respinge XAUUSD.

---

## 5. Cauze reale identificate (prioritate)

### P0 — Crash `AttributeError` (linia 4251)

```python
# smc_detector.py ~4250-4255
if not skip_fvg_quality and not _is_momentum and not _is_reversal:
    premium_discount = self.calculate_premium_discount(  # ← METODĂ INEXISTENTĂ
        df_daily=df_daily,
        current_price=current_price,
        debug=debug
    )
```

| Detaliu | Valoare |
|---------|---------|
| Metodă existentă | `calculate_premium_discount_zones()` (~2050) |
| Condiție declanșare | `strategy_type == 'continuation'` (BOS dominant pe XAU bullish) |
| Efect | `daily_scanner.py:357-365` → `setup = None` |
| Reproducere locală | Scan merge până la P/D filter → **`AttributeError`** |

---

### P1 — Filtru FVG dedicat XAU (reject dur, ~3476-3499)

```python
elif is_gold:
    if gap_pct < 0.10:
        return None   # ~3488
    if body_ratio < 0.25:
        return None   # ~3499
```

| Condiție | Prag | Efect @ ~3200$ |
|----------|------|----------------|
| Gap minim | 0.10% | ~3.2$ |
| Body ratio | 25% | respinge doji Daily frecvente pe Aur |

**Problema structurală:** dacă `detect_fvg()` găsește un FVG organic invalid, **nu se activează** fallback-ul V24.6 sintetic (~3255 — doar când `fvg is None`). Rezultat: `return None` **înainte** de status `WAITING_D1_PULLBACK`.

---

### P2 — Raport Telegram ignoră bias fallback

```python
# daily_scanner.py ~771-780
for s in setups_found:   # ← doar TradeSetup reușite
    setup_symbols.append({...})
```

V31.0 salvează XAU în `monitoring_setups.json` cu `bias_fallback: true`, dar **`send_scan_report()` nu include aceste intrări** → impresia „zero BIAS” în raportul de dimineață.

---

### P3 — Bias fallback (ultima plasă de siguranță)

```python
# daily_scanner.py ~607-631
_bias_dir = self.smc_detector.determine_daily_trend(df_daily)
if _bias_dir in ('bullish', 'bearish'):
    bias_fallback_entries.append({..., 'status': 'WAITING_D1_PULLBACK'})
else:
    print(f"⛔ {symbol} — NO SETUP + BIAS NEUTRAL")
```

Pe cache local: fallback ar produce **`bullish → WAITING_D1_PULLBACK`**.

**Nu rulează dacă:**

- lipsește D1 (Ip.1 — `continue` la ~302);
- `determine_daily_trend()` = `neutral` (Ip.3).

---

## 6. Flux reject XAUUSD (scan dimineață)

```
get_historical_data(XAUUSD, D1)
    │
    ├─ None/empty ──► continue (ZERO procesare, fără fallback)
    │
    └─ OK ──► scan_for_setup()
                │
                ├─ Fără CHoCH/BOS ──► return None (L3139)
                │       └─► bias fallback → neutral sau bullish/bearish
                │
                ├─ FVG organic invalid (gap/body) ──► return None (L3488/3499)
                │
                ├─ CONTINUATION + P/D filter ──► AttributeError (L4251) ──► setup=None
                │
                └─ REVERSAL ──► continuă fără crash P/D ──► TradeSetup posibil
```

---

## 7. Rezultate test local (cache D1/H4)

**Sursă:** `data/historical_cache/XAUUSD_D1_20250206_20260201.csv`

| Pas scan | Rezultat |
|----------|----------|
| D1 bars | 365, last close ~4885 |
| CHoCH / BOS | 14 / 15 |
| Ultimul semnal | BOS bullish @ bar 340 |
| FVG | Sintetic V24.6 (organic absent/mituit) |
| 4H CHoCH aliniat | Da — bullish @ 4690.83 |
| Status pre-crash | MONITORING (preț departe de POI Daily) |
| Final | **Crash L4251** — `calculate_premium_discount` inexistent |

---

## 8. Tabel sinteză — linii de reject

| Prioritate | Fișier | Linie | Motiv |
|------------|--------|-------|-------|
| **P0** | `smc_detector.py` | **4251** | `AttributeError` — `calculate_premium_discount()` inexistent pe CONTINUATION |
| P1 | `smc_detector.py` | 3488 | XAU FVG gap < 0.10% |
| P1 | `smc_detector.py` | 3499 | XAU FVG body ratio < 25% |
| P1 | `smc_detector.py` | 3139 | Fără CHoCH/BOS confirmat (Body Close) |
| P2 | `daily_scanner.py` | 302 | Skip total — fără date D1 |
| P2 | `daily_scanner.py` | 771 | Telegram exclude `bias_fallback_entries` |
| — | `smc_detector.py` | 3359 | P/D zone — **NU respinge** (V10.8 bypass) |
| — | `smc_detector.py` | 2842 | pip debug greșit — **NU respinge** |

---

## 9. Comenzi verificare VPS (fără modificări cod)

```powershell
git pull

findstr /i "XAUUSD AttributeError calculate_premium_discount REJECTED Skipping" logs\auto_scanner_daemon_stdout.log
findstr /i "XAUUSD" scanner_errors.log
findstr /i "XAUUSD WAITING" monitoring_setups.json

python daily_scanner.py --live 2>&1 | findstr /i "XAUUSD"
```

**Output așteptat dacă diagnosticul P0 e corect:**

```
Error scanning XAUUSD: 'SMCDetector' object has no attribute 'calculate_premium_discount'
```

sau:

```
❌ REJECTED XAUUSD FVG: Gap ... < 0.10%
❌ REJECTED XAUUSD FVG: Body ... < 25%
```

JSON poate conține XAU cu `"bias_fallback": true` chiar dacă Telegram arată 0 setup-uri.

---

## 10. Remedieri recomandate (neimplementate)

| Prioritate | Acțiune | Fișier(e) |
|------------|---------|-----------|
| **P0** | Restabilește `calculate_premium_discount()` sau elimină apelul / skip P/D pentru CONTINUATION | `smc_detector.py` ~4250 |
| P1 | Filtru FVG gold: degradare la `WAITING_D1_PULLBACK` în loc de `return None` când D1 break e valid (aliniat V29.0/V24.6) | `smc_detector.py` ~3476-3499 |
| P1 | Dacă FVG organic e invalid → forțează fallback V24.6 sintetic | `smc_detector.py` ~3152-3305 |
| P2 | Include `bias_fallback_entries` în `send_scan_report()` | `daily_scanner.py` ~771 |
| P3 | Fix pip debug: folosește `_get_pip_size(symbol)` la L2842, L2650, L4316 | `smc_detector.py` |
| P3 | Bias fallback chiar când D1 fetch eșuează parțial (dacă H4 există) | `daily_scanner.py` ~302 |

### Reguli SMC de protejat la fix

- Body-close CHoCH/BOS (nu reveni la wick-only)
- P/D guard la READY, nu la WAITING
- CHoCH ≤3 bars + in FVG (radar)
- `h4_structure_locked`, RR ≥2 la execuție, MIN_SL 30p

---

## 11. Fișiere auditate

| Fișier | Rol |
|--------|-----|
| `daily_scanner.py` | Orchestrare scan dimineață, date cTrader, bias fallback, save JSON |
| `smc_detector.py` | CHoCH/BOS, FVG, P/D, pip, reject paths |
| `pairs_config.json` | Config XAUUSD — `allow_only_continuation: true` (dead key, nefolosit în cod) |
| `pip_utils.py` | `get_pip_size('XAUUSD')` → 0.10 |
| `MarketDataProvider.cs` | Fetch D1/H4, mapare simbol IC Markets |
| `ctrader_cbot_client.py` | Client HTTP port 8010 |

---

## 12. Concluzie

Absența setup-urilor și a Daily BIAS vizibil pentru XAUUSD **nu e cauzată** de pip_size greșit (Ip.2) sau de filtrul P/D 20% (Ip.4).

**Cauza principală:** crash pe linia **4251** (`calculate_premium_discount` inexistent) pentru setup-uri **CONTINUATION** — starea dominantă a Aurului în trend bullish.

**Contribuții secundare:** filtru FVG gold dur (L3488/3499), posibil skip date D1 (L302), bias invizibil în Telegram (L771), Body Close strict în faze de sweep (L3139).

---

*Document generat în urma auditului static din 11.06.2026. Cod nealterat la momentul redactării.*
