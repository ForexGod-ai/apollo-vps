# 🩻 Audit Static V40.2 — Persistență, Expirare și Tranziție Strategică

**Scope:** `monitoring_setups.json` — stări `MONITORING` și `WAITING_D1_PULLBACK`  
**Fișiere analizate:** `daily_scanner.py`, `smc_detector.py` (+ consumatori: `multi_tf_radar.py`, `setup_executor_monitor.py`, `telegram_command_center.py`)  
**Tip audit:** Static, fără modificări de cod  
**Data:** 2026-06-18  

---

## Rezumat executiv

| Întrebare | Verdict scurt |
|-----------|---------------|
| **1. Expirare TTL în daily_scanner?** | **NU** — scanner-ul refuză explicit ștergerea oarbă; expirarea e delegată altor procese |
| **2. Continuation → Reversal (aceeași direcție)?** | **ÎNGHEȚAT (zombie)** — SMART MERGE ignoră scanul nou dacă `direction` e identic |
| **3. Linii de reject/override?** | Concentrate în `save_monitoring_setups()` L945–1168 + invalidări V40/V40.1 L1012–1039 |

---

## ⏳ 1. Logica de expirare: când și cum expiră un setup?

### 1.1 Ce face `daily_scanner.py` la curățare?

**Răspuns direct: în `daily_scanner.py` NU există TTL, contor de bare D1, nici verificare „prețul n-a atins POI-ul de X zile”.**

Documentația funcției `save_monitoring_setups()` declară explicit politica:

```945:958:daily_scanner.py
def save_monitoring_setups(...):
    """[V33 SMART MERGE] ...
    V40.1: purge coercitiv BUY zombie când D1/W1 macro = BEARISH ...
    Un pullback pe Daily poate dura zile — stergerea oarba de dimineata este interzisa.
```

Setul de statusuri **păstrate intact** la fiecare scan de dimineață:

```966:975:daily_scanner.py
    _ACTIVE_STATUSES = {
        'WAITING_D1_PULLBACK', 'MONITORING', 'READY',
        'WAITING_4H_CHOCH', 'WAITING_1H_CHOCH', 'TRADE_OPEN'
    }
    _DEAD_STATUSES = {
        'INVALIDATED', 'EXPIRED_TIMEOUT', 'COMPLETED_WITHOUT_ENTRY',
        'EXPIRED', 'CLOSED', 'FAILED', 'CANCELLED'
    }
```

Setup-urile cu status terminal din `_DEAD_STATUSES` **nu sunt reîncărcate** din JSON (L997–1003). Tot ce e activ rămâne activ până la invalidare explicită sau purge pe criterii de bias (V40/V40.1).

**Singurele mecanisme de „curățare” din daily_scanner:**

| Mecanism | Locație | Condiție | Efect |
|----------|---------|----------|-------|
| V40 BIAS INVALIDATE | L1012–1039 | `stored direction ≠ D1 bias` | Elimină entry din `existing_active` |
| V40.1 W1 purge | L1030–1032 | `direction=buy` + `W1=BEARISH` | Elimină LONG zombie |
| V40 BIAS FLIP | L1070–1081 | Direcție nouă ≠ direcție veche | Șterge vechiul, permite intrarea celui nou |
| SAVE GUARD conflict | L1063–1068 | Poziție deschisă direcție opusă | Nu salvează setup nou |
| V40.1 SAVE GUARD | L1053–1061 | BUY sub W1/D1 bearish | Nu salvează setup nou |

**Niciunul** nu verifică vârsta setup-ului, distanța față de POI sau numărul de zile fără CHoCH H4.

### 1.2 Re-evaluarea „MONITORING” la scan

La începutul scanului, se citesc simbolurile cu status strict `MONITORING`:

```306:323:daily_scanner.py
monitoring_symbols = {s['symbol'] for s in existing_setups
                      if isinstance(s, dict) and s.get('status') == 'MONITORING'}
...
is_monitoring = symbol in monitoring_symbols
scan_reason = "Re-evaluating MONITORING" if is_monitoring else f"Priority {priority}"
```

**Observație critică:** simbolurile în `WAITING_D1_PULLBACK` **NU** intră în `monitoring_symbols`. Sunt re-scanate ca orice altă paritate (log „Priority N”), dar la salvare SMART MERGE le **păstrează nemodificate** dacă simbolul există deja pe disc (vezi secțiunea 2).

