# ROOT AUDIT — Clasificare fișiere (strict read-only)

**Proiect:** `trading-ai-agent apollo`  
**Domeniu:** doar fișiere **direct în root** (`maxdepth 1`) — **fără** `smc_detector/`, `data/` (inclusiv **`data/historical_cache/`** neaccesat), `tests/`, `docs/`, `archive/`  
**Data audit:** 2026-12-22  
**Metodă:** inventar `find . -maxdepth 1 -type f` (404 fișiere), `rg` cross-referințe față de `watchdog_monitor.py`, `daily_scanner.py`, `multi_tf_radar.py`, `setup_executor_monitor.py`, plus `*.sh` / `*.ps1` / `*.bat` / `*.plist` din root.

**Legendă scripturi one-off:**  
- **SIGUR** — niciun import/apel în cele 4 hub-uri Python live și nici în scripturi VPS/cron din root (doar auto-referințe sau `organize_project.py`).  
- **DE VERIFICAT** — menționat în `.sh`/`.ps1`/`.plist`, importat de modul live, sau operare manuală documentată.

---

## Rezumat numeric

| Extensie / tip | Nr. | Destinație predominantă |
|----------------|-----|-------------------------|
| `.md` | 179 | ~17 referință root + ~30 ops/cTrader + **~132** → `archive/root_docs_2026/` |
| `.py` | 98 | **~45** live + dependențe + **~53** → `archive/legacy_scripts/` |
| `.log` | 39 | `archive/backtest_and_logs/` (păstrează doar symlink/redirecționare activă spre `logs/` dacă există) |
| `.json` | 30 | mix: hub live vs backup/backtest → vezi §3 |
| `.sh` / `.ps1` / `.bat` | 22 | mix live deploy vs legacy → vezi §1 și §4 |
| `.plist` | 6 | `archive/misc_legacy/` dacă Mac nu mai e host principal (**DE VERIFICAT**) |
| `.cs` | 6 | **LIVE referință cBot** (nu compilare din root Python) |
| `.html` | 7 | prezentare / dashboard static → §3 |
| lock / pid / altele | 16 | runtime local — nu arhiva în timpul rulării |

---

## 1. LIVE / PRODUCȚIE (NU ATINGE)

### 1.1 Procese watchdog (sursă: `watchdog_monitor.py`)

| Script | Rol | Cine îl pornește |
|--------|-----|------------------|
| `setup_executor_monitor.py` | Executor + validare setup-uri | Watchdog; `clean_restart_windows.ps1`, `start_all_monitors.*`, `CLEAN_RESTART.sh` |
| `position_monitor.py` | Poziții / ML hook | Watchdog; same |
| `telegram_command_center.py` | Bot Telegram | Watchdog; same |
| `ctrader_sync_daemon.py` | Sync broker | Watchdog; same |
| `news_calendar_monitor.py` | Calendar / WAR MAP / macro | Watchdog; `setup_news_monitors.sh` |
| `news_reminder_engine.py` | Reminder-uri știri | Watchdog; `clean_restart_windows.ps1` |
| `auto_scanner_daemon.py` | Scan programat + refresh rates | Watchdog; `clean_restart_windows.ps1` |
| `dashboard_server.py` | Dashboard HTTP | Watchdog |
| `multi_tf_radar.py` | Radar 4H/1H `--watch --interval 30` | Watchdog |
| `watchdog_monitor.py` | Supervisor 9 procese | Manual / `vps_deploy_windows.ps1`, `start_all_monitors.bat` |

**Spawn zilnic (nu în lista de 9, dar live):** `news_fetcher.py` — `watchdog_monitor.py` ~05:00 UTC → `data/upcoming_news.json`.

**D1 / dimineață (cron Mac / manual VPS):** `daily_scanner.py` — `run_morning_scan.sh`, `run_morning_scan_unified.sh`, `com.forexgod.morningscan.plist`.

