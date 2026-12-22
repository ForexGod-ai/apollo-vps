# Architecture Overview — Glitch in Matrix (Apollo VPS)

**Generat:** 2026-12-22 (inspecție read-only)  
**Branch de referință:** `cursor/v36-3-radar-live-sync` (V96 impulse tracking + news auto-refresh recent)

Documentul descrie **ce rulează live** în producție conform codului și `watchdog_monitor.py`, nu README-uri vechi (ex. `auto_trading_system.py` lipsește din repo).

---

## 1. Gardianul proceselor (VPS)

**Entry-point principal pentru uptime:** `watchdog_monitor.py`  
- Pornește/repornește procese la ~60s; prioritate startup: `ctrader_sync_daemon.py`, `dashboard_server.py`.  
- **9 procese monitorizate** (V4.3):

| Proces | Rol |
|--------|-----|
| `setup_executor_monitor.py --interval 5 --loop` | Citește `monitoring_setups.json`, EXECUTE_NOW → `signals.json`, spread guard, lot sizing |
| `position_monitor.py` | Poziții deschise / management |
| `telegram_command_center.py` | Bot Telegram interactiv (`/stats`, `/monitoring`, `/news`, `/rates`, …) |
| `ctrader_sync_daemon.py --loop` | Sync cTrader → `trade_history.json` + SQLite |
| `news_calendar_monitor.py` | WAR MAP (D 23:00 EET), VOLATILITY RADAR T-15, macro weekly, **news auto-refresh** |
| `news_reminder_engine.py` | Flash T-15 din `upcoming_news.json` (canal paralel cu calendar monitor) |
| `auto_scanner_daemon.py` | Trigger `daily_scanner.py` Lu/Mi/Vi 07:00 EET; news_fetcher la începutul scanului |
| `dashboard_server.py` | Dashboard local |
| `multi_tf_radar.py --watch --interval 30` | **Radar 4H live** → actualizează `radar_4h_*` în JSON |

**Alte scripturi de pornire** (pot diferi de watchdog): `vps_deploy_windows.ps1`, `clean_restart_windows.ps1`, `start_matrix.sh` (încă menționează `realtime_monitor.py` — **nu** e în watchdog).

---

## 2. Flux date broker

```
cTrader Desktop + cBots (8767 OHLC, 8010 live price)
        ↓
ctrader_cbot_client.py  ← folosit de scanner, radar, executor
        ↓
ctrader_sync_daemon.py → trade_history.json, data/trades.db
```

- **OHLC:** `GET /data?symbol=&timeframe=&bars=` (D1, H4, W1).  
- **Live price:** port 8010 (executor + radar la EXECUTE).

---

## 3. Flux D1 — morning scan (sursă setup-uri)

**Orchestrare:** `auto_scanner_daemon.py` (07:00 EET, Lu/Mi/Vi) sau manual:

```bash
python3 daily_scanner.py          # CLI în daily_scanner.py (~2598+)
# sau scripts: run_morning_scan.sh, run_morning_scan_unified.sh
```

**Pipeline per pereche (rezumat):**

1. `daily_scanner.py` — download D1/H4/W1, `SMCDetector` + `smc_detector.scan_setup` / `scan_finalize` / `scan_entry` (morning path, **separat** de radar 4H live).
2. D1: `build_d1_context`, `run_d1_smc_state_machine` (`core_structure.py`, `d1_authority.py`, `poi.py`).
3. Scrie / merge **`monitoring_setups.json`** (root repo) via `monitoring_json_io.py` (lock atomic).
4. `telegram_notifier.py` — carduri scan, grafice `charts/`.
5. Opțional: `strategy_optimizer.py` / `ai_probability_analyzer.py` — **ML display** pe card (nu gate execuție).

**Stare după scan:** fiecare setup are POI D1, `direction`, `h4_confirmed` (scan), TP D1, etc. Fără radar live, cardul 4H poate rămâne „așteptăm CHoCH” până la primul ciclu radar.

---

## 4. Flux 4H live — singura sursă de adevăr pentru intrare live

**Motor:** `multi_tf_radar.py` (`MultiTFRadar.watch_mode`, interval 30s).