Re-evaluarea afectează doar:
- eticheta de log/Telegram (prefix `🔄 RE-EVALUAT` — L632–633),
- nu și conținutul JSON dacă simbolul e deja în `preserved_symbols`.

### 1.3 Ce spune `smc_detector.py` despre limite temporale?

**WAITING_D1_PULLBACK — fără deadline:**

```3961:3964:smc_detector.py
if not valid_h4_choch:
    print(f"⏳ [V25.0 WAITING_D1_PULLBACK] {symbol}: ... "
          f"(fără limită temporală — așteptăm alinierea)")
```

**BOS continuation — fără limită de vârstă pe D1:**

```4070:4079:smc_detector.py
# Motivul: BOS age > 100 bare ucidea trend-uri consacrate ...
continuity_validated = True  # V25.0: întotdeauna valid
...
print(f"✅ [V25.0 CONTINUITY] BOS vârstă: {bos_age} bare — acceptat fără limită")
```

**MONITORING** este o stare de așteptare (preț în afara POI, CHoCH H4 lipsă, RR informativ insuficient etc.) — detectorul o setează, dar **nu atașează TTL** la obiectul `TradeSetup`.

### 1.4 Unde există expirare (în afara daily_scanner)?

Expirarea nu e responsabilitatea scanner-ului zilnic, ci a **altor procese long-running**:

#### A) `multi_tf_radar.py` — `_apply_lifecycle_gates()` (L1816–1915)

| Poartă | Condiție | Status rezultat |
|--------|----------|-----------------|
| **Poarta 1** | LONG + close < `daily_swing_low` | `INVALIDATED` |
| **Poarta 1** | SHORT + close > `daily_swing_high` | `INVALIDATED` |
| **Poarta 2** | Preț atinge `daily_tp_price` fără `entry1_filled` | `COMPLETED_WITHOUT_ENTRY` |
| **Poarta 3** | ~~Timeout calendaristic~~ | **ELIMINAT definitiv (V35)** |

```1827:1889:multi_tf_radar.py
# V35: Poarta 3 (Timeout Calendaristic) ELIMINATA definitiv.
# Setup-urile in WAITING_D1_PULLBACK NU expira pe timp — numai structural.
```

Radar marchează `EXPIRED_TIMEOUT` în `_SKIP_STATUSES` (L2218), dar **nu mai produce** acest status — e moștenire din versiuni anterioare.

#### B) `setup_executor_monitor.py` — `_cleanup_monitoring_setups()` (L1145–1264)

| Condiție | Acțiune |
|----------|---------|
| Status ∈ `{EXPIRED, CLOSED, CANCELLED, FAILED}` | Șters |
| `setup_time` > **14 zile** | Șters (`vârstă=... zile > 14`) |
| Lipsă `symbol` sau `direction` | Șters (corupt) |

Policy documentată: *„SACRED WATCHLIST — setup-ul este SFÂNT”* sub 14 zile. **Fără** ștergere pe distanță față de entry/POI (eliminată V19.20).

#### C) Utilitare auxiliare (non-automate în pipeline principal)

- `check_setup_staleness.py` — raport manual; marchează vizual „STALE” >72h, **nu scrie JSON**
- `monitoring_radar.py` L197–202 — afișează „Setup Vechi (>7d)”, **nu invalidează**
- `realtime_monitor.py` `_cleanup_expired_setups()` — elimină doar statusuri deja moarte din JSON

### 1.5 Scenariul: prețul pleacă opus fără break D1 — rămâne blocat?

**Da, poate rămâne în JSON la nesfârșit** (până la una din condițiile de mai jos):

1. **14 zile** — cleanup executor (`setup_executor_monitor.py` L1196–1208)
2. **Poarta 1 Radar** — doar dacă JSON conține `daily_swing_low` / `daily_swing_high` populate la scanul inițial (L559–584 daily_scanner) **și** prețul le sparge
3. **V40 bias flip** — dacă o scanare viitoare produce **direcție opusă** față de JSON
4. **Manual** — `/killall`, `reset_matrix.py`, operator

