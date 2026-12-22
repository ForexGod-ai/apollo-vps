# PROJECT MASTER MAP — Glitch in Matrix (Apollo VPS)

**Generat:** 2026-12-22 (inspecție read-only pe codul curent)  
**Branch referință:** `cursor/v36-3-radar-live-sync`  
**Scop:** hartă unică pentru owner/dev — unde curg datele, ce rulează live, ce fișier atingi pentru ce.  
**Exclus din toate auditurile:** `data/historical_cache/` (nu documentat aici).

Documente complementare: `docs/ARCHITECTURE_OVERVIEW.md`, `docs/ROOT_AUDIT.md`, `docs/ROOT_PY_FINAL_AUDIT.md`, ghiduri `README_PRODUCTION.md` / `VPS_DEPLOYMENT_GUIDE.md`.

---

## 1. Arhitectura generală & flow end-to-end

### Explicație (simplu)

1. **cTrader** expune OHLC pe **8767** și preț live pe **8010** (cBots `MarketDataProvider` / `PythonSignalExecutor`).
2. **Morning scan (D1)** — `daily_scanner.py` (+ `smc_detector` path `scan_*`) descarcă bare, calculează bias/POI D1 și scrie setup-uri în **`monitoring_setups.json`**.
3. **Radar 4H live** — `multi_tf_radar.py --watch` este **sursa de adevăr** pentru intrare live: după POI touch → **TRACKING_IMPULSE** → **IMPULSE_COMPLETE** (2 bare fără nou extrem) → zonă = cel mai mare **FVG** ne-mitigat în Premium/Discount pe piciorul impulsului, sau fallback **Fib 70–80%** pe impuls înghețat.
4. **Executor** — `setup_executor_monitor.py` citește `radar_*` + gates, calculează lot (`unified_risk_manager` + `SUPER_CONFIG.json`), append în **`signals.json`** via `ctrader_executor.py`.
5. **cBot** citește `signals.json`, plasează ordine; confirmări în `trade_confirmations.json` / sync în `trade_history.json`.
6. **Telegram** — alerte structurale/execute + Command Center; **Dashboard** — `dashboard_server.py`.

### Diagramă Mermaid

```mermaid
flowchart LR
  subgraph broker [cTrader]
    P8767[8767 OHLC]
    P8010[8010 Live Price]
    CBOT[PythonSignalExecutor.cBot]
  end

  subgraph scan [D1 Morning]
    ASD[auto_scanner_daemon.py]
    DS[daily_scanner.py]
    SMC[smc_detector scan_* + D1 SM]
  end

  subgraph hub [Hub JSON root]
    MS[(monitoring_setups.json)]
    SIG[(signals.json)]
  end

  subgraph radar [4H Live — adevăr intrare]
    RDR[multi_tf_radar.py 30s]
    H4[smc_detector/h4_engine.py]
    FVG[fvg.py largest P/D FVG]
    RG[radar_gates.py]
  end

  subgraph exec [Execuție]
    EX[setup_executor_monitor.py 5s]
    CE[ctrader_executor.py]
    URM[unified_risk_manager.py]
  end

  subgraph news [Știri]
    NF[news_fetcher.py]
    UN[(data/upcoming_news.json)]
    NCM[news_calendar_monitor.py]
  end

  subgraph out [UI]
    TG[telegram_notifier + command_center]
    DB[dashboard_server.py]
  end

  P8767 --> DS
  P8767 --> RDR
  P8010 --> EX
  P8010 --> RDR
  ASD -->|Lu/Mi/Vi 07:00 EET| DS
  DS --> SMC --> MS
  MS --> RDR
  RDR --> H4 --> FVG
  RDR --> RG --> MS
  MS --> EX
  RG --> EX
  URM --> EX
  EX --> CE --> SIG --> CBOT
  CBOT --> broker
  NF --> UN --> NCM
  NCM --> EX
  MS --> TG
  RDR --> TG
  EX --> TG
  MS --> DB
```