### 1.2 Lanț de import (module root `.py` — nu sunt procese separate)

| Modul | Consumat de |
|-------|-------------|
| `ctrader_executor.py` | `setup_executor_monitor.py` → scrie `signals.json` (path cBot) |
| `unified_risk_manager.py` | `ctrader_executor.py`; citește `SUPER_CONFIG.json` |
| `ctrader_cbot_client.py` | `daily_scanner.py` |
| `daily_scanner.CTraderDataProvider` | `setup_executor_monitor.py` |
| `telegram_notifier.py` | `daily_scanner.py`, `setup_executor_monitor.py`, `multi_tf_radar.py` (indirect) |
| `telegram_command_format.py`, `telegram_alert_dedup.py` | `telegram_command_center.py`, `telegram_notifier.py`, `multi_tf_radar.py` |
| `signal_cache.py` | `setup_executor_monitor.py` |
| `news_calendar_utils.py` | `setup_executor_monitor.py`, `news_calendar_monitor.py`, teste |
| `macro_rates.py` | `news_calendar_monitor.py`, `telegram_command_center.py`, `auto_scanner_daemon.py` |
| `ff_calendar_scraper.py` | `news_fetcher.py` |
| `monitoring_json_io.py` | `multi_tf_radar.py`, `setup_executor_monitor.py` |
| `pip_utils.py`, `poi_utils.py`, `radar_gates.py` | `daily_scanner.py`, `multi_tf_radar.py`, `smc_detector/*`, `telegram_notifier.py` |
| `strategy_optimizer.py` | `daily_scanner.py` |
| `ai_probability_analyzer.py` | `daily_scanner.py` |
| `chart_generator.py` | `telegram_notifier.py`, `send_morning_scan_report.py` |
| `broker_data_freshness.py` | `ctrader_sync_daemon.py` |
| `trade_manager.py` | `auto_scanner_daemon.py`, `unified_risk_manager.py` |
| `dashboard_time_utils.py` | `dashboard_server.py` |
| `monitoring_radar.py` | `telegram_notifier.py` (carduri / context radar) |
| `trigger_ml_update.py` | `position_monitor.py` |
| `sitecustomize.py` + `console_utils.py` | Python startup (pretty traceback) |
| `migrate_to_sqlite.py` | doar ca **funcție** din `ctrader_sync_daemon.py` (fișierul poate rămâne, dar nu e one-off) |

**Notă:** `risk_manager.py` / `money_manager.py` — **fără** `import` în cod live; comentarii V48 indică `unified_risk_manager`. Tratați ca **legacy** (§4), nu ca runtime.

### 1.3 JSON / stare / configurare (root)

| Fișier | Rol |
|--------|-----|
| `monitoring_setups.json` | Hub D1 → radar → executor (`multi_tf_radar.py`, `daily_scanner.py`, `setup_executor_monitor.py`) |
| `SUPER_CONFIG.json` | Risk + limite (`unified_risk_manager.py`, cBot) |
| `pairs_config.json`, `learned_rules.json` | `daily_scanner.py` |
| `trading_config.json` | Config trading (legacy partial; verificat în mai multe module) |
| `economic_calendar.json` | Calendar economic local |
| `execution_report.json`, `active_positions.json`, `account_info.json`, `account_report.json` | Rapoarte / stare execuție |
| `trade_history.json`, `trade_closures.json`, `trade_confirmations.json` | Istoric / handshake |
| `ctrader_pair_availability.json` | Disponibilitate simboluri |
| `processed_signals_cache.json`, `.executed_setups.json`, `.seen_positions.json`, `.seen_confirmations.json`, `.last_trade_check.json` | Dedup / cache runtime |
| `last_ml_update.json` | ML / position monitor |
| `pyrightconfig.json` | Dev typing (safe în root) |

**Lock runtime (nu muta la rulare):** `process_*.lock`, `signals.json.lock`.