**Ce NU declanșează expirare:**
- Prețul se îndepărtează de POI/FVG fără invalidare structurală
- Lipsa CHoCH H4/H1 timp de zile/săptămâni
- Re-clasificare continuation → reversal **cu aceeași direcție** (secțiunea 2)
- `/resume` — **nu** curăță `monitoring_setups.json` (vezi secțiunea 3)

**Risc suplimentar zombie:** setup-urile păstrate prin SMART MERGE **nu primesc** update la `daily_swing_low/high`, POI, `strategy_type` — Poarta 1 Radar operează pe **niveluri potențial învechite** din ziua salvării inițiale.

---

## 🔀 2. Conflict Continuation → Reversal (efectul SMART MERGE)

### 2.1 Scenariul propus (3 zile)

| Zi | Eveniment | Ce produce scannerul |
|----|-----------|----------------------|
| **1** | BOS continuation SHORT | Setup salvat: `strategy_type=continuation`, `direction=sell` |
| **2** | Preț în POI, fără CHoCH H4/H1 | Radar stă în MONITORING/IN_ZONE; JSON neschimbat de daily_scanner |
| **3** | Respingere → Daily re-clasifică **reversal** SHORT (CHoCH) | `scan_for_setup()` returnează setup nou cu `strategy_type=reversal`, aceeași `direction=sell` |

### 2.2 Răspunsul la „întrebarea de un milion de dolari”

**NU — noul setup reversal NU suprascrie vechiul continuation dacă direcția e aceeași.**

Fluxul SMART MERGE (Pasul 3):

```1070:1087:daily_scanner.py
if setup.symbol in preserved_symbols:
    _old = existing_active.get(setup.symbol, {})
    _old_dir = (_old.get('direction') or '').lower()
    if _old_dir and _old_dir != direction:
        # V40 BIAS FLIP — șterge vechiul, continuă spre append
        ...
    else:
        print(f"  ⏭️  [V33 MERGE] {setup.symbol}: deja activ in JSON "
              f"({existing_active.get(setup.symbol, {}).get('status')}) — scan nou ignorat")
        continue
```

**Clauza care îngheață paritatea:** `else: continue` (L1082–1087).

Comparația se face **exclusiv pe `direction`** (`buy`/`sell`). Câmpurile **`strategy_type`**, **`setup_type`**, **`poi_top/bottom`**, **`status`**, **`daily_swing_*`** din scanul zilei 3 sunt **ignorate complet**.

### 2.3 Când ARE loc suprascrierea?

| Scenariu | Rezultat SMART MERGE |
|----------|----------------------|
| Continuation SELL → Reversal SELL | **IGNORAT** — zombie continuation |
| Continuation BUY → Reversal SELL | **V40 BIAS FLIP** — vechiul șters, noul adăugat |
| Continuation SELL → fără setup + bias fallback SELL | **IGNORAT** (L1132–1144 — același pattern) |
| Continuation BUY + W1 BEARISH | **Purge V40.1** la Pasul 1 (L1030–1032), indiferent de strategy |
| Simbol nou (absent din JSON) | Append normal cu `strategy_type` din scanul curent |

### 2.4 Detaliu suplimentar: status forțat la salvare

Chiar când un setup **nou** trece de merge, la scriere statusul devine **mereu**:

```1116:1117:daily_scanner.py
"status": "WAITING_D1_PULLBACK",
```

Indiferent dacă `scan_for_setup()` a returnat `READY` sau `MONITORING`. Setup-urile **păstrate** din ziua anterioară își păstrează statusul vechi (ex. `MONITORING`, `READY`).

### 2.5 Implicație pentru `strategy_locked: True`

La salvare (L1107–1108):

```python
"strategy_type": getattr(setup, 'strategy_type', 'continuation'),
"strategy_locked": True,
```

Odată scris pe disc, flag-ul `strategy_locked=True` **nu are** o cale automată de deblocare în daily_scanner când structura D1 se re-clasifică intra-direcțional (BOS→CHoCH). Consumatorii (ex. `realtime_monitor.py` L493+) citesc `strategy_type` din JSON ca adevăr operațional.

**Concluzie secțiune 2:** scenariul continuation→reversal (aceeași direcție) produce un **setup zombie strategic** — paritatea rămâne ancorată în tipul de strategie din ziua 1 până la flip de direcție, purge V40/V40.1, invalidare Radar Poarta 1/2, TTL 14 zile executor, sau intervenție manuală.

---

## ⚠️ 3. Linii exacte de reject / override