---

## 2. Supervizor & daemoni live (`watchdog_monitor.py`)

**Watchdog:** `python watchdog_monitor.py --interval 60` — verifică/repornește procese, alerte Telegram la restart, news zilnic, auto-resume 00:05 RO.

**Prioritate la primul start:** `ctrader_sync_daemon.py`, `dashboard_server.py`.

### 9 procese monitorizate (continuu)

| # | Proces | Trigger / frecvență | Citește (principal) | Scrie (principal) | Interacțiuni |
|---|--------|---------------------|---------------------|-------------------|--------------|
| 1 | `setup_executor_monitor.py --interval 5 --loop` | Loop 5s | `monitoring_setups.json`, `news_calendar_utils`, preț 8010, `SUPER_CONFIG.json` | `signals.json`, `execution_report.json`, patch `monitoring_setups.json`, `signal_cache` | `ctrader_executor`, `SMCDetector`, `TelegramNotifier`, `CTraderDataProvider` |
| 2 | `position_monitor.py` | Loop continuu (implicit) | Poziții / rapoarte broker, `last_ml_update.json` | Actualizări ML / notificări | `trigger_ml_update.py`, Telegram |
| 3 | `telegram_command_center.py` | Polling Telegram | `monitoring_setups.json`, `data/trades.db`, news/rates JSON, multe root JSON | `data/tg_last_update_id.json`, comenzi (refresh news opțional) | `telegram_command_format`, `macro_rates`, subprocess ocazional |
| 4 | `ctrader_sync_daemon.py --loop` | Loop sync | cTrader / fișiere locale | `trade_history.json`, `data/trades.db` | `broker_data_freshness`, `migrate_to_sqlite` |
| 5 | `news_calendar_monitor.py` | Loop + scheduler intern (WAR MAP, refresh știri) | `data/upcoming_news.json`, `economic_calendar.json` (fallback), macro cache | `data/pending_news_retry.json`, dedup WAR/sniper, rapoarte Telegram | `news_calendar_utils.ensure_upcoming_news_fresh`, `macro_rates` |
| 6 | `news_reminder_engine.py` | Loop T-15 | `data/upcoming_news.json` | `data/sent_reminders.json` | Telegram |
| 7 | `auto_scanner_daemon.py` | Check 60s; scan **Lu/Mi/Vi 07:00** București | `data/last_auto_scan.json`, lock | `data/last_auto_scan.json`, `data/auto_scan_in_progress.lock`, spawn logs | **subprocess** `daily_scanner.py`, `macro_rates` refresh 08:00, raport săptămânal Vineri |
| 8 | `dashboard_server.py` | HTTP server | `monitoring_setups.json`, stare procese | Log dashboard | `dashboard_time_utils` |
| 9 | `multi_tf_radar.py --watch --interval 30` | Ciclu **30s** | `monitoring_setups.json`, OHLC 8767 | `radar_4h_*`, `radar_execution_ready`, merge atomic în `monitoring_setups.json` | `h4_engine.run_h4_range_engine`, `fvg`, `radar_gates`, `telegram_notifier` |

### Spawn / programare în afara celor 9 (tot producție)

| Proces | Cine îl pornește | Trigger | Rol |
|--------|------------------|---------|-----|
| `news_fetcher.py` | `watchdog_monitor._check_daily_news_fetch` | O dată în ora **05:00 UTC** / zi | Scrie **`data/upcoming_news.json`** (mirror FF + scrape) |
| `news_fetcher.refresh_upcoming_news` | `news_calendar_utils.ensure_upcoming_news_fresh` | Înainte de WAR MAP + cron în `news_calendar_monitor` | Același JSON, in-process |
| `daily_scanner.py` | `auto_scanner_daemon` sau manual | Lu/Mi/Vi 07:00 EET sau `run_morning_scan.sh` | Scrie/merge **`monitoring_setups.json`** (setup-uri D1) |

