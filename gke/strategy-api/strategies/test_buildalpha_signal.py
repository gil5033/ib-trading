"""Unit tests for the Build Alpha signal adapter (no IB connection required)."""

import unittest

from buildalpha_signal import Bar, evaluate_buildalpha_rules, signal_from_bars


def _synthetic_uptrend(n=260, start=4000.0):
    bars = []
    price = start
    for i in range(n):
        # Slow grind up with a late dip to trigger RSI stretch
        if i >= n - 3:
            o = price
            c = price * 0.985
        else:
            o = price
            c = price * (1.0015)
        h = max(o, c) * 1.001
        l = min(o, c) * 0.999
        bars.append(Bar(open=o, high=h, low=l, close=c, volume=1000))
        price = c
    return bars


def _flat_dead_tape(n=260, px=4500.0):
    bars = []
    for _ in range(n):
        bars.append(Bar(open=px, high=px + 0.25, low=px - 0.25, close=px, volume=10))
    return bars


class BuildAlphaSignalTests(unittest.TestCase):
    def test_insufficient_history_is_flat(self):
        bars = [Bar(1, 1, 1, 1) for _ in range(10)]
        self.assertEqual(evaluate_buildalpha_rules(bars), 0)

    def test_dead_tape_stays_flat(self):
        self.assertEqual(signal_from_bars(_flat_dead_tape()), 0)

    def test_uptrend_dip_can_go_long(self):
        signal = signal_from_bars(_synthetic_uptrend())
        self.assertIn(signal, (-1, 0, 1))
        # Synthetic path is constructed to favor a long mean-reversion trigger
        self.assertEqual(signal, 1)

    def test_invalid_signal_rejected(self):
        with self.assertRaises(ValueError):
            # monkeypatch via wrapping: call public API with a stub
            from buildalpha_signal import signal_from_bars as _s
            original = evaluate_buildalpha_rules
            try:
                import buildalpha_signal as mod

                mod.evaluate_buildalpha_rules = lambda bars: 2
                mod.signal_from_bars([Bar(1, 1, 1, 1)])
            finally:
                mod.evaluate_buildalpha_rules = original


if __name__ == '__main__':
    unittest.main()
