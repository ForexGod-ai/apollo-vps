# Inspecție finală — `.py` rămase în root (post-arhivare)

**Proiect:** `trading-ai-agent apollo`  
**Data:** 2026-12-22  
**Mod:** strict read-only (document de raport; fără mutări)  
**Referință stack live:** `docs/ARCHITECTURE_OVERVIEW.md` §1–§7  
**Context:** după arhivarea root conform `docs/ROOT_AUDIT.md` (`archive/root_docs_2026/`, `legacy_scripts/`, etc.)

**Metodă:** `find . -maxdepth 1 -name '*.py'` + `rg` pentru referințe în `*.py`, `*.sh`, `*.ps1`, `*.bat`, `*.plist` (excl. `archive/**`). Nu s-a accesat `data/historical_cache/`.

---

## 1. Inventar root

| Metrică | Valoare |
|---------|---------|
| Total `*.py` în root | **58** |
| Enumerate explicit în ARCHITECTURE §1–§7 | **24** |
| În root, dar **nu** în §1–§7 (subiectul acestui audit) | **34** |

---

## 2. Stack documentat în ARCHITECTURE §1–§7 (excluse din tabelul de mai jos)

Aceste module sunt considerate **în scope producție** conform documentului de arhitectură:

| Zonă | Module root |
|------|-------------|
| §1 Watchdog / procese | `watchdog_monitor.py`, `setup_executor_monitor.py`, `position_monitor.py`, `telegram_command_center.py`, `ctrader_sync_daemon.py`, `news_calendar_monitor.py`, `news_reminder_engine.py`, `auto_scanner_daemon.py`, `dashboard_server.py`, `multi_tf_radar.py` |
| §1 / §3 Scan | `daily_scanner.py`, `news_fetcher.py` |
| §2 Broker | `ctrader_cbot_client.py` |
| §3 D1 pipeline | `monitoring_json_io.py`, `telegram_notifier.py`, `strategy_optimizer.py`, `ai_probability_analyzer.py` |
| §4 Radar 4H | `radar_gates.py`, `telegram_alert_dedup.py` |
| §5 Execuție | `news_calendar_utils.py`, `unified_risk_manager.py` |
| §6 Știri | `ff_calendar_scraper.py`, `macro_rates.py` |
| §7 Telegram | `telegram_bot_handler.py` |

**Notă §7:** `start_telegram_bot.py` este menționat în ARCHITECTURE ca cale alternativă, dar fișierul a fost mutat în `archive/legacy_scripts/` — nu mai există în root.

---

## 3. Tabel principal — root `.py` **în afara** listei §1–§7