**Pornire Windows VPS (referință):** `vps_deploy_windows.ps1`, `clean_restart_windows.ps1`, `start_all_monitors.bat` — aliniați cu lista de mai sus (fără `realtime_monitor`).

---

## 3. Harta fișierelor live — unde editez ce?

### 3.1 SMC D1 & Morning Scan

| Locație | Rol |
|---------|-----|
| **`daily_scanner.py`** | Orchestrare scan: perechi din `pairs_config.json`, download OHLC, `SMCDetector.scan_for_setup`, ML display (`strategy_optimizer`, `ai_probability_analyzer`), scriere `monitoring_setups.json`, carduri Telegram. |
| **`smc_detector/__init__.py`** | Fațadă `SMCDetector` — compune mixin-urile de mai jos. |
| **`smc_detector/models.py`** | Tipuri: `TradeSetup`, `CHoCH`, `BOS`, `FVG`, `D1AuthContext`, etc. |
| **`smc_detector/scan.py`** | `ScanOrchestratorMixin` — entry `scan_for_setup(...)`. |
| **`smc_detector/scan_setup.py`** | Etape setup (inclusiv path 4H sync morning, **nu** înlocuiește radar live). |
| **`smc_detector/scan_finalize.py`** | Finalizare setup după structură/POI D1. |
| **`smc_detector/scan_entry.py`** | Condiții intrare pe path-ul de scan (morning). |
| **`smc_detector/core_swings.py`** | Swings / fractali partajati. |
| **`smc_detector/core_structure.py`** | State machine structură D1 (HL/LH, continuity). |
| **`smc_detector/d1_leg.py`** | Scope picior D1 activ. |
| **`smc_detector/d1_authority.py`** | Reguli autoritate D1 (continuation vs reversal). |
| **`smc_detector/poi.py`** | Rezolvare POI D1, premium/discount. |
| **`smc_detector/w1.py`** | Context săptămânal (W1). |
| **`smc_detector/fvg.py`** | FVG detect + **`select_largest_unmitigated_fvg_in_impulse_leg`** (folosit de **radar**). |
| **`monitoring_json_io.py`** | Lock atomic, normalizare, read/write sigur `monitoring_setups.json`. |
| **`pip_utils.py` / `poi_utils.py`** | Pip size, SL bounds, anchor POI touch (scanner + radar + executor). |

### 3.2 4H CHoCH & Radar live (adevăr intrare)

| Locație | Rol |
|---------|-----|
| **`multi_tf_radar.py`** | Watch mode, analiză per setup, latch POI, V96 impulse → entry zone → `EXECUTE_NOW`, sync JSON. |
| **`smc_detector/h4_engine.py`** | Range engine 4H body-only: CHoCH/BOS, `_track_impulse_extreme`, **`impulse_complete`**, `bars_since_extreme`. |
| **`smc_detector/fvg.py`** | Selecție FVG în piciorul impulsului (radar). |
| **`radar_gates.py`** | Gates alertă, `fib_entry_zone_70_80`, helpers news pentru radar. |
| **`telegram_alert_dedup.py`** | Dedup alerte 4H Telegram. |
| **`monitoring_radar.py`** | Context radar pe carduri în `telegram_notifier`. |

### 3.3 Execuție & risc

| Locație | Rol |
|---------|-----|
| **`setup_executor_monitor.py`** | Loop execuție: spread, news blackout, latch, lot, scriere semnal. |
| **`ctrader_executor.py`** | Append array **`signals.json`** (path repo root). |
| **`unified_risk_manager.py`** | Lot + limite din **`SUPER_CONFIG.json`**. |
| **`signal_cache.py`** | Dedup / cache semnale procesate. |
| **`ctrader_cbot_client.py`** | HTTP către cBots 8767/8010. |

### 3.4 News & macro rates