### 3.1 Hartă decizională — `daily_scanner.py`

```
┌─────────────────────────────────────────────────────────────────┐
│  scan_for_setup() → setup sau None                              │
└───────────────────────────┬─────────────────────────────────────┘
                            │
         ┌──────────────────┼──────────────────┐
         ▼                  ▼                  ▼
   apply_w1_gate()    SNIPER filter      setups_found[]
   L442-443            L412-437           L647+
   (respins LONG       (MONITORING,       │
    sub W1 BEARISH)     nu reject)         │
                            │              │
                            └──────┬───────┘
                                   ▼
                    save_monitoring_setups()  L771
                                   │
    ┌──────────────────────────────┼──────────────────────────────┐
    ▼                              ▼                              ▼
 CITIRE JSON                  INVALIDARE V40/V40.1            MERGE PAS 3
 L993-1006                    L1012-1039                     L1045-1126
 (păstrează active)           purge bias/W1                  add sau skip
```

### 3.2 Tabel linii critice — override / reject / păstrare

| Linii | Funcție / bloc | Decizie |
|-------|----------------|---------|
| **289–313** | Load JSON pre-scan | Identifică `MONITORING` pentru re-eval label |
| **355–360** | `daily_bias_map` | Bias D1 per simbol → input purge V40 |
| **372–387** | W1 pre-scan | `w1_bias_map` → W1 GATE + purge V40.1 |
| **442–443** | `apply_w1_gate()` | Respinge setup D1 LONG dacă W1 BEARISH |
| **647–686** | Bias fallback | Colectează `WAITING_D1_PULLBACK` dacă fără setup; blochează LONG sub W1 |
| **739–754** | Conflict guard open positions | Exclude setup din `all_active_setups` înainte de save |
| **771** | Apel save | `save_monitoring_setups(all_active_setups, bias_fallback, daily_bias_map, w1_bias_map)` |
| **993–1006** | SMART MERGE Pas 1 | Reîncarcă toate statusurile `_ACTIVE_STATUSES` → `existing_active` |
| **1012–1039** | V40 / V40.1 INVALIDATE | **ȘTERGE** din pool dacă direcție ≠ D1 bias sau BUY+W1 BEARISH |
| **1042–1043** | Pas 2 | `monitoring_setups = existing_active.values()` — baza frozen |
| **1047–1049** | Filtru status scan | Doar MONITORING/READY/WAITING_* intră din scanul zilei |
| **1053–1061** | V40.1 SAVE GUARD | **REJECT** save BUY counter-macro |
| **1063–1068** | SAVE GUARD poziții | **REJECT** dacă conflict cu open position |
| **1070–1087** | **Nucleu MERGE** | Flip direcție → șterge + add; **aceeași direcție → IGNORE (`continue`)** |
| **1102–1124** | Append setup nou | Scrie câmpuri fresh; `status` forțat `WAITING_D1_PULLBACK` |
| **1128–1157** | Bias fallback merge | Același pattern MERGE ca Pas 3 |
| **1159–1168** | Atomic write | `monitoring_setups.json.tmp` → replace |

### 3.3 `smc_detector.py` — linii relevante pentru persistență (nu TTL)

| Linii | Rol |
|-------|-----|
| **2647–2671** | `apply_w1_gate()` — reject LONG / degrade SHORT READY |
| **3961–3964** | WAITING_D1_PULLBACK fără limită temporală H4 |
| **4018–4056** | Forțare MONITORING dacă preț în afara Daily POI |
| **4075–4079** | BOS continuation — fără limită vârstă D1 |
| **4194–4198** | Assign `WAITING_D1_PULLBACK` când D1 valid fără H4 |
| **4691–4694** | Return setup MONITORING sau READY (fără TTL atașat) |

### 3.4 Sync Telegram — reset și MONITORING

| Comandă | Curăță `monitoring_setups.json`? | Detalii |
|---------|----------------------------------|---------|
| **`/killall`** | **DA** | `telegram_command_center.py` L1414–1419 — rename la `.killall_backup.json`, fișier eliminat |
| **`/resume`** | **NU** | L1474–1534 — șterge `deep_sleep_state.json`, reset PnL, lansează scan; **monitoring intact** |
| **`/monitoring`** | **NU** (doar citește) | L451–480 — `_expire_stale_actives()` marchează `ACTIVE` fără poziție broker → `EXPIRED` (status legacy, nu MONITORING) |
| **Reset zilnic 00:05** | **NU** | `watchdog_monitor.py` / `unified_risk_manager.py` — reset PnL / deep_sleep natural, **fără** wipe monitoring |
| **`reset_matrix.py`** | **DA (manual)** | Utilitar standalone — golește JSON cu backup |