| # | Fișier | Referințe (`.py` / `.sh` / `.ps1` / `.plist`, fără `archive/`) | Verdict |
|---|--------|------------------------------------------------------------------|---------|
| 1 | `add_monthly_events.py` | `news_calendar_monitor.py` (log + mesaj „Run: python3 add_monthly_events.py”); `update_calendar.py` | **NECESITĂ DECIZIE OWNER** |
| 2 | `broker_data_freshness.py` | `ctrader_sync_daemon.py`, `unified_risk_manager.py`, `trade_manager.py`, `tests/test_broker_data_freshness.py` | **PĂSTREAZĂ (folosit)** |
| 3 | `btcusd_elite_scan.py` | `send_btcusd_scan_alert.py` | **NECESITĂ DECIZIE OWNER** |
| 4 | `chart_generator.py` | `telegram_notifier.py`, `send_morning_scan_report.py` | **PĂSTREAZĂ (folosit)** |
| 5 | `cleanup_monitoring_setups.py` | Doar CLI propriu; `setup_executor_monitor.py` are metodă `_cleanup_monitoring_setups()` **fără** import al acestui fișier | **NECESITĂ DECIZIE OWNER** |
| 6 | `console_utils.py` | `sitecustomize.py` | **PĂSTREAZĂ (folosit)** |
| 7 | `ctrader_account_stats.py` | `sync_positions.py` (lanț intern) | **NECESITĂ DECIZIE OWNER** |
| 8 | `ctrader_executor.py` | `setup_executor_monitor.py`; + legacy `matrix_web_server.py`, `system_health_check.py`, `cleanup_system.sh` | **PĂSTREAZĂ (folosit)** |
| 9 | `dashboard_time_utils.py` | `dashboard_server.py`, `trade_manager.py` | **PĂSTREAZĂ (folosit)** |
| 10 | `db_backup.py` | `com.forexgod.dbbackup.plist`, `telegram_backup_menu.sh`; `maintenance_cleaner.py` | **NECESITĂ DECIZIE OWNER** |
| 11 | `maintenance_cleaner.py` | `db_backup.py` | **NECESITĂ DECIZIE OWNER** |
| 12 | `matrix_web_server.py` | Niciun import/apel activ; referințe moștenite în `monitor_status.py` / `realtime_monitor.py` | **SIGUR DE ARHIVAT (orphan)** |
| 13 | `migrate_to_sqlite.py` | `ctrader_sync_daemon.py` | **PĂSTREAZĂ (folosit)** |
| 14 | `monitor_status.py` | `start_matrix.sh`; import `matrix_web_server` | **NECESITĂ DECIZIE OWNER** |
| 15 | `monitoring_radar.py` | `telegram_notifier.py` | **PĂSTREAZĂ (folosit)** |
| 16 | `morning_scheduler.py` | Niciuna în cod/scripts (doar `MORNING_SCAN_SETUP.md` menționează manual) | **SIGUR DE ARHIVAT (orphan)** * |
| 17 | `pip_utils.py` | `daily_scanner.py`, `multi_tf_radar.py`, `setup_executor_monitor.py`, `telegram_notifier.py`, `smc_detector/scan_entry.py`, … | **PĂSTREAZĂ (folosit)** |
| 18 | `poi_utils.py` | `daily_scanner.py`, `multi_tf_radar.py`, teste | **PĂSTREAZĂ (folosit)** |
| 19 | `realtime_monitor.py` | `start_matrix.sh`, `start_system.sh`, `full_system_audit.sh`, `cleanup_system.sh`, `health_check.sh`; `watchdog_monitor.py` doar comentariu „REMOVED” | **NECESITĂ DECIZIE OWNER** |
| 20 | `resend_active_setups.py` | Niciuna în cod/scripts live | **SIGUR DE ARHIVAT (orphan)** |
| 21 | `reset_matrix.py` | Docstring `auto_scanner_daemon.py`; **nu** este spawn-uit; `reset_matrix.sh` nu îl apelează | **NECESITĂ DECIZIE OWNER** |
| 22 | `send_btcusd_scan_alert.py` | Fără shell; `from notification_manager` → modul în `archive/legacy_scripts/` | **SIGUR DE ARHIVAT (orphan)** ** |
| 23 | `send_morning_scan_report.py` | `run_morning_scan.sh` | **PĂSTREAZĂ (folosit)** |
| 24 | `signal_cache.py` | `setup_executor_monitor.py` | **PĂSTREAZĂ (folosit)** |
| 25 | `signal_confirmation_monitor.py` | `start_matrix.sh`, `monitor_status.py` | **NECESITĂ DECIZIE OWNER** |
| 26 | `sitecustomize.py` | Încărcat automat de Python; import `console_utils` | **PĂSTREAZĂ (folosit)** |
| 27 | `sync_positions.py` | Doar `ctrader_account_stats.py` | **NECESITĂ DECIZIE OWNER** |
| 28 | `system_health_check.py` | `healthcheck.sh` | **NECESITĂ DECIZIE OWNER** |
| 29 | `telegram_command_format.py` | `telegram_command_center.py`, `telegram_notifier.py`, scripturi/teste | **PĂSTREAZĂ (folosit)** |
| 30 | `trade_manager.py` | `auto_scanner_daemon.py`, `unified_risk_manager.py`, `telegram_command_center.py` | **PĂSTREAZĂ (folosit)** |
| 31 | `trade_monitor.py` | `full_system_audit.sh`, `cleanup_system.sh`, `health_check.sh` | **NECESITĂ DECIZIE OWNER** |
| 32 | `trigger_ml_update.py` | `position_monitor.py` | **PĂSTREAZĂ (folosit)** |
| 33 | `update_calendar.py` | `add_monthly_events.py` | **NECESITĂ DECIZIE OWNER** |
| 34 | `view_dashboard_status.py` | Niciuna în cod; menționat în `DEPLOY_CHECKLIST.md` | **SIGUR DE ARHIVAT (orphan)** *** |

\* Dacă Mac încă folosește `morning_scheduler.py` din runbook vechi → păstrează până la migrare completă la `auto_scanner_daemon` / `run_morning_scan.sh`.  
\*\* Lanț BTC rupt după arhivarea `notification_manager.py`; arhivare recomandată împreună cu `btcusd_elite_scan.py` sau refacere import.  
\*\*\* Opțional păstrat ca shortcut documentat în checklist.

