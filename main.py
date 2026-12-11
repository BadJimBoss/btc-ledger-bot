# BTC Ledger bot: slow trend-following on BTC-quoted 15-minute candles.
# Revised after local grading (2026-12-11): kept the slow EMA filter and
# the 3% drawdown guard; no fast-momentum trades, which lost in backtest.
#
# Strategy (see STRATEGY.md for the full write-up):
#   - Per asset, EMA-16 (4h) vs EMA-64 (16h) plus the 16-candle (4h) return.
#   - Buy 33% of total holdings only when EMA-16 > EMA-64, the 4h return is
#     above +1.2%, and the last candle closed up; sell 100% when EMA-16
#     crosses below EMA-64, the 4h return falls below -1.2%, or the price
#     trails 3% off its peak since entry. A 3% equity drawdown guard sells
#     everything and blocks re-entry for 6 hours.
#   - No trade before step 64 (EMAs need a warm-up), no new buy after
#     step 272 (too little time left to earn back the 0.3% fee).
#   - Deterministic: no randomness, no clock, no network, no environment.
#     Prices are exact integer pBTC strings; EMAs use floats on those
#     integers, which is deterministic on one platform.
#
# Protocol: one JSON candle line in on stdin, exactly one JSON decision
# out per line, flushed before the next line is read; exit on EOF.

import json
import sys

START_PBTC = 10 ** 12

FAST_N = 16
SLOW_N = 64
MOM_BUY = 0.012
MOM_SELL = -0.012
BUY_PCT = 33
TRAIL = 0.03
DD_GUARD = 0.03
COOLDOWN = 24
WARMUP = 64
LAST_BUY_STEP = 272

HOLD = '{"action":"hold"}\n'


class Bot:
    def __init__(self):
        self.cash = START_PBTC
        self.qty = {}
        self.pending = {}  # asset -> (side, amount, step decided)
        self.closes = {}
        self.latest = {}
        self.ema_fast = {}
        self.ema_slow = {}
        self.entry = {}
        self.peak = {}
        self.cool_until = {}
        self.step = -1
        self.last_t = None
        self.peak_equity = START_PBTC
        self.guard_on = False

    def equity(self):
        total = self.cash
        for asset, q in self.qty.items():
            if q > 0:
                total += q * self.latest.get(asset, 0) // 10 ** 12
        return total

    def apply_fill(self, asset, candle):
        """Apply (or drop) this asset's pending order. Fills happen at the
        open of the very next step; if this line is later than that, the
        order was rejected (no candle at the next step) and is dropped."""
        pending = self.pending.pop(asset, None)
        if pending is None:
            return
        side, amount, decided_step = pending
        if self.step != decided_step + 1:
            return
        open_price = int(candle["open"])
        if side == "buy":
            qty = amount * 9970 // 10000 * 10 ** 12 // open_price
            if qty > 0:
                self.cash -= amount
                self.qty[asset] = self.qty.get(asset, 0) + qty
                self.entry[asset] = open_price
                self.peak[asset] = open_price
        else:
            qty = amount
            self.cash += qty * open_price // 10 ** 12 * 9970 // 10000
            left = self.qty.get(asset, 0) - qty
            if left > 0:
                self.qty[asset] = left
            else:
                self.qty.pop(asset, None)
                self.entry.pop(asset, None)
                self.peak.pop(asset, None)

    def decide(self, candle):
        asset = candle["asset"]
        close = int(candle["close"])
        self.latest[asset] = close
        self.apply_fill(asset, candle)

        hist = self.closes.setdefault(asset, [])
        hist.append(close)
        alpha_fast = 2.0 / (FAST_N + 1)
        alpha_slow = 2.0 / (SLOW_N + 1)
        if asset not in self.ema_fast:
            self.ema_fast[asset] = float(close)
            self.ema_slow[asset] = float(close)
        else:
            self.ema_fast[asset] += alpha_fast * (close - self.ema_fast[asset])
            self.ema_slow[asset] += alpha_slow * (close - self.ema_slow[asset])

        held = self.qty.get(asset, 0) > 0
        if held and close > self.peak.get(asset, 0):
            self.peak[asset] = close

        equity = self.equity()
        if equity > self.peak_equity:
            self.peak_equity = equity
        if equity < self.peak_equity * (1 - DD_GUARD):
            self.guard_on = True
        if self.guard_on and held:
            self.pending[asset] = ("sell", self.qty[asset], self.step)
            self.cool_until[asset] = self.step + COOLDOWN
            if equity >= self.peak_equity * (1 - DD_GUARD / 2):
                self.guard_on = False
            return '{"action":"sell","pct":100}\n'

        if len(hist) < WARMUP:
            return HOLD
        mom16 = close / hist[-17] - 1.0 if len(hist) >= 17 else 0.0
        mom4 = close / hist[-5] - 1.0 if len(hist) >= 5 else 0.0
        trend_up = (self.ema_fast[asset] > self.ema_slow[asset]
                    and mom16 > MOM_BUY and mom4 > 0)
        trend_down = (self.ema_fast[asset] < self.ema_slow[asset]
                      or mom16 < MOM_SELL)

        if held:
            if trend_down:
                self.pending[asset] = ("sell", self.qty[asset], self.step)
                self.cool_until[asset] = self.step + COOLDOWN
                return '{"action":"sell","pct":100}\n'
            if close < self.peak.get(asset, close) * (1 - TRAIL):
                self.pending[asset] = ("sell", self.qty[asset], self.step)
                self.cool_until[asset] = self.step + COOLDOWN
                return '{"action":"sell","pct":100}\n'
            return HOLD

        if self.step >= LAST_BUY_STEP:
            return HOLD
        if self.step < self.cool_until.get(asset, -1):
            return HOLD
        if trend_up:
            self.pending[asset] = ("buy", equity * BUY_PCT // 100, self.step)
            return '{"action":"buy","pct":33}\n'
        return HOLD


def main():
    bot = Bot()
    out = sys.stdout
    for line in sys.stdin:
        if not line.strip():
            out.write(HOLD)
            out.flush()
            continue
        try:
            candle = json.loads(line)
            asset = candle["asset"]
            t = candle["t"]
            open_price = candle["open"]
            close_price = candle["close"]
            if (not isinstance(asset, str)
                    or type(t) is not int
                    or not isinstance(open_price, str)
                    or not isinstance(close_price, str)
                    or not open_price.isdigit()
                    or not close_price.isdigit()):
                raise ValueError("bad candle")
            open_int = int(open_price)
            close_int = int(close_price)
            if open_int <= 0 or close_int <= 0:
                raise ValueError("bad price")
        except (ValueError, KeyError, TypeError):
            out.write(HOLD)
            out.flush()
            continue
        if bot.last_t is None or t != bot.last_t:
            bot.step += 1
            bot.last_t = t
        out.write(bot.decide(candle))
        out.flush()


if __name__ == "__main__":
    main()