| Locație | Rol |
|---------|-----|
| **`news_fetcher.py`** | Mirror FF + merge → **`data/upcoming_news.json`**; `refresh_upcoming_news()`. |
| **`ff_calendar_scraper.py`** | Scrape HTML când mirror e insuficient. |
| **`news_calendar_utils.py`** | Loader unificat evenimente High; **`ensure_upcoming_news_fresh`**. |
| **`news_calendar_monitor.py`** | WAR MAP, VOLATILITY RADAR, macro weekly, **`data/pending_news_retry.json`**. |
| **`news_reminder_engine.py`** | Reminder T-15 paralel. |
| **`macro_rates.py`** | Rate BCE/Fed etc., cache, `/rates`, raport macro. |

### 3.5 Telegram & grafice

| Locație | Rol |
|---------|-----|
| **`telegram_command_center.py`** | Bot comenzi producție (`/stats`, `/monitoring`, `/news`, …). |
| **`telegram_notifier.py`** | Carduri scan, 4H structural, EXECUTE_NOW, grafice. |
| **`telegram_command_format.py`** | Formatare HTML/card shared. |
| **`chart_generator.py`** | PNG/SVG pentru Telegram. |
| **`send_morning_scan_report.py`** | Raport după scan (apelat din `run_morning_scan.sh`). |

### 3.6 Dashboard & infra suport

| Locație | Rol |
|---------|-----|
| **`dashboard_server.py`** | UI local monitorizare. |
| **`dashboard_time_utils.py`** | Timezone / formatare timp dashboard. |
| **`broker_data_freshness.py`** | Staleness date broker. |
| **`trade_manager.py`** | PnL, weekly stats, poziții (scanner + command center). |
| **`trigger_ml_update.py`** | Hook ML din `position_monitor.py`. |
| **`migrate_to_sqlite.py`** | Persistență apelată din sync daemon. |
| **`sitecustomize.py` + `console_utils.py`** | Pretty errors la import Python din repo. |

### 3.7 VPS deploy & cBots (root)

| Fișier | Rol |
|--------|-----|
| **`vps_deploy_windows.ps1`** | Instalare dir `C:\matrix`, venv, pornește watchdog. |
| **`clean_restart_windows.ps1`** | Kill + repornire procese principale. |
| **`kill_all_monitors.ps1`** | Stop procese Python matrix. |
| **`start_all_monitors.bat`** | Batch paralel (sync, executor, telegram, news, watchdog). |
| **`run_morning_scan.sh` / `run_morning_scan_unified.sh`** | Scan manual Mac (păstrate în root). |
| **`PythonSignalExecutor.cs` / `PythonSignalExecutor_VPS.cs`** | cBot execuție semnale. |
| **`MarketDataProvider.cs`** | cBot OHLC + live price. |
| **`TradeHistorySyncer.cs`** | Sync istoric. |
| **`EconomicCalendarBot.cs` / `EconomicCalendarHTTP.cs`** | Calendar economic cTrader (legacy/aux). |

### 3.8 Root `.py` ops (live, dar nu în diagrama principală)

Rămân în root pentru manual / Mac / health — vezi **`docs/ROOT_PY_FINAL_AUDIT.md`** (14× „NECESITĂ DECIZIE OWNER”): ex. `db_backup.py`, `reset_matrix.py`, `realtime_monitor.py`, `add_monthly_events.py`, … **Nu** face parte din cei 9 watchdog.

### 3.9 `archive/` (nu edita pentru runtime)

| Folder | Conținut |
|--------|----------|
| `archive/root_docs_2026/` | Audituri/changelog-uri mutate din root |
| `archive/backtest_and_logs/` | Log-uri vechi, JSON backtest, backup `monitoring_setups_*` |
| `archive/legacy_scripts/` | Scripturi one-off / orphan (audit, backtest, BTC alert, …) |
| `archive/misc_legacy/` | `.plist` launchd, `.sh` Mac/Linux vechi, HTML static, `processed_signals.txt` |
| `archive/docs/`, `archive/scripts/` | Documentație și scripturi istorice |

---

## 4. Fișiere de stare & config (`root` + `data/`)

