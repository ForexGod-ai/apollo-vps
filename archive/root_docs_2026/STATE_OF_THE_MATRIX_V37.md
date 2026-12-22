# 🗺️ STATE OF THE MATRIX — V37.x
## Apollo / Glitch in Matrix — Biblia Tehnică Actuală

**Branch activ:** `cursor/v36-3-radar-live-sync`  
**Ultima versiune documentată:** V37.16 (15 Jun 2026)  
**Autor sistem:** ФорексГод — Глитч Ин Матрикс  
**Fișiere core auditate:** `smc_detector.py` · `daily_scanner.py` · `multi_tf_radar.py` · `setup_executor_monitor.py` · `pip_utils.py`

---

## Cuprins

1. [Arhitectura actuală — fluxul de date](#-capitolul-1-arhitectura-actuală-a-sistemului-fluxul-de-date)
2. [Logica core SMC — regulile sfinte](#-capitolul-2-logica-core-smc-regulile-sfinte-implementate)
3. [Istoricul reparațiilor critice (→ V37.0+)](#-capitolul-3-istoricul-reparațiilor-critice-până-la-v370)
4. [Analiza pândii live — parități active](#-capitolul-4-analiza-pândii-live-status-curent-parități)
5. [Technical debt & următorii pași](#-capitolul-5-technical-debt-remaining--următorii-pași)

---

# 🏗️ CAPITOLUL 1: ARHITECTURA ACTUALĂ A SISTEMULUI (FLUXUL DE DATE)

## 1.1 Principiul central: `monitoring_setups.json` ca bus asincron

Sistemul **nu** folosește o bază de date relațională pentru semnale. Hub-ul central este fișierul **`monitoring_setups.json`** — o structură JSON atomică (write via `.tmp` + `os.replace()`) la care scriu **trei procese independente** cu cicluri diferite:

| Proces | Script | Interval | Rol |
|--------|--------|----------|-----|
| **Scanner** | `daily_scanner.py` | 00:05 RO (via `auto_scanner_daemon.py`) | Detectează setup-uri noi pe D1/H4, scrie record inițial |
| **Radar** | `multi_tf_radar.py --watch` | 30s (5–10s adaptiv) | Scan live H4/H1, setează `EXECUTE_NOW`, Telegram semnal |
| **Executor** | `setup_executor_monitor.py --loop` | 5s | Citește `EXECUTE_NOW`, calculează SL/TP live, scrie `signals.json` |

Procese satelit (nu scriu setup-uri, dar completează fluxul):

| Proces | Rol |
|--------|-----|
| `watchdog_monitor.py` | Ține radar + executor + sync viu 24/7 |
| `position_monitor.py` | Detectează poziții noi la broker → **GLITCH ACTIVATED** Telegram |
| `signal_confirmation_monitor.py` | Logging fill + alerte REJECTED (V37.16: **fără** Telegram la EXECUTED) |
| `ctrader_sync_daemon.py` | Sincronizează `trade_history.json`, `active_positions.json` |
| `telegram_command_center.py` | `/status`, `/resume`, `/news`, etc. |

### Diagramă flux

```mermaid
flowchart LR
    subgraph L1["Layer 1 — Discovery (zilnic)"]
        DS[daily_scanner.py]
        SD[smc_detector.scan_for_setup]
        DS --> SD
        SD -->|V33 SMART MERGE| JSON[(monitoring_setups.json)]
    end

    subgraph L2["Layer 2 — Live Radar (30s)"]
        MR[multi_tf_radar.py]
        MR -->|radar_* fields + EXECUTE_NOW| JSON
        MR -->|1× per setup| TG1[Telegram: EXECUTE NOW]
    end

    subgraph L3["Layer 3 — Execution (5s)"]
        EX[setup_executor_monitor.py]
        JSON --> EX
        EX -->|signals.json| CBOT[cTrader cBot :8767]
        CBOT -->|fill| POS[position_monitor.py]
        POS --> TG2[Telegram: GLITCH ACTIVATED]
    end
```

---

## 1.2 Ciclul de viață al unei parități (matematic)

### Faza A — Detecție Daily (`daily_scanner.py` → `smc_detector.py`)

1. **Input date:** D1 (365 bare), H4 (200), H1 (300), W1 (52) — din `pairs_config.json → scanner_settings.lookback_candles`.
2. **`scan_for_setup()`** rulează pe fiecare simbol din `pairs_config.json`:
   - Detectează swing-uri, CHoCH, BOS (Body Close Only — vezi Capitolul 2).
   - Clasifică `strategy_type`: `reversal` sau `continuation`.
   - Calculează FVG, equilibrium, P/D, RR structural.
3. **Output în JSON** via `save_monitoring_setups()` (V33 SMART MERGE):
   - Setup complet → `status: "WAITING_D1_PULLBACK"` + `poi_top/bottom`, `strategy_type`, `daily_target_price`.
   - Fără FVG complet → **bias fallback** tot cu `WAITING_D1_PULLBACK`, dar `poi_top/bottom: null`, `bias_fallback: true`.
4. **Merge policy:** Paritățile cu status activ din zilele anterioare **nu sunt șterse**. Doar statusurile terminal (`INVALIDATED`, `EXPIRED`, `CLOSED`, etc.) sunt ignorate la re-adaugare.

### Faza B — Pândă live (`multi_tf_radar.py`, la fiecare 30s)

Pentru fiecare setup din JSON cu status ∉ `{TRADE_OPEN, INVALIDATED, COMPLETED_WITHOUT_ENTRY, ...}`:

1. **`_apply_lifecycle_gates()`** (înainte de scan structural):
   - **Gate 1:** Preț sub `daily_swing_low` (LONG) / peste `daily_swing_high` (SHORT) → `INVALIDATED`.
   - **Gate 2:** Preț atinge `daily_tp_price` fără `entry1_filled` → `COMPLETED_WITHOUT_ENTRY`.
   - **Gate 3:** Timeout calendar — **ELIMINAT V35**.

2. **`analyze_setup()`**:
   - Preț live de la cBot port **8010**.
   - **`analyze_timeframe("H1")`** — 400 bare, ATR × 0.8.
   - **`analyze_timeframe("H4")`** — 300 bare, ATR × 1.0 (cu fallback chain V36.4 dacă brokerul refuză).
   - **`_evaluate_pd_guard()`** — **3 bare D1** pentru midpoint Premium/Discount (V36.5).

3. **Decizie execuție** (`decide execution_ready`):
   - CHoCH ≤ 3 bare + preț **în FVG** (body-close confirmat) → `_arm_execute_now()`:
     - `EXECUTE_NOW = True` în memorie + **`_flush_execute_now_to_json()`** instant (V37.6).
     - Telegram **EXECUTE NOW** — o singură dată per setup (`execute_now_alert_sent`, V37.9).
   - Altfel → actualizează doar câmpurile `radar_1h_*`, `radar_4h_*`, `radar_verdict`.

4. **`_batch_sync_to_monitoring_setups()`** — merge parțial; **nu șterge** FVG din JSON dacă un ciclu nu detectează FVG (V34 FVG Memory Protection).

### Faza C — Execuție (`setup_executor_monitor.py`, la fiecare 5s)

1. Citește `monitoring_setups.json`.
2. Pentru setup cu `EXECUTE_NOW=True` și `entry1_filled=False`:
   - Bypass filtru status (V30.4).
   - **SL live:** `_calc_structural_sl_4h()` — minim **30 pips** (V37.2, `MIN_SL_PIPS`).
   - **TP live:** `_calc_structural_tp_d1()` sau `daily_tp_price`.
   - **`_final_safety_check()`** — 4 garzi (RR net ≥ 1:2, SL 30–100p, capital ≤ 5.1%, `h4_structure_locked`).
   - `executor.execute_trade()` → **`signals.json`** (silent).
3. La succes: `entry1_filled=True`, `status=TRADE_OPEN`, **`pop('EXECUTE_NOW')`**.
4. **Write-back atomic** cu **`_merge_processed_with_fresh_radar()`** (V37.13) — nu șterge `EXECUTE_NOW` fresh scris de radar între read și save.

### Faza D — Confirmare la broker

```
cBot execută → poziție în active_positions.json
             → position_monitor.py → Telegram GLITCH ACTIVATED
             → signal_confirmation_monitor.py → log local only (V37.16)
```

**Lag maxim teoretic:** Radar flush → Executor read = **≤ 5 secunde** (executor la 5s, radar flush instant la EXECUTE_NOW).

---

## 1.3 Câmpuri JSON cheie (contract între module)

| Câmp | Scrie | Citește | Semnificație |
|------|-------|---------|--------------|
| `status` | Scanner, Radar gates, Executor | Toate | Stare lifecycle |
| `strategy_type` | Scanner | Radar, Executor Guard#4 | `reversal` / `continuation` |
| `daily_swing_low/high` | Scanner | Radar Gate 1 | Invalidare structurală |
| `daily_target_price` / `daily_tp_price` | Scanner / Radar | Radar Gate 2, Executor TP | Țintă D1 |
| `radar_1h_*`, `radar_4h_*` | Radar | Executor (entry FVG), `/status` | Stare live intraday |
| `h4_structure_locked` | Radar / Executor auto | Executor Guard#4 | CHoCH/BOS 4H valid ≤ 72 bare |
| `h4_sl_price` | Radar | Executor fallback SL | SL structural 4H din radar |
| `pd_guard_passed` | Radar | Logging | Premium/Discount live |
| **`EXECUTE_NOW`** | Radar | Executor | **Trigger unic de execuție** |
| `execute_now_alert_sent` | Radar | Radar dedup | Telegram deja trimis |
| `entry1_filled` | Executor | Radar, Executor | Poziție deschisă |

---

# 📊 CAPITOLUL 2: LOGICA CORE SMC (REGULILE SFÂNTE IMPLEMENTATE)

Implementarea canonică este în **`smc_detector.py`**. Radarul (`multi_tf_radar.py`) re-aplică aceleași reguli pe date live H4/H1; executorul **nu** reconstruiește SMC — doar validează și execută.

---

## 2.1 BODY CLOSE ONLY — CHoCH și BOS

**Funcție:** `detect_choch_and_bos()` — **V36.0 FIX B1**

### Regula

Confirmarea unui break structural se face **exclusiv cu închiderea corpului** (`df['close']`), **nu** cu fitilul (`high`/`low`).

```python
# Pentru swing high anterior (break bullish):
_prev_body_h = max(open[prev_high], close[prev_high])   # vârful CORPULUI, nu wick-ul
for bar in range(prev_high.index + 1, swing.index + 1):
    if close[bar] > _prev_body_h:
        → CONFIRMED (CHoCH sau BOS după prev_trend)

# Pentru swing low anterior (break bearish):
_prev_body_l = min(open[prev_low], close[prev_low])
for bar in range(...):
    if close[bar] < _prev_body_l:
        → CONFIRMED
```

### De ce fitilul = doar lichiditate

- Wick-ul poate depăși nivelul structural fără acceptare (liquidity sweep / stop hunt).
- Pe perechi volatile (GBPNZD, XTIUSD, JPY crosses), compararea cu wick-ul genera **CHoCH/BOS fantomă** sau **ratări** ale unor break-uri valide pe body.
- Dacă niciun close nu depășește body extreme → **nici CHoCH, nici BOS** — sweep tratat ca zgomot.

**Confirmare suplimentară 4H:** `get_4h_body_close_confirmation()` — respinge dacă doar wick-ul a trecut `break_price`, `max_age_candles=48`.

**Radar live:** Aceeași logică în `analyze_timeframe()` — CHoCH trebuie ≤ **3 bare** pe TF-ul activ + preț fizic în FVG pentru `EXECUTE_NOW`.

---

## 2.2 REVERSAL vs CONTINUITY — clasificare matematică

**Funcție:** `scan_for_setup()` — **V25.0 UNIVERSAL BIAS** (V37.0: `detect_strategy_type()` eliminat ca dead code)

### Criteriu unic: index bar al semnalului dominant

```python
if latest_choch and latest_bos:
    if latest_choch.index >= latest_bos.index:
        strategy_type = 'reversal'      # CHoCH mai recent → schimbare de trend
    else:
        strategy_type = 'continuation'  # BOS mai recent → trend-riding
elif latest_choch:
    strategy_type = 'reversal'
elif latest_bos:
    strategy_type = 'continuation'
```

### Consecințe downstream

| Tip | Equilibrium | Semnificație |
|-----|-------------|--------------|
| **REVERSAL** | `calculate_equilibrium_reversal()` — 50% din piciorul **pre-CHoCH** (extrem vechi → break CHoCH) | Schimbare de structură macro |
| **CONTINUITY** | `calculate_equilibrium_continuity()` — 50% din impulsul **post-CHoCH** (prim swing după CHoCH → break BOS) | Continuare trend |

**Momentum special:** `consecutive_bos_count >= 3` + `continuation` → FVG sintetic `is_momentum_entry=True` (bypass parțial filtre FVG/P/D).

**Radar guard REVERSAL:** EXECUTE_NOW blocat pe zonă Equilibrium sintetică fără CHoCH 4H real confirmat (V24.6 Daily Bias Guard).

---

## 2.3 Scutul P/D Guard (Premium / Discount Live)

Există **două straturi** — unul în scanner (D1 macro), unul în radar (D1 live minimal).

### A) Scanner — `validate_fvg_in_pd_zone()` (V8.4)

- Equilibrium macro = `(macro_high + macro_low) / 2`
- **LONG valid:** `fvg.bottom <= equilibrium × 1.20` (toleranță 20%)
- **SHORT valid:** `fvg.top >= equilibrium × 0.80`

### B) Radar — `_evaluate_pd_guard()` (V36.5, Always-On)

**Download minimal:** **3 bare D1** — doar ultima lumânare daily.

```python
d1_high = df_d1['high'].iloc[-1]
d1_low  = df_d1['low'].iloc[-1]
midpoint = (d1_high + d1_low) / 2

# LONG (bullish): valid DOAR în Discount (preț <= midpoint)
# SHORT (bearish): valid DOAR în Premium (preț >= midpoint)
```

**V36.5 schimbare critică:** P/D Guard **blochează EXECUTE_NOW**, dar **NU oprește scanarea H4/H1**. JSON se actualizează mereu (`pd_guard_passed`, `pd_guard_reason`).

### C) Scanner READY-only filter (V26.0)

La status `READY` (legacy): respinge LONG dacă `_pd_pct > 85%`, SHORT dacă `_pd_pct < 15%`. **REVERSAL** și **MOMENTUM** sunt scutite.

---

## 2.4 Risk-Reward — filtre STRICT ≥ 1:2

### Nivel 1 — Scanner `calculate_entry_sl_tp()`

| Context | Prag RR |
|---------|---------|
| `daily_bias_active` (WAITING_D1_PULLBACK) | **≥ 1:2.0** |
| Normal (4H aliniat, READY) | **≥ 1:4.0** |

Sub prag → `return None, None, None` (setup respins la scan).

### Nivel 2 — Radar `_rr_shield_blocks_execute()` (V37.7)

Blochează `_arm_execute_now()` dacă RR entry→TP vs SL **< 2.0** (calcul live cu `pip_utils`).

### Nivel 3 — Executor `_final_safety_check()` (Fix #13)

| Guard | Regulă |
|-------|--------|
| **Guard 2b** | SL ≥ **30 pips** (`MIN_SL_PIPS`, V37.2) |
| **Guard 1** | RR **net** ≥ **1:2** (după ~0.7p comision per side) |
| **Guard 2** | SL ≤ **100 pips** (`MAX_SL_PIPS`) |
| **Guard 3** | Pierdere estimată ≤ **5.1%** balance |
| **Guard 4** | `h4_structure_locked=True` + `strategy_type` valid |

### Nivel 4 — SL structural live (V37.2)

La `EXECUTE_NOW`, executorul **recalculează SL pe 4H live** — JSON cu micro-stop (< 30p) este respins. Prioritate: SL live 4H → `h4_sl_price` din radar → ATR fallback.

---

## 2.5 `pip_utils.py` — sursă unică V37.0

```python
JPY pairs     → 0.01
XAU/XAG/GOLD  → 0.10   # 1 pip = $0.10
BTC/ETH/crypto→ 1.0    # 1 pip = $1.00
XTI/WTI/OIL   → 0.01   # V36.0: era 0.0001 → SL de 100× prea mare
Forex standard→ 0.0001
```

Folosit de: `smc_detector`, `multi_tf_radar`, `setup_executor_monitor`, `telegram_notifier`.

---

# 🛠️ CAPITOLUL 3: ISTORICUL REPARAȚIILOR CRITICE (PÂNĂ LA V37.0+)

## 3.1 Crash `.empty` / float64 — Stop Loss structural

| Versiune | Bug | Fix |
|----------|-----|-----|
| **V36.1** | `UnboundLocalError` pe `body_lows_4h` / `body_highs_4h` în `calculate_entry_sl_tp()` | Pre-calcul la începutul branch-ului LONG/SHORT |
| **V36.2** | `atr_daily.empty` / Series vs float64 — TP calculat cu NaN | `atr_daily_val = float(atr_daily) if atr_daily else 0.0` |
| **V10.4** | `debug` param `UnboundLocalError` în `scan_for_setup()` | Parametru explicit `debug: bool = False` |
| **V37.1** | `choch_break_price` crash + FVG corupt (ex. 4139 pe pereche 0.57) | `_fvg_prices_sane()` în radar — ratio preț/FVG ∈ [0.1, 10] |

**Simptom VPS:** Executor/radar oprea ciclul cu `AttributeError: 'float' object has no attribute 'empty'` — acum crash-safe cu fallback ATR și logging explicit.

---

## 3.2 Unghiul mort Cripto / Mărfuri — `pip_size` unificat

| Simbol | Bug (pre-V36) | Fix |
|--------|---------------|-----|
| **XTIUSD** | `pip_size=0.0001` → SL calculat de **100×** prea departe | `0.01` în `pip_utils`, radar, smc_detector |
| **BTCUSD** | SL pips calculat cu 0.0001 → RR Guard fals | `pip_size=1.0` |
| **XAUUSD** | Inconsistență între module | `pip_size=0.10` centralizat |

**V36.3–V36.4:** `_BROKER_SYMBOL_ALIASES` — `BTCUSD→BTC/USD`, `XTIUSD↔WTIUSD`. Simbolul din JSON are **prioritate**; alias-urile sunt fallback.

**V37.8:** `sl_entry_magnitude_sane()` — respinge SL corupt din JSON (ex. GBPNZD SL 1.38 la entry 2.30).

---

## 3.3 Excizia ~950 linii cod mort + logging defensiv

**Sprint V37.0** (commit `bc31433`, documentat în `CHANGELOG_V37.0.md`):

| Fișier | Linii eliminate | Ce s-a șters |
|--------|-----------------|--------------|
| `setup_executor_monitor.py` | **−935** | Corp unreachable `_check_radar_entry()` / `_check_pullback_entry()` (V31 stubs) |
| `smc_detector.py` | **−289** | `detect_strategy_type()`, `_adaptive_lookback()`, `_analyze_pre_choch_structure()` |
| `multi_tf_radar.py` | **−27** | `_daily_target_v31`, enum mort, imports duplicate |
| `daily_scanner.py` | **−10** | `is_gbp` orphan, bloc TZ comentat |

**`except: pass` → `logger.warning`** în locații prioritare:
- Spread guard executor (V37.0)
- P/D guard radar (V36.5 — print explicit + reason string)
- Guard#3 balance read (V37.0)
- Poarta 1 price fetch daily_scanner

**Rămas problematic:** `setup_executor_monitor.py` ~linia 1290 — `except: pass` în position guard (malformed `active_positions.json` trece silent).

---

## 3.4 Auto-Fallback H4 mărfuri — limită broker 300 bare

**Funcție:** `multi_tf_radar.py → _bar_count_chain()` — **V36.4**

```python
# FX standard:
chain = [primary, primary//2, 150, 100, 50]   # minim 20 bare acceptate

# Crypto / Commodities (BTCUSD, XTIUSD, XAUUSD):
chain = [primary, primary//2, 200, 150, 100, 50]
```

**Flow download** (`get_historical_data()`):
1. Încearcă simbolul JSON, apoi alias-uri broker.
2. Pentru fiecare `(simbol, N_bare)` din chain → request cBot.
3. Dacă toate eșuează → `_log_radar_warn()` — **setup rămâne în JSON**, retry la 30s (nu INVALIDATED).

**Radar TF defaults:**
- H1 scan: **400 bare**
- H4 scan: **300 bare** (țintă; fallback la 150/100/50 pe mărfuri)
- P/D Guard: **3 bare D1**

---

## 3.5 Reparații post-V37.0 (sprint Telegram & execuție)

| Ver. | Problemă | Rezolvare |
|------|----------|-----------|
| **V37.6** | Executor pierdea EXECUTE_NOW între flush radar și batch sync | `_flush_execute_now_to_json()` instant |
| **V37.9** | Duplicate Telegram EXECUTE NOW (FVG flicker, restart) | `execute_now_alert_sent` persistent în JSON |
| **V37.13** | Race: executor write-back ștergea EXECUTE_NOW fresh | `_merge_processed_with_fresh_radar()` |
| **V37.14** | `/status` LIMIT HIT greșit vs Deep Sleep ACTIVE | P/L aliniat cu `daily_state.json` + `/resume` |
| **V37.15** | WAR MAP ore UTC etichetate EET | Default TZ UTC → `Europe/Bucharest` |
| **V37.16** | Duplicate TRANZACȚIE EXECUTATĂ vs GLITCH ACTIVATED | Fill Telegram dezactivat în `signal_confirmation_monitor` |

---

# 📡 CAPITOLUL 4: ANALIZA PÂNDII LIVE (STATUS CURENT PARITĂȚI)

## 4.1 Universul activ — 16 parități (`pairs_config.json`)

### Forex Major (6)
| Simbol | Categorie | Notă backtest |
|--------|-----------|---------------|
| USDCAD | forex_major | +92.5%, 80% WR |
| USDCHF | forex_major | +82.1%, 100% WR |
| AUDUSD | forex_major | +63.3%, 100% WR |
| USDJPY | forex_major | +45.5%, 100% WR |
| EURUSD | forex_major | +11.2%, 33% WR (marginal) |
| NZDUSD | forex_major | +14.4%, 83% WR |
| GBPUSD | forex_major | +6.3%, 25% WR (marginal) |

### Forex Cross (6)
| Simbol | Notă |
|--------|------|
| AUDJPY | +46.4%, 100% WR |
| EURGBP | +42.3%, 100% WR |
| GBPCAD | +37.3%, 80% WR |
| GBPJPY | +14.4%, 100% WR |
| GBPNZD | +44.3%, 25% WR — R:R mare, volatilitate |
| EURJPY | Re-enabled V8.4 |

### Commodities (2)
| Simbol | Notă |
|--------|------|
| **XAUUSD** | Gold — V3.3 HYBRID entry, max 4 trades/FVG |
| **XTIUSD** | WTI Oil — alias broker `WTIUSD`, bar fallback agresiv |

### Crypto (1)
| Simbol | Notă |
|--------|------|
| **BTCUSD** | Alias broker `BTC/USD`, pip_size=1.0 |

### Eliminate din univers (`removed_pairs`)
EURAUD, EURCHF, GBPAUD, GBPCHF, XAGUSD, AUDNZD, NZDCAD, EURCAD, AUDCAD, EURNZD — WR slab sau zero trades.

---

## 4.2 Statusuri setup în `monitoring_setups.json`

| Status | Setat de | Semnificație |
|--------|----------|--------------|
| `WAITING_D1_PULLBACK` | Scanner | Bias D1 confirmat, așteptăm structură intraday |
| `MONITORING` | Scanner re-eval / Executor reject | Echivalent funcțional WAITING |
| `READY` | Legacy | Force-exec via V10.5 4H re-check |
| `WAITING_4H_CHOCH` / `WAITING_1H_CHOCH` | Design | Tranzițional — radar actualizează câmpuri `radar_*` |
| **`EXECUTE_NOW`** (bool) | Radar | Trigger execuție — **nu** e status, e flag |
| `TRADE_OPEN` | Executor | Poziție live |
| `WAITING_POSITION_CLOSE` | Executor V10.9 | Aceeași direcție deja deschisă la broker |
| `INVALIDATED` | Radar Gate 1 | Structură D1 spartă |
| `COMPLETED_WITHOUT_ENTRY` | Radar Gate 2 | TP D1 atins fără entry |
| `EXPIRED` | Executor | RR/timeout respins |

---

## 4.3 Optimizare resurse VPS — download minimal de bare

### Principiu: nu descărca ce nu folosești

| Component | TF | Bare | Scop |
|-----------|-----|------|------|
| P/D Guard radar | D1 | **3** | Midpoint ultima lumânare — decizie Premium/Discount |
| Scanner daily bias | D1 | 365 | Macro structură anuală |
| Radar H1 | H1 | 400 | CHoCH ≤ 3 bare + FVG (~16 zile) |
| Radar H4 | H4 | 300→50 fallback | CHoCH 4H + lock structură |
| Executor EXECUTE_NOW | H4 + D1 | 225 + 100 (cached) | SL/TP live recalc |
| Executor cache TTL | D1/H4/H1 | — | 4h / 30min / 5min — reduce HTTP de la ~27 la ~5–10/ciclu |

### Interval adaptiv radar (`_compute_adaptive_interval()`)

| Condiție | Interval |
|----------|----------|
| Default | 30s |
| Setup-uri `WAITING_*_PULLBACK` active | 10s |
| Preț < 10 pips de FVG | **5s** |

### Deep Sleep

Când daily loss limit activ → **zero** HTTP calls din executor (V9.3). Radar poate continua scanarea (informare), dar executorul nu execută.

---

## 4.4 Verificare dimineață — comenzi VPS

```cmd
cd /d "C:\Users\Administrator\Desktop\Glitch in Matrix\trading-ai-agent apollo"
git pull

powershell Get-Content logs\multi_tf_radar_stdout.log -Tail 20
powershell Get-Content logs\setup_executor_monitor_stdout.log -Tail 20

findstr /i "EXECUTE_NOW execute_now_alert_sent V37" monitoring_setups.json
```

**Radar sănătos:** `[V36.5 SCAN DONE]`, `X analyzed | 0 errors`, timestamp recent.  
**Executor sănătos:** loop 5s activ, `[V37.13 RADAR MERGE]` când e cazul, `[V31.0 EXECUTE_NOW]` la execuție.

---

# 🚀 CAPITOLUL 5: TECHNICAL DEBT REMAINING & URMĂTORII PAȘI

## 5.1 Execuție & monitorizare

| Item | Status | Impact | Recomandare |
|------|--------|--------|-------------|
| **Trailing Stop dinamic** | ❌ Neimplementat | SL static post-entry | Trade management în `position_monitor.py` — mutare SL la BE după +1R |
| **Entry 2 Scale-In** | ❌ Dezactivat V37.0 | Config stale în `pairs_config.json` | Curățare config sau re-implementare conștientă |
| **`signal_confirmation_monitor` în watchdog** | ❌ Manual start | Proces poate lipsi după restart | Adăugare în `watchdog_monitor.py` (logging only post-V37.16) |
| **`except: pass` position guard** | ⚠️ Parțial | Guard poate fi bypassat silent | Înlocuire cu `logger.warning` |
| **READY path V10.5** | ⚠️ Legacy | Cod extins potentially unreachable | Audit + simplificare la EXECUTE_NOW-only |
| **CHOCH_1H_DETECTED handler** | ⚠️ Dead code V31 | ~30 linii unreachable în executor | Ștergere sprint viitor |

---

## 5.2 Weekend & gap-uri

| Item | Status | Notă |
|------|--------|------|
| **Weekend gap detection** | ❌ Lipsă | Fără protecție Sunday open spike |
| **Rollover guard** | ✅ Parțial | `_check_spread_guard()` blochează 00:00–00:15 UTC |
| **Friday close logic** | ❌ Lipsă | Sistemul tranzacționează 24/7 dacă semnal valid |
| **News weekend WAR MAP** | ✅ V37.15 | Ore corecte EET/EEST |

**Recomandare:** Opțional `WEEKEND_MODE` — radar activ, executor pausat Vineri 21:00 → Duminică 22:00 RO.

---

## 5.3 Telegram — starea curentă (V37.16)

| Eveniment | Sursă | Activ |
|-----------|-------|-------|
| SCAN card (setup nou) | `daily_scanner` → `telegram_notifier` | ✅ |
| EXECUTE NOW (semnal activ) | `multi_tf_radar` → `telegram_notifier` | ✅ 1× per setup |
| GLITCH ACTIVATED (fill) | `position_monitor.py` | ✅ |
| TRANZACȚIE EXECUTATĂ cTrader fill | `signal_confirmation_monitor` | ❌ Dezactivat V37.16 |
| TRADE REJECTED | `signal_confirmation_monitor` | ✅ |
| VOLATILITY RADAR (15 min news) | `news_calendar_monitor` | ✅ |
| WAR MAP săptămânal | `news_calendar_monitor` | ✅ |

---

## 5.4 Priorități recomandate (Q3 2026)

### P0 — Stabilitate operațională
1. **`signal_confirmation_monitor` + `clean_restart_windows.ps1`** — `--loop` obligatoriu pe executor + radar în script restart.
2. **Verificare zilnică split-brain** — radar log vs executor log timestamps (`/status` + tail logs).

### P1 — Calitate semnal
3. **V37.2 macro anchor W1** — CHoCH macro nu suprascris de pullback BOS (commit `f3f41c7` parțial — audit complet).
4. **RR Shield stale `stop_loss`** în `_rr_shield_blocks_execute()` — recalc live vs JSON vechi.
5. **`entry1_filled`** setat doar la confirmare broker, nu la queue write.

### P2 — UX & ops
6. Commit `COMMAND_CENTER_ELITE.md` aliniat la V37.16.
7. **Trailing BE** la +1R în position_monitor.
8. **Weekend gap filter** opțional.

---

## Anexe

### A. Procese watchdog (referință)

```
watchdog_monitor.py          → 60s health check
setup_executor_monitor.py    → --interval 5 --loop
multi_tf_radar.py            → --watch --interval 30
daily_scanner / auto_scanner → 00:05 RO
position_monitor.py
ctrader_sync_daemon.py
news_calendar_monitor.py
telegram_command_center.py
```

### B. Fișiere JSON critice

| Fișier | Rol |
|--------|-----|
| `monitoring_setups.json` | Hub setup-uri |
| `signals.json` | Queue cBot |
| `execution_report.json` | Confirmări fill cBot |
| `active_positions.json` | Poziții live |
| `trade_history.json` | P/L + balance |
| `data/daily_state.json` | P/L zilnic + reset `/resume` |
| `pairs_config.json` | Univers 16 parități |

### C. Versiuni git recente (referință deploy)

```
0660594 V37.16 — disable cTrader fill Telegram
6d047e2 V37.15 — news calendar EET/EEST
8caad32 V37.14 — /status P/L + setups
330db46 V37.13 — EXECUTE_NOW merge race fix
b7a8aac V37.9  — EXECUTE NOW dedup
bc31433 V37.0  — dead code removal (~950 linii)
e8e90ed V36.5 — P/D Guard Always-On
07f2d2f V36.4 — H4 bar fallback commodities
272343f V36.3 — pip_size crypto/commodities
```

---

*Document generat din audit cod sursă — Apollo VPS, branch `cursor/v36-3-radar-live-sync`.*  
*Pentru operațiuni zilnice: vezi și `COMMAND_CENTER_ELITE.md`.*