**Backups JSON (candidați arhivă, nu runtime):** `monitoring_setups_backup_*.json` → §3.

### 1.4 Mediu, dependențe, securitate

| Fișier | Rol |
|--------|-----|
| `.env`, `.env.example` | Credențiale Telegram / cTrader |
| `requirements.txt` | `vps_deploy_windows.ps1`, venv |
| `.gitignore` | Git |

### 1.5 Scripturi shell / PowerShell — producție

| Fișier | Apeluri `.py` relevante |
|--------|-------------------------|
| `vps_deploy_windows.ps1` | setup FS + `watchdog_monitor.py` |
| `clean_restart_windows.ps1` | watchdog + 6 procese (inclusiv `auto_scanner_daemon.py`) |
| `kill_all_monitors.ps1` | stop procese (fără listă fixă în header — verifică conținut la deploy) |
| `start_all_monitors.bat` / `start_all_monitors.sh` | sync, position, executor, telegram, news×2, watchdog |
| `CLEAN_RESTART.sh` | executor, position, telegram, watchdog (subset macOS) |
| `run_morning_scan.sh` | `daily_scanner.py` → `send_morning_scan_report.py` |
| `run_morning_scan_unified.sh` | `daily_scanner.py` |

### 1.6 cTrader — surse C# (referință deploy cBot)

`PythonSignalExecutor.cs`, `PythonSignalExecutor_VPS.cs`, `MarketDataProvider.cs`, `TradeHistorySyncer.cs`, `EconomicCalendarBot.cs`, `EconomicCalendarHTTP.cs` — **NU ATINGE**; aliniere cu `PYTHON_SIGNAL_EXECUTOR_GUIDE.md` / VPS.

### 1.7 Markdown — referință operațională (păstrează în root)

Fișiere **non-audit** necesare owner / VPS:

- `README_PRODUCTION.md`, `SYSTEM_MAP.md`
- `VPS_DEPLOYMENT_GUIDE.md`, `WINDOWS_VPS_DEPLOYMENT_GUIDE.md`, `DEPLOY_CHECKLIST.md`
- `DOCUMENTATION.md`, `GHID_PENTRU_OWNER.md`
- `MORNING_SCAN_SETUP.md`, `MORNING_SCANNER_README.md`
- `NEWS_CALENDAR_SETUP.md`, `NEWS_ALERT_SYSTEM_GUIDE.md`
- `FIX_TELEGRAM_NOTIFICATIONS.md`
- `PYTHON_SIGNAL_EXECUTOR_GUIDE.md`, `TELEGRAM_BOT_COMMANDS_GUIDE.md`
- `UNIFIED_RISK_MANAGEMENT_GUIDE.md`, `ML_OPTIMIZER_GUIDE.md`, `MULTI_TF_RADAR_GUIDE.md`

**Recomandat păstrare root (setup cTrader / restart, nu audit punctual):**  
`CTRADER_API_SETUP.md`, `CTRADER_CBOT_SETUP.md`, `CTRADER_CALENDAR_BOT_SETUP.md`, `ECONOMIC_CALENDAR_BOT_SETUP.md`, `LIVE_CTRADER_SETUP.md`, `SYSTEM_RESTART_GUIDE.md`, `IMPORTANT_README.md`, `TWO_WAY_HANDSHAKE_PROTOCOL.md`, `CHART_ANNOTATIONS_GUIDE.md`, `BULLETPROOF_FAILSAFE_DOCUMENTATION.md`.

**Arhitectură actuală:** preferă `docs/ARCHITECTURE_OVERVIEW.md` — `DATA_FLOW_ARCHITECTURE.md` din root e candidat arhivă.

---

## 2. CANDIDAȚI ARHIVARE — DOCS & RAPOARTE → `archive/root_docs_2026/`