**Regulă:** fiecare JSON are un **owner** de scriere principal; ceilalți **citesc** sau fac merge controlat.

### Root — critice

| Fișier | Rol | Owner scriere (principal) |
|--------|-----|---------------------------|
| **`monitoring_setups.json`** | Hub setup-uri D1 + câmpuri `radar_4h_*` | **`daily_scanner.py`** (setup nou/merge D1); **`multi_tf_radar.py`** (radar fields); **`setup_executor_monitor.py`** (latch/exec flags); patchuri via `monitoring_json_io` |
| **`signals.json`** | Coadă semnale către cBot (array) | **`ctrader_executor.py`** (apelat din executor) |
| **`SUPER_CONFIG.json`** | Risk %, max poziții (shared cBot) | Manual deploy / owner; citit de `unified_risk_manager` |
| **`trade_history.json`** | Istoric tranzacții | **`ctrader_sync_daemon.py`** |
| **`trade_confirmations.json`** | Handshake execuție | **`ctrader_executor.py`** / cBot sync |
| **`trade_closures.json`** | Închideri raportate | Sync / monitors |
| **`pairs_config.json`** | Perechi + parametri download | Manual; citit `daily_scanner.py` |
| **`learned_rules.json`** | ML scoring display | `strategy_optimizer.py` (generare); citit scanner |
| **`execution_report.json`** | Raport rulări executor | `setup_executor_monitor.py` |
| **`economic_calendar.json`** | Calendar manual (fallback) | Manual / `add_monthly_events.py` (ops) |
| **`active_positions.json`**, **`account_*.json`** | Stare cont/poziții | Sync / rapoarte |
| **`processed_signals_cache.json`** | Dedup | Executor / cache |
| **`trading_config.json`** | Config legacy parțial | Depinde de modul — verifică înainte de edit |
| **`.env`** | Secrete Telegram/cTrader | Manual (nu în git) |

### `data/` — critice (fără `historical_cache/`)

| Fișier | Rol | Owner scriere |
|--------|-----|----------------|
| **`upcoming_news.json`** | Sursă FF High pentru tot pipeline-ul | **`news_fetcher.py`** / `refresh_upcoming_news` |
| **`pending_news_retry.json`** | Retry WAR MAP când mirror întârzie | **`news_calendar_monitor.py`** |
| **`last_auto_scan.json`** | Anti-double-trigger scan | **`auto_scanner_daemon.py`** |
| **`auto_scan_in_progress.lock`** | Lock scan în curs | **`auto_scanner_daemon.py`** |
| **`sent_reminders.json`** | Dedup reminder T-15 | **`news_reminder_engine.py`** |
| **`war_map_last_sent.txt`**, **`macro_report_last_sent.txt`** | Dedup săptămânal | **`news_calendar_monitor.py`** |
| **`sniper_alerted.json`** | Dedup VOLATILITY RADAR | **`news_calendar_monitor.py`** |
| **`cb_rates_cache.json`**, **`last_cb_rates_refresh.json`** | Macro rates | **`macro_rates.py`** / auto_scanner |
| **`telegram_execute_now_blocked.json`** (+ `.lock`) | Gate Telegram execute | Radar / command center |
| **`tg_last_update_id.json`** | Offset polling bot | **`telegram_command_center.py`** |
| **`daily_state.json`**, **`daily_rejections.json`** | Stare zilnică risk | `unified_risk_manager` / trade_manager |
| **`trades.db`**, **`trading_system.db`** | SQLite | **`ctrader_sync_daemon.py`** / migrate |
| **`ff_mirror_cache/`** | Cache mirror FF | **`news_fetcher.py`** |

---

## 5. Ce s-a schimbat recent & starea actuală

### V96 — 4H impulse & zonă intrare (radar live)