### 3.1 Listă unică (34 fișiere)

```
add_monthly_events.py          broker_data_freshness.py       btcusd_elite_scan.py
chart_generator.py             cleanup_monitoring_setups.py   console_utils.py
ctrader_account_stats.py       ctrader_executor.py            dashboard_time_utils.py
db_backup.py                     maintenance_cleaner.py         matrix_web_server.py
migrate_to_sqlite.py           monitor_status.py              monitoring_radar.py
morning_scheduler.py           pip_utils.py                   poi_utils.py
realtime_monitor.py            resend_active_setups.py        reset_matrix.py
send_btcusd_scan_alert.py      send_morning_scan_report.py    signal_cache.py
signal_confirmation_monitor.py sitecustomize.py               sync_positions.py
system_health_check.py         telegram_command_format.py     trade_manager.py
trade_monitor.py               trigger_ml_update.py           update_calendar.py
view_dashboard_status.py
```

---

## 4. Rezumat verdict

| Verdict | Nr. | Fișiere (sumar) |
|---------|-----|----------------|
| **PĂSTREAZĂ (folosit)** | **15** | Dependențe directe ale producției deși lipsesc din §1–§7: `ctrader_executor`, `pip_utils`, `poi_utils`, `chart_generator`, `signal_cache`, `broker_data_freshness`, `trade_manager`, `trigger_ml_update`, `telegram_command_format`, `dashboard_time_utils`, `monitoring_radar`, `migrate_to_sqlite`, `sitecustomize`, `console_utils`, `send_morning_scan_report` |
| **NECESITĂ DECIZIE OWNER** | **14** | Ops / legacy shell: calendar (`add_monthly_events`, `update_calendar`), backup (`db_backup`, `maintenance_cleaner`), health (`system_health_check`, `trade_monitor`), startup legacy (`realtime_monitor`, `signal_confirmation_monitor`, `monitor_status`), manual (`reset_matrix`, `cleanup_monitoring_setups`), cont (`ctrader_account_stats`, `sync_positions`), BTC (`btcusd_elite_scan`) |
| **SIGUR DE ARHIVAT (orphan)** | **5** | `matrix_web_server.py`, `morning_scheduler.py`, `resend_active_setups.py`, `send_btcusd_scan_alert.py`, `view_dashboard_status.py` (ultimul opțional dacă păstrezi shortcut în checklist) |

---

## 5. Gap documentație (recomandare)

`ARCHITECTURE_OVERVIEW.md` §1–§7 ar include explicit module root pe care producția îi folosește deja:

- Execuție: `ctrader_executor.py`, `signal_cache.py`
- Shared SMC/math: `pip_utils.py`, `poi_utils.py`
- UI / rapoarte: `chart_generator.py`, `monitoring_radar.py`, `telegram_command_format.py`
- Infra: `broker_data_freshness.py`, `trade_manager.py`, `trigger_ml_update.py`, `dashboard_time_utils.py`, `migrate_to_sqlite.py`, `sitecustomize.py`, `console_utils.py`
- Morning (în afara watchdog): `send_morning_scan_report.py` + `run_morning_scan.sh`

---

## 6. Acțiuni sugerate (viitor, nu executate în acest audit)

1. **Valoare 4–5 orphan:** mutare în `archive/legacy_scripts/` (același pattern ca `ROOT_AUDIT.md`), după confirmare owner pentru `morning_scheduler` / `view_dashboard_status`.
2. **Legacy startup:** aliniere sau deprecare `start_matrix.sh`, `start_system.sh`, `com.forexgod.glitch.plist` față de `watchdog_monitor.py` + `clean_restart_windows.ps1`.
3. **BTC alert:** arhivare pereche `send_btcusd_scan_alert.py` + `btcusd_elite_scan.py` sau restaurare `notification_manager` din arhivă.
4. **Actualizare ARCHITECTURE:** secțiune „Module root suport” pentru a evita false-positive la următoarea inspecție.

---

## 7. Verificare rapidă (reproducere)

```bash
# Listă root .py
find . -maxdepth 1 -name '*.py' -type f | sort

# Referințe pentru un modul (exemplu)
rg "ctrader_executor" --glob '*.{py,sh,ps1,plist}' -g '!archive/**'
```

---

*Document generat din inspecția din sesiunea 2026-12-22. Niciun fișier din repo nu a fost modificat la crearea acestui raport.*