```
monitoring_setups.json
    → analyze_timeframe() per setup activ
    → smc_detector/h4_engine.run_h4_range_engine()   # CHoCH/BOS 4H body-only
    → V96: TRACKING_IMPULSE → IMPULSE_COMPLETE (2 bare fără nou extrem)
    → la IMPULSE_COMPLETE: FVG cel mai mare în leg P/D sau Fib 70–80%
    → _update_setup_with_radar() → radar_4h_* fields
    → EXECUTE_NOW + Telegram (structural + execute) via radar_gates + telegram_notifier
```

**Module cheie:**

| Fișier | Funcție |
|--------|---------|
| `smc_detector/h4_engine.py` | Range engine 4H, impuls origin/extreme, `impulse_complete` |
| `smc_detector/fvg.py` | `select_largest_unmitigated_fvg_in_impulse_leg` (radar) |
| `radar_gates.py` | Gates alertă, `fib_entry_zone_70_80`, news helpers |
| `telegram_alert_dedup.py` | Dedup alerte 4H |

**Morning scan 4H** (`scan_setup.h4_sync_fvg`, `scan_entry.py`) **nu** înlocuiește radarul; executorul live se bazează pe `radar_4h_*` actualizat de radar.

---

## 5. Execuție

**`setup_executor_monitor.py`** (loop 5s):

- Citește `monitoring_setups.json` (`radar_execution_ready`, `radar_verdict`, latch POI).
- `news_calendar_utils.py` — blackout liquidity sniper (blocare intrări noi T-15).
- `unified_risk_manager.py` — lot size.
- Scrie **`signals.json`** pentru cBot `PythonSignalExecutor`.
- Raportare: `execution_report.json` (dacă folosit de monitors aux).

---

## 6. Știri (ForexFactory High)

| Componentă | Rol |
|------------|-----|
| `news_fetcher.py` | Mirror/HTML → **`data/upcoming_news.json`** |
| `scripts/run_news_fetcher.ps1` | Wrapper VPS |
| `news_calendar_utils.py` | Loader unificat (`load_high_impact_events`), strict FF |
| `news_calendar_monitor.py` | WAR MAP, scheduler 22:55/01:00/07:00/6h, `pending_news_retry.json` |
| `news_reminder_engine.py` | Reminder T-15 (citire același JSON) |
| `ff_calendar_scraper.py` | HTML scrape (apelat din news_fetcher) |
| `telegram_command_center.py` | `/news` (+ refresh opțional) |
| `macro_rates.py` | `/rates`, raport macro Luni (calendar monitor) |

**Sursă unică evenimente:** `data/upcoming_news.json` (nu `economic_calendar.json` în mod strict FF).

---

## 7. Telegram

| Modul | Tip |
|-------|-----|
| `telegram_command_center.py` | Polling comenzi (producție watchdog) |
| `telegram_notifier.py` | Formatare carduri, `send_execute_now_alert`, `send_4h_structural_alert`, scan zilnic |
| `start_telegram_bot.py` + `telegram_bot_handler.py` | Cale alternativă (nu în lista watchdog); `start_telegram_bot.py` în `archive/legacy_scripts/` |

---

## 8. Module root suport (LIVE)

Module Python în **root** care nu sunt procese watchdog, dar sunt importate sau rulate de stack-ul §1–§7 (inventar `docs/ROOT_PY_FINAL_AUDIT.md`, 2026-12-22):

| Modul | Rol scurt | Consumatori principali |
|-------|-----------|-------------------------|
| `ctrader_executor.py` | Scriere `signals.json` (array append) pentru cBot | `setup_executor_monitor.py` |
| `signal_cache.py` | Cache / dedup semnale executor | `setup_executor_monitor.py` |
| `pip_utils.py` | Pip size, SL bounds, liquidity helpers | `daily_scanner.py`, `multi_tf_radar.py`, `setup_executor_monitor.py`, `telegram_notifier.py`, `smc_detector/` |
| `poi_utils.py` | POI bounds, touch anchor | `daily_scanner.py`, `multi_tf_radar.py` |
| `chart_generator.py` | Grafice pentru carduri Telegram | `telegram_notifier.py`, `send_morning_scan_report.py` |
| `monitoring_radar.py` | Context radar pe carduri notifier | `telegram_notifier.py` |
| `telegram_command_format.py` | Formatare comenzi / carduri shared | `telegram_command_center.py`, `telegram_notifier.py` |
| `broker_data_freshness.py` | Staleness date broker | `ctrader_sync_daemon.py`, `unified_risk_manager.py`, `trade_manager.py` |
| `trade_manager.py` | PnL / poziții / weekly stats | `auto_scanner_daemon.py`, `unified_risk_manager.py`, `telegram_command_center.py` |
| `trigger_ml_update.py` | Hook actualizare ML | `position_monitor.py` |
| `dashboard_time_utils.py` | Timp / timezone dashboard | `dashboard_server.py`, `trade_manager.py` |
| `migrate_to_sqlite.py` | Migrare / sync SQLite | `ctrader_sync_daemon.py` |
| `sitecustomize.py` | Startup Python (repo root) | încărcat automat; trage `console_utils.py` |
| `console_utils.py` | Traceback / culori terminal | `sitecustomize.py` |
| `send_morning_scan_report.py` | Raport după scan manual/cron | `run_morning_scan.sh` (în afara watchdog) |