- În **`h4_engine.py`**: tracking extrem impuls, **`impulse_complete`** când nu mai apar 2 bare consecutive fără nou extrem.
- În **`multi_tf_radar.py`**: zona de intrare se îngheață după **IMPULSE_COMPLETE** — prioritate **cel mai mare FVG** ne-mitigat în P/D pe piciorul impulsului; fallback **Fib 70–80%** (`radar_gates.fib_entry_zone_70_80`).
- Câmpuri JSON: `radar_4h_impulse_complete`, `radar_4h_entry_zone_*`, dedup Telegram TRACKING vs IMPULSE_COMPLETE.
- **Morning scan 4H** (`scan_setup` / `scan_entry`) rămâne separat; **executorul live** se bazează pe câmpurile scrise de **radar**.

### News auto-refresh

- **`news_fetcher.refresh_upcoming_news`** + **`news_calendar_utils.ensure_upcoming_news_fresh`** înainte de WAR MAP.
- Scheduler în **`news_calendar_monitor.py`** (ex. D 22:55, L 01:00/07:00, la 6h) + watchdog **05:00 UTC** subprocess `news_fetcher.py`.
- **`data/pending_news_retry.json`** când datele nu sunt gata la WAR MAP.

### Curățenie repo (2026-12)

- Root: audit/report `.md`, log-uri, scripturi one-off → **`archive/`** (vezi `docs/ROOT_AUDIT.md`, commit `0e9ce07`).
- 6 scripturi orphan root → **`archive/legacy_scripts/`** (`47b57ab`).
- macOS/Linux: **6× `.plist`** + **16× `.sh`** startup vechi → **`archive/misc_legacy/`** (watchdog + `.ps1`/`.bat` rămân sursa VPS).
- **`docs/ARCHITECTURE_OVERVIEW.md`** + **`docs/ROOT_PY_FINAL_AUDIT.md`** — hartă suport module.

---

## 6. Reguli de mentenanță / „Nu atinge”

| Regulă | Detaliu |
|--------|---------|
| **4H live** | Nu schimba logica de intrare în `scan_entry.py` așteptând să reflecte live — editează **`multi_tf_radar.py` + `h4_engine.py` + `fvg.py`**. |
| **Hub setup-uri** | `monitoring_setups.json` — folosește întotdeauna `monitoring_json_io`; nu scrie manual fără lock. |
| **Știri** | Sursă canonică High FF: **`data/upcoming_news.json`**; nu rescrie doar `economic_calendar.json` și aștepta WAR MAP strict. |
| **`archive/`** | Nu șterge — mutări doar cu audit; runtime nu importă din `archive/`. |
| **`data/historical_cache/`** | Exclus din audituri și din această hartă; nu șterge fără backup. |
| **Watchdog** | Lista de adevăr pentru VPS = **`watchdog_monitor.py`**; scripturile din `archive/misc_legacy/` sunt istoric Mac. |
| **Producție VPS** | Pornire: **`clean_restart_windows.ps1`** / **`watchdog_monitor.py`**; nu reintroduce `realtime_monitor.py` în producție. |
| **cBots** | După schimbări `signals.json` / `SUPER_CONFIG.json`, verifică versiunea **`PythonSignalExecutor*.cs`** pe contul cTrader. |
| **Ops root** | Înainte de a muta un `.py` din root, rulează grep + consultă **`ROOT_PY_FINAL_AUDIT.md`**. |

---

## Verificare rapidă (comenzi)

```bash
# Procese așteptate (Windows logs / tasklist sau ps)
rg "setup_executor_monitor|multi_tf_radar|watchdog_monitor" vps_deploy_windows.ps1 clean_restart_windows.ps1

# Hub există
test -f monitoring_setups.json && test -f data/upcoming_news.json && echo OK

# Radar V96 markers în cod
rg "IMPULSE_COMPLETE|select_largest_unmitigated_fvg" multi_tf_radar.py smc_detector/h4_engine.py
```

---

*Acest fișier este documentație; singurul artefact creat la generare. Codul `.py` / `.json` / `.ps1` nu a fost modificat.*