**Pattern:** `AUDIT_*`, `GEMINI_*`, `BACKTEST_*`, `*_RAPORT_*`, `*_FIX_REPORT*`, `CHANGELOG_*` (root), `STATE_OF_THE_MATRIX_*`, `FORENSIC_*`, `V*_…_AUDIT*`, handoff-uri vechi, roadmap-uri sesiune.

**Excluderi** față de listă automată (§1.7): nu muta ghidurile de producție enumerate acolo.

### Listă completă (132 fișiere) — mutare recomandată

```
AI_MODULE_FIX_REPORT.md
AI_STRATEGY_ANALYSIS_REPORT.md
AI_STRATEGY_DOCUMENTATION.md
APOLLO_V37_RATES_BTCUSD_AUDIT.md
ARCHITECTURE_AUDIT_FOR_GEMINI.md
ARCHITECTURE_AUDIT_FULL_REPORT.md
ARCHITECTURE_AUDIT_V11_REPORT.md
ATR_PROMINENCE_FILTER_IMPLEMENTATION.md
AUDIT_ARCHITECTURAL_V42_1.md
AUDIT_ARHITECTURAL_COMPLET_V10.5.md
AUDIT_ARHITECTURAL_V30.md
AUDIT_AUTOMATIZARE_2026-06-05.md
AUDIT_BODY_CLOSE_4H1H.md
AUDIT_CODE_DIAGNOSTIC_REPORT.md
AUDIT_COD_MORT_V37.md
AUDIT_DAILY_CHOCH_HIERARCHY.md
AUDIT_EXECUTION_FLOW_V19.md
AUDIT_EXECUTION_LOGIC.md
AUDIT_FINAL_100_PERCENT.md
AUDIT_FULL_PROJECT.md
AUDIT_MISSED_SETUPS_V15.md
AUDIT_MORNING_SCAN_2026-05-22.md
AUDIT_MULTI_TF_RADAR_2026-05-18.md
AUDIT_POI_D1_CHART_REVIEW.md
AUDIT_RAPORT_EXECUTIE_CRITICAL.md
AUDIT_REPORT_SENIOR_QUANT_2025.md
AUDIT_REVERSAL_VS_CONTINUATION.md
AUDIT_SETUP_KILLER_V24.7.md
AUDIT_SETUP_SCARCITY_2026-06-04.md
AUDIT_SMC_DETECTOR_SETUP_RATE.md
AUDIT_SMC_DETECTOR_V36_2026-06-08.md
AUDIT_V16_FLUX_COMPLET.md
AUDIT_V16_RADAR_EXECUTOR_COMPLET.md
AUDIT_V37_14_ALL_CONTINUATION_LOCK.md
AUDIT_V42_6_D1_PULLBACK_BYPASS.md
AUDIT_V44_1_SANITY_CHECK.md
BACKTEST_1YEAR_SCALE_IN_RESULTS.md
BACKTEST_RAPORT_1AN_COMPLET.md
BACKTEST_V3.3_COMPARISON.md
BRANDING_DOUBLE_STAMP_FIX.md
BTCUSD_DIAGNOSTIC_REPORT.md
BTCUSD_ELITE_SCAN_REPORT.md
BTCUSD_FIX_SUMMARY.md
BUG_REPORT_MONITORING_SETUPS_DISPARITIE.md
CHANGELOG_SESSION_2026-04-08.md
CHANGELOG_V37.0.md
CHANGELOG_V4.md
CHOCH_DETECTION_ERROR_REPORT.md
COMMAND_CENTER_AUDIT_2026-05-07.md
COMPREHENSIVE_AUDIT_REPORT_2025-01-30.md
COUNTER_TREND_BUG_ANALYSIS.md
COUNTER_TREND_FIX_COMPLETE.md
CTRADER_API_ANALYSIS.md
CTRADER_EXECUTOR_AUDIT.md
DAILY_DATA_AUDIT_FOR_GEMINI.md
DAILY_REPORT_SETUP_COMPLETE.md
DAILY_SUMMARY_TYPEERROR_FIX.md
DATA_FLOW_ARCHITECTURE.md
DATA_PROVIDERS_COMPARISON.md
DEPLOYMENT_GUIDE_V2.md
DIAGNOSTIC_RUPTURA_MATRIX_V22.md
EDITARI_V16.4_V16.5_COMPLET.md
ENTRY_CONDITIONS_EXPLAINED.md
EXECUTION_FAIL_AUDIT.md
EXECUTION_LOGIC_AUDIT_FINAL.md
EXECUTION_RADAR_DOCUMENTATION.md
EXECUTION_RADAR_QUICK_REFERENCE.md
EXECUTION_SYNC_AUDIT.md
EXECUTION_SYNC_QUICK_REF.md
FIBONACCI_AUDIT_REPORT.md
FINAL_EXECUTION_AUDIT.md
FINAL_VPS_VERIFICATION.md
FIX_CTRADER_ACCOUNT.md
FORENSIC_AUDIT_REVERSAL_CONTINUITY.md
FORENSIC_REPORT_DISAPPEARING_SETUPS.md
FULL_SYSTEM_STRATEGIC_AUDIT.md
GEMINI_AUDIT_PACKAGE.md
GEMINI_BRIEFING_V24.9.md
GEMINI_CONSULT_V12_BUG.md
GEMINI_HANDOFF_DOCUMENT.md
GEMINI_HANDOFF_V8.2_DOWNGRADE_FIX.md
GEMINI_HANDOFF_VPS_MIGRATION_APR15.md
GEMINI_PROMPT_BRIEF_V42_JSON_LIVE_AUTHORITY.md
GHOST_NOTIFICATIONS_FIX.md
GIT_PRE_FLIGHT_CHECK.md
GLITCH_IN_MATRIX_COMPLETE_AUDIT.md
HTML_DAILY_REPORT_GUIDE.md
KEEP_MAC_ALIVE.md
LOT_SIZE_SEPARATOR_REPAIR.md
MONITORING_ANALYSIS_REPORT.md
MONITORING_ENGINE_TECHNICAL_AUDIT.md
MONITORING_FINAL_REPORT.md
MONITORING_SETUPS_AUDIT_V40_2.md
MULTI_TIMEFRAME_STRATEGY.md
NEWS_FILTER_FIX_REPORT.md
PERFECTION_ROADMAP_V43.md
PERFORMANCE_COHERENCE_AUDIT_V24.7.md
PREMIUM_DISCOUNT_FILTER_V8.0.md
PROFESSIONAL_BRANDING_COMPLETE.md
RADAR_AUDIT_COLONEL.md
RAPORT_AUDIT_LOGICA_SMC.md
REVERSAL_AUDIT_V10.3.md
RISK_AND_PLACEMENT_AUDIT.md
SCANNER_ARCHITECTURE_DEEP_DIVE.md
SCANNER_LOGIC_AUDIT_REPORT.md
SCAN_RESULTS_V2.1.md
SELF_LEARNING_ARCHITECTURE.md
SESSION_FIXES_MAY2026.md
SETUP_COMPACT_REPORT.md
SIGNAL_DISPATCH_AUDIT.md
SISTEM_COMPLET_V17.md
SL_FIX_IMPLEMENTATION_REPORT.md
SMC_DETECTOR_AUDIT_REPORT.md
SPEED_OPTIMIZATION_REPORT.md
STATE_OF_THE_MATRIX_V37.md
STRATEGY_AUDIT_REPORT.md
SYSTEM_CONTEXT_MEMORY_V42_4.md
SYSTEM_SYNC_REPORT.md
TECHNICAL_AUDIT_V11.md
TELEGRAM_COMMANDS_FIX_REPORT.md
TELEGRAM_COMPACT_FORMAT_v4.md
TELEGRAM_HTML_FIXES.md
TF_RADAR_BUGS_REPORT.md
TOATE_EDITURILE_V16.4_V16.5.md
UPGRADE_PLAN_V3.3_HYBRID_ENTRY.md
V10.2_STRATEGY_AUDIT_REPORT.md
V10_GLITCH_IN_MATRIX_RELEASE.md
V19_13_STRUCTURAL_BUGS_REPORT.md
V3.2_PULLBACK_PLAN.md
V3.2_PULLBACK_STRATEGY.md
V3.3_SYNC_STATUS.md
V3.4_DEPLOYMENT_SUMMARY.md
V3.5_EXECUTIVE_SUMMARY.md
V3.5_ORDER_BLOCKS_DEPLOYMENT.md
V3.5_QUICK_REFERENCE.md
V38_MACRO_RATES_CHANGELOG.md
V4_SMC_LEVEL_UP_README.md
V4_SYNC_IMPLEMENTATION_SUMMARY.md
V5.6_BULLETPROOF_FIX_REPORT.md
V6.1_SYSTEM_UPGRADE_REPORT.md
V8_1_PREMIUM_DISCOUNT_OVERLAP.md
V8_2_PHASE_1_COMPLETE.md
V8_INTEGRATION_COMPLETE.md
V8_NO_MATH_BYPASS.md
V9.1_CSHARP_BULLETPROOF_SYNC.md
V9.2_BROKER_NATIVE_VOLUME_FIX.md
V9.3_DOUBLE_TYPE_FIX.md
VPS_READINESS_AUDIT.md
WAR_AUDIT_V11.2_RAPORT_COMPLET.md
WORKSPACE_CLEANUP_AUDIT.md
XAUUSD_DAILY_BIAS_AUDIT.md
get_existing_credentials.md
```