**Nu există** funcție de sync automată care să curețe stările `MONITORING` la `/resume`. După resume, fluxul normal este:
1. `daily_scanner.py --live` (trigger L1517–1522),
2. SMART MERGE **păstrează** setup-urile active existente,
3. `multi_tf_radar` continuă ciclurile cu `_apply_lifecycle_gates()` pe JSON existent.

### 3.5 Lanț complet de invalidare runtime (post-save)

```
monitoring_setups.json
        │
        ├─► multi_tf_radar._apply_lifecycle_gates()     [Poarta 1/2 structural]
        │       └─► INVALIDATED / COMPLETED_WITHOUT_ENTRY
        │
        ├─► setup_executor_monitor._cleanup_monitoring_setups()  [14 zile / status mort]
        │
        ├─► realtime_monitor._cleanup_expired_setups()  [șterge doar dead statuses]
        │
        └─► daily_scanner.save_monitoring_setups()      [următorul scan 00:05 — MERGE + V40 purge]
```

---

## Diagrame de flux

### Expirare — cine decide ce?

```mermaid
flowchart TD
    A[Setup în JSON<br/>MONITORING / WAITING_D1_PULLBACK] --> B{daily_scanner<br/>00:05}
    B -->|SMART MERGE| C[PĂSTRAT by default]
    C --> D{multi_tf_radar<br/>Poarta 1/2}
    D -->|swing spart / TP atins| E[INVALIDATED /<br/>COMPLETED_WITHOUT_ENTRY]
    D -->|altfel| F[PĂSTRAT]
    F --> G{setup_executor<br/>cleanup}
    G -->|setup_time > 14 zile| H[ȘTERS din JSON]
    G -->|status EXPIRED/CLOSED/FAILED| H
    G -->|altfel| I[PĂSTRAT indefinit]
    B -->|V40 direction flip| J[ȘTERS + rescris]
    B -->|V40.1 W1/D1 purge| J
```

### Continuation → Reversal (aceeași direcție)

```mermaid
flowchart LR
    D1[Zi 1: continuation SELL<br/>salvat în JSON] --> D2[Zi 2: POI atins<br/>fără CHoCH H4]
    D2 --> D3[Zi 3: scan reversal SELL]
    D3 --> M{save_monitoring_setups<br/>L1070-1087}
    M -->|direction sell == sell| Z[⏭️ MERGE IGNORE<br/>continuation zombie]
    M -->|direction flip| U[🔄 V40 BIAS FLIP<br/>rescris]
```

---

## Recomandări pentru V40.3+ (informative — în afara scope-ului acestui audit)

Aceste puncte **nu** sunt implementate; sunt deduse din gap-urile identificate:

1. **Strategy refresh:** compară `strategy_type` / `setup_type` la merge, nu doar `direction`
2. **Re-hydrate structural:** actualizează `daily_swing_*`, POI, TP la re-scan chiar dacă direcția e unchanged
3. **TTL soft opțional:** Poarta 3 reintrodusă configurabil (ex. N zile fără Poarta 1/2 și fără preț în POI)
4. **`/resume` + `--force-refresh`:** opțiune Telegram să invalideze MONITORING stale fără `/killall`

---

## Fișiere de referință

| Fișier | Rol în circuitul monitoring |
|--------|----------------------------|
| `daily_scanner.py` | Scriere MERGE, purge V40/V40.1, fără TTL |
| `smc_detector.py` | Clasificare continuation/reversal, stări fără deadline |
| `multi_tf_radar.py` | Invalidare structurală Poarta 1/2, fără timeout V35 |
| `setup_executor_monitor.py` | Cleanup 14 zile, policy „Sacred Watchlist” |
| `telegram_command_center.py` | `/killall` wipe, `/resume` fără wipe |
| `check_setup_staleness.py` | Diagnostic manual, non-destructiv |

---

*Audit static V40.2 — generat fără modificări de cod în repository.*
