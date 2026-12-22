"""V96 — IMPULSE_COMPLETE, largest FVG in leg, Fib 70–80% fallback (synthetic only)."""
from __future__ import annotations

import pandas as pd

from multi_tf_radar import _resolve_h4_entry_zone_from_impulse
from smc_detector.fvg import FvgMixin
from smc_detector.h4_engine import _track_impulse_extreme


def _df_bars(rows):
    n = len(rows)
    return pd.DataFrame({
        'open': [r['open'] for r in rows],
        'high': [r['high'] for r in rows],
        'low': [r['low'] for r in rows],
        'close': [r['close'] for r in rows],
        'time': pd.date_range('2025-01-01', periods=n, freq='4h'),
    })


def _body_low_at(df, i):
    return float(min(df['open'].iloc[i], df['close'].iloc[i]))


def test_bearish_impulse_not_complete_while_making_new_lows():
    """Three bars after initial extreme each make lower body-low → still tracking."""
    rows = []
    for i in range(8):
        c = 100.0 - i * 0.5
        rows.append({
            'open': c + 0.1,
            'close': c,
            'high': c + 0.2,
            'low': c - 0.1,
        })
    # bars 5,6,7 push lower lows
    for j, extra in enumerate([0.8, 1.0, 1.2], start=5):
        rows[j]['low'] -= extra
        rows[j]['close'] = rows[j]['low'] + 0.05
        rows[j]['open'] = rows[j]['close'] + 0.1
    df = _df_bars(rows)
    ext, ebar, complete, _bs = _track_impulse_extreme(
        df, 'bearish', _body_low_at(df, 4), 4, len(df) - 1,
    )
    assert complete is False
    assert ebar >= 4


def test_bearish_impulse_complete_after_two_bars_without_new_low():
    rows = []
    base = 200.0
    for i in range(10):
        rows.append({
            'open': base,
            'close': base - 0.1,
            'high': base + 0.1,
            'low': base - 0.2,
        })
    # bar 4: new low
    rows[4] = {'open': 199.5, 'close': 198.5, 'high': 199.6, 'low': 198.4}
    # bars 5,6: no lower body low than 198.4
    rows[5] = {'open': 199.0, 'close': 198.8, 'high': 199.1, 'low': 198.75}
    rows[6] = {'open': 198.9, 'close': 198.7, 'high': 199.0, 'low': 198.76}
    df = _df_bars(rows)
    _, _, complete, _ = _track_impulse_extreme(
        df, 'bearish', 199.0, 3, 6,
    )
    assert complete is True


def test_select_largest_fvg_in_premium_bearish_leg():
    """Two bearish FVGs in leg — pick largest gap."""
    n = 10
    o = [100.0] * n
    h = [100.2] * n
    l = [99.8] * n
    c = [100.0] * n
    # Small bearish FVG at candle index 3: low[2] > high[4]
    l[2] = 100.6
    h[4] = 100.45
    # Large bearish FVG at index 6: low[5] > high[7]
    l[5] = 100.2
    h[7] = 99.85
    df = pd.DataFrame({
        'open': o, 'high': h, 'low': l, 'close': c,
        'time': pd.date_range('2025-03-01', periods=n, freq='4h'),
    })
    origin, extreme = 101.5, 98.0
    eq = (origin + extreme) / 2.0
    scanned = FvgMixin.scan_fvgs_in_index_range(df, 1, 8, 'bearish')
    assert len(scanned) >= 2
    pick = FvgMixin.select_largest_unmitigated_fvg_in_impulse_leg(
        df, 1, 8, 'bearish', origin, extreme,
    )
    assert pick is not None
    assert float(pick.middle) >= eq
    pd_valid = [
        f for f in scanned
        if float(f.middle) >= eq
        and not FvgMixin.fvg_mitigated_by_daily_close(df, f)
    ]
    gap_pick = float(pick.top) - float(pick.bottom)
    gap_max = max(float(f.top - f.bottom) for f in pd_valid)
    assert abs(gap_pick - gap_max) < 1e-9
    _lo, _hi, _, src, _ = _resolve_h4_entry_zone_from_impulse(
        df, 1, 8, 'bearish', origin, extreme, True,
    )
    assert src == 'fvg'


def test_fib_fallback_when_no_fvg_in_leg():
    df = pd.DataFrame({
        'open': [100.0] * 6,
        'close': [99.9] * 6,
        'high': [100.1] * 6,
        'low': [99.8] * 6,
        'time': pd.date_range('2025-04-01', periods=6, freq='4h'),
    })
    origin, extreme = 101.0, 98.0
    lo, hi, _mid, src, fvg = _resolve_h4_entry_zone_from_impulse(
        df, 0, 5, 'bearish', origin, extreme, True,
    )
    assert fvg is None
    assert src == 'fib_70_80'
    assert lo is not None and hi is not None
    assert lo < hi