*(Dacă doriți root minimal, mutați și ghidurile marcate „Recomandat păstrare” doar după ce linkurile din `README_PRODUCTION.md` / `VPS_*` pointează spre `docs/`.)*

---

## 3. CANDIDAȚI ARHIVARE — LOG-URI, BACKTEST & MISC

### 3.1 → `archive/backtest_and_logs/`

**Log-uri root (39):** toate `*.log` din root, inclusiv `backtest_*.log`, `monitor_*.log`, `setup_monitor*.log`, `audit_poi_*.log`, `daily_scan_*.log`, `xauusd_*.log`, etc.  
**Practică recomandată:** redirecționare viitoare doar în `logs/`; root logs = artefacte vechi.

**Backtest / diagnostic JSON:**

| Fișier | Notă |
|--------|------|
| `backtest_results_v3_vs_v21.json` | rezultat backtest |
| `btcusd_diagnostic_data.json`, `btcusd_elite_scan_results.json` | diagnostic one-off |
| `signal_test_full.json`, `signal_test_med.json`, `signal_test_safe.json` | fixture test manual |
| `monitoring_setups_backup_20260320_180440.json` (+ 2 backup-uri) | snapshot; păstrați cel mai recent separat dacă e nevoie rollback |
| `economic_calendar.json.bak` | backup |

**Arhivă comprimată:** `ctrader_sync.2026-03-17_17-52-04_283512.log.zip`

### 3.2 → `archive/misc_legacy/`

| Fișier | Notă |
|--------|------|
| `BLACKROCK_BLUEPRINT.html`, `FOREXGOD_INSTITUTIONAL_MANUAL.html`, `SYSTEM_BLUEPRINT.html`, `USDJPY_EXECUTION_AUDIT_2026-02-10.html` | prezentări |
| `dashboard_live.html`, `dashboard_pro.html`, `index.html` | HTML static (dashboard live = `dashboard_server.py`) |
| `com.forexgod.*.plist` (6) | launchd Mac — **DE VERIFICAT** dacă Mac încă rulează matrix |
| `.DS_Store` | junk macOS |
| `trades.db` (root) | **DE VERIFICAT** — `telegram_command_center.py` folosește `data/trades.db`; root poate fi copie veche |
| `processed_signals.txt` | export manual / legacy |

### 3.3 Rămân în root (runtime / ops)

- `*.pid` — `.http_server.pid`, `.position_monitor.pid`
- Fișiere din §1.3 (hub JSON), minus backup-urile din §3.1

---

## 4. CANDIDAȚI ARHIVARE — SCRIPTURI `.py` ONE-OFF → `archive/legacy_scripts/`

