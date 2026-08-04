"""
Build Alpha → live signal adapter for ES.

Workflow
--------
1. In Build Alpha, follow the ES recipe in `es_buildalpha_recipe.json`.
2. After robustness filters pass, export **Python** (or Interactive Brokers) code.
3. Paste the exported entry/exit logic into `evaluate_buildalpha_rules()` below,
   mapping BA's long/short/flat state onto {-1, 0, +1}.
4. Keep exits (stops/targets/time) either in Build Alpha live monitoring, or
   translate them into the allocator / order layer.

This module ships a transparent *starter* rule set so the wiring can be tested
end-to-end. Replace it with your Build Alpha export before risking capital —
do not treat the starter rules as a validated edge.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, List, Optional, Sequence


@dataclass(frozen=True)
class Bar:
    """OHLCV bar used by Build Alpha-style rules."""

    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0


def _sma(values: Sequence[float], length: int) -> Optional[float]:
    if length <= 0 or len(values) < length:
        return None
    window = values[-length:]
    return sum(window) / float(length)


def _ema(values: Sequence[float], length: int) -> Optional[float]:
    if length <= 0 or len(values) < length:
        return None
    k = 2.0 / (length + 1.0)
    ema = values[0]
    for price in values[1:]:
        ema = price * k + ema * (1.0 - k)
    return ema


def _rsi(closes: Sequence[float], length: int = 2) -> Optional[float]:
    """Wilder-style RSI; length=2 is a common ES mean-reversion seed in BA."""
    if length <= 0 or len(closes) < length + 1:
        return None
    gains = []
    losses = []
    for i in range(-length, 0):
        change = closes[i] - closes[i - 1]
        gains.append(max(change, 0.0))
        losses.append(max(-change, 0.0))
    avg_gain = sum(gains) / float(length)
    avg_loss = sum(losses) / float(length)
    if avg_loss == 0.0:
        return 100.0 if avg_gain > 0.0 else 50.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def _atr(bars: Sequence[Bar], length: int = 14) -> Optional[float]:
    if length <= 0 or len(bars) < length + 1:
        return None
    trs = []
    for i in range(-length, 0):
        prev_close = bars[i - 1].close
        high = bars[i].high
        low = bars[i].low
        tr = max(high - low, abs(high - prev_close), abs(low - prev_close))
        trs.append(tr)
    return sum(trs) / float(length)


def evaluate_buildalpha_rules(bars: Sequence[Bar]) -> int:
    """
    Return target directional exposure for the front-month ES:
      +1 = long, -1 = short, 0 = flat.

    >>> REPLACE THIS FUNCTION BODY with your Build Alpha Python export. <<<

    Starter template (for integration testing only):
      - Regime: close above/below 200-SMA (trend filter)
      - Trigger: 2-period RSI stretch + ATR volatility floor
      - Side: mean-revert *within* the regime (long dips in uptrend,
        short pops in downtrend) — a structure BA often explores on ES
    """
    if len(bars) < 220:
        return 0

    closes = [b.close for b in bars]
    sma200 = _sma(closes, 200)
    rsi2 = _rsi(closes, 2)
    atr14 = _atr(bars, 14)
    if sma200 is None or rsi2 is None or atr14 is None:
        return 0

    last = bars[-1]
    # Require a minimum volatility so the strategy stays out of dead tape.
    if atr14 / last.close < 0.0025:
        return 0

    uptrend = last.close > sma200
    downtrend = last.close < sma200

    # Oversold bounce in an uptrend
    if uptrend and rsi2 <= 10:
        return 1
    # Overbought fade in a downtrend
    if downtrend and rsi2 >= 90:
        return -1
    return 0


def signal_from_bars(bars: Iterable[Bar]) -> int:
    """Public entry point used by the strategy service."""
    series: List[Bar] = list(bars)
    signal = evaluate_buildalpha_rules(series)
    if signal not in (-1, 0, 1):
        raise ValueError('Build Alpha signal must be -1, 0, or +1; got {!r}'.format(signal))
    return signal