**Ops manual / legacy** (rămân în root, nu în această listă): vezi `ROOT_PY_FINAL_AUDIT.md` §4 — 14 module „NECESITĂ DECIZIE OWNER”.

---

## 9. Fișiere de stare (`data/` + root)

### Root (critice live)

| Fișier | Consumatori |
|--------|-------------|
| `monitoring_setups.json` | Scanner, radar, executor, command center, notifier |
| `signals.json` | Executor → cTrader |
| `trade_history.json` | Sync daemon, stats, scanner merge poziții |
| `pairs_config.json` / `learned_rules.json` | Scanner, ML display |
| `economic_calendar.json` | Fallback manual calendar (news monitor); nu în strict FF list |

### `data/` (selectiv)

| Fișier | Rol |
|--------|-----|
| `upcoming_news.json` | News pipeline |
| `pending_news_retry.json` | WAR MAP retry când mirror întârzie |
| `war_map_last_sent.txt`, `macro_report_last_sent.txt` | Dedup săptămânal |
| `sniper_alerted.json` | Dedup VOLATILITY RADAR (calendar monitor) |
| `last_auto_scan.json`, `auto_scan_in_progress.lock` | Auto scanner |
| `last_cb_rates_refresh.json`, `cb_rates_cache.json` | Macro rates |
| `sent_reminders.json` | News reminder engine |
| `telegram_execute_now_blocked.json` (+ `.lock`) | Gate Telegram execute |
| `tg_last_update_id.json` | Offset polling command center |
| `daily_state.json`, `daily_rejections.json` | Risk / zilnic |
| `trades.db`, `trading_system.db` | Persistență sync |
| `ff_mirror_cache/` | Cache mirror FF (news_fetcher) |

**Exclus din audit:** `data/historical_cache/` (nu documentat aici).

### Lock-uri proces

`process_*.lock` la root (ex. `news_calendar_monitor`, radar, command center) — singleton daemons.

---

## 10. Diagramă simplificată

```mermaid
flowchart TB
  subgraph broker [cTrader]
    CBOT[8767 OHLC / 8010 price]
  end
  subgraph sched [Watchdog]
    WD[watchdog_monitor.py]
  end
  subgraph scan [D1 Scan]
    ASD[auto_scanner_daemon]
    DS[daily_scanner.py]
    SMC[smc_detector scan_* + D1 SM]
  end
  subgraph live [4H Live]
    RDR[multi_tf_radar.py]
    H4[h4_engine.py]
  end
  subgraph exec [Execution]
    EX[setup_executor_monitor]
    SIG[signals.json]
  end
  subgraph news [News]
    NF[news_fetcher]
    UN[data/upcoming_news.json]
    NCM[news_calendar_monitor]
  end
  subgraph tg [Telegram]
    TCC[telegram_command_center]
    TN[telegram_notifier]
  end
  CBOT --> DS
  CBOT --> RDR
  CBOT --> EX
  WD --> ASD & DS & RDR & EX & TCC & NCM
  DS --> MS[(monitoring_setups.json)]
  RDR --> MS
  H4 --> RDR
  EX --> MS
  EX --> SIG
  NF --> UN
  NCM --> UN
  DS --> TN
  RDR --> TN
  TCC --> MS
```

---

## 10. Teste & scripturi ne-production

- `tests/` — pytest (SMC, radar, news, 4H).  
- `scripts/audit_*.py`, `scripts/verify_*.py` — one-off ops.  
- `ctrader_official/` — SDK Open API (nu e fluxul HTTP 8767).

**Referințe doc active:** vezi `docs/REPO_AUDIT.md` (lista păstrare vs arhivă).