### 4.1 SIGUR de mutat (fără referință în hub live + fără `.sh`/`.ps1`/plist root, excl. auto-referințe)

| Script | Rol presupus |
|--------|----------------|
| `ai_validator.py` | validare AI experimental |
| `audit_daily_strategy.py` | audit one-off |
| `audit_fibonacci_rejections.py` | audit |
| `audit_scanner_eurjpy.py` | audit |
| `audit_smc_core.py` | audit |
| `backtest_1year.py` | backtest |
| `btc_market_order.py` | execuție manuală BTC |
| `daily_report_sender.py` | orphan (fără referințe repo) |
| `debug_choch_v26.py` | debug |
| `fetch_live_calendar.py` | calendar manual |
| `fix_inverted_setups.py` | repair one-off |
| `generate_account_report.py` | raport |
| `live_ctrader_report.py` | raport |
| `money_manager.py` | înlocuit de `unified_risk_manager.py` |
| `organize_project.py` | meta-script reorganizare |
| `path_finder.py` | utilitar path |
| `recover_rejected_trades.py`, `recover_specific_trades.py` | recovery manual |
| `refresh_ctrader_token.py` | OAuth manual |
| `risk_manager.py` | legacy (zero `import` în `.py`) |
| `scan_all_pairs.py` | scan ad-hoc |
| `send_account_stats.py`, `send_tp_report_today.py` | Telegram one-off |
| `start_execution.py`, `stop_execution.py` | vechi entry execution |
| `start_telegram_bot.py` | wrapper vechi bot |
| `view_trades.py`, `watch_live_updates.py` | CLI vizualizare |
| `ai_validator.py` | (duplicat categorie) |
| `matrix_audit.py` | orchestrator audit (apelează alte audit_*) |
| `audit_monitor.py` | folosit doar de `matrix_audit.py` |
| `audit_monitoring_setups.py` | idem |
| `check_patterns.py`, `check_setup_staleness.py`, `check_setup_status.py` | verificări ad-hoc |
| `notification_manager.py` | lanț vechi BTC alert |
| `oauth_flow_complete.py` | setup OAuth |
| `setup_telegram.py` | setup inițial |
| `spatiotemporal_analyzer.py` | analiză legacy |
| `verify_sync.py` | verificare sync (apelat de `check_monitor.py` doar) |
| `check_monitor.py` | utilitar sync |

### 4.2 DE VERIFICAT (shell / plist / modul live / cron)

| Script | Motiv |
|--------|--------|
| `add_monthly_events.py` | legat `update_calendar.py`; operare calendar — verifică runbook |
| `add_monthly_events.py` ← `news_calendar_monitor.py` | mențiune / flux calendar |
| `btcusd_elite_scan.py` | `send_btcusd_scan_alert.py` |
| `send_btcusd_scan_alert.py` | lanț manual BTC |
| `send_morning_scan_report.py` | **`run_morning_scan.sh`** |
| `cleanup_monitoring_setups.py` | CLI mentenanță; nume similar metodei interne executor (nu importă fișierul) |
| `db_backup.py` | **`com.forexgod.dbbackup.plist`**, `telegram_backup_menu.sh`, `maintenance_cleaner.py` |
| `maintenance_cleaner.py` | apelat din `db_backup.py` |
| `matrix_web_server.py` | server web alternativ / docs vechi |
| `monitor_status.py` | **`start_matrix.sh`** |
| `morning_scheduler.py` | `path_finder.py` / cron vechi |
| `realtime_monitor.py` | **`start_matrix.sh`**, `start_system.sh`, `full_system_audit.sh` — **scoas din watchdog V4.1** |
| `signal_confirmation_monitor.py` | **`start_matrix.sh`** (logging post-V37) |
| `reset_matrix.py` | import / flux în `auto_scanner_daemon.py` — **nu muta fără citire cap-coadă** |
| `resend_active_setups.py` | folosit în reorganizări; verifică proceduri manuale |
| `sync_positions.py` | `ctrader_account_stats.py` |
| `ctrader_account_stats.py` | utilitar cont |
| `system_health_check.py` | **`healthcheck.sh`**, `organize_project.py` |
| `telegram_bot_handler.py` | `start_telegram_bot.py` |
| `trade_monitor.py` | `full_system_audit.sh`, `cleanup_system.sh`, `health_check.sh` |
| `update_calendar.py` | pereche cu `fetch_live_calendar.py` / `add_monthly_events.py` |
| `view_dashboard_status.py` | `organize_project.py` |
| `trigger_ml_update.py` | **`position_monitor.py`** — **LIVE helper**, nu one-off |

**Reclasificare explicită:** `trigger_ml_update.py` = **LIVE** (§1.2), nu arhivă.

### 4.3 Scripturi shell root — legacy / conflict cu watchdog

| Script | Status | Notă |
|--------|--------|------|
| `start_matrix.sh` | **DE VERIFICAT** | pornește `realtime_monitor.py`, `signal_confirmation_monitor.py`, `monitor_status.py` — **nu** reflectă cei 9 din watchdog |
| `start_system.sh` | **LEGACY** | `setup_monitor.py` inexistent; `com.forexgod.glitch.plist` |
| `setup_news_monitors.sh` | **DE VERIFICAT** | referință `weekly_news_report.py` **șters** din repo — script rupt |
| `full_system_audit.sh`, `health_check.sh`, `healthcheck.sh` | ops | menționează `trade_monitor.py`, `realtime_monitor.py` |
| `cleanup_system.sh` | ops | mentenanță + referințe vechi |
| `configure_24_7.sh`, `install_launchd.sh` | Mac | plist install |
| `reset_matrix.sh` | **DE VERIFICAT** | pereche `reset_matrix.py` |
| `clear_signals.sh` | ops | curățare `signals.json` |
| `sync_trade_history.sh` | ops | istoric |
| `telegram_backup_menu.sh` | ops | `db_backup.py` |
| `start_public_dashboard.sh` | **DE VERIFICAT** | dashboard extern |

---

## 5. Divergențe cunoscute (pentru cleanup viitor, fără acțiune în acest audit)

1. **`start_matrix.sh` / `start_system.sh` / `com.forexgod.glitch.plist`** vs **`watchdog_monitor.py`** — liste diferite de procese.  
2. **`setup_news_monitors.sh`** → `weekly_news_report.py` lipsește.  
3. **Log-uri în root** vs **`logs/`** pe VPS (`vps_deploy_windows.ps1` creează `logs/`).  
4. **`trades.db`** root vs **`data/trades.db`** pentru Command Center.

---

## 6. Verificare rapidă post-arhivare (când veți muta)

```bash
# Procese așteptate pe VPS (watchdog)
rg "watchdog_monitor|multi_tf_radar|setup_executor_monitor" clean_restart_windows.ps1 vps_deploy_windows.ps1

# Morning scan
rg "daily_scanner|send_morning_scan" run_morning_scan.sh com.forexgod.morningscan.plist

# Fără importuri rupte (exemplu module cheie)
rg "from (pip_utils|monitoring_json_io|macro_rates)" --glob "*.py" -g "!archive/**"
```

---

*Audit generat read-only. Nicio mutare/ștergere nu a fost efectuată în repo.*