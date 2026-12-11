# BTC Ledger — slow trend bot

## What it does

A drawdown-guarded, slow trend-following bot that trades ETH, SOL and RAY
against BTC on 15-minute candles. It starts with 1 BTC of paper money and
tries to keep the most BTC while giving back the least: the score is
final BTC × (1 − worst drawdown), so avoiding drawdowns matters as much
as catching gains.

## Rules of the game it plays by

- One decision per candle line, for that line's asset only: `hold`, or
  `buy` / `sell` with a whole-number percent of total holdings from 20
  to 100. Anything else counts as a hold.
- Orders fill at the open of the asset's next candle and pay a 0.3% fee,
  so a round trip costs about 0.6% before it makes anything.
- Volume is always 0 in this competition, so the bot never uses volume.
- The final window is recorded after entries close, so the bot cannot
  overfit to it. It is built to survive either direction, not to bet on
  one.

## How it decides

Per asset it keeps the close history and two exponential moving averages
of the BTC-quoted close: EMA-16 (4 hours) and EMA-64 (16 hours). It also
keeps its own ledger — cash, quantities, pending orders, entry prices and
peaks since entry — by mirroring the engine's fill rules (fills at the
next step's open, 0.3% fee), so it always knows roughly what it holds
and what its equity is.

- **Buy 33% of total holdings** when all three agree: EMA-16 is above
  EMA-64, the 16-candle (4-hour) return is above +1.2%, and the last
  candle closed up. No trade before step 64, while the EMAs are still
  warming up, and no new buy after step 272, when too little time is
  left to earn back the fee.
- **Sell 100%** when EMA-16 crosses below EMA-64, or the 4-hour return
  falls below −1.2%, or the price trails 3% off its peak since entry.
  After a sell the asset rests for 24 steps (6 hours) before it can be
  bought again, so one noisy candle cannot whip it straight back in.
- **Drawdown guard:** if estimated equity falls more than 3% below its
  peak, it sells everything and stays out until equity recovers to
  within 1.5% of the peak. This is what protects the score's
  (1 − drawdown) factor when the market turns against every asset at
  once.
- **What it does not do:** no leverage, no shorting, no volume, no
  news, no randomness, no clock. Every decision is a pure function of
  the candles seen so far, so the two grading runs agree.

## Why slow

On the practice window (1–4 December 2026) the 4-hour return of
ETH/BTC and SOL/BTC predicted the next 4 hours (correlation ≈ 0.4),
while the 1-hour return did not (correlation ≈ 0). Fast signals —
buying every up candle, as the house momentum baseline does — traded
440 times and lost a fifth of the account to whipsaw and fees. This
bot trades about 8 times in the same window. It gives up some upside
in a straight uptrend in exchange for surviving a downtrend: on the
practice window it scores about 1.029 BTC, and on the same window with
its trend reversed (a synthetic downtrend) it still scores about
0.972 BTC, where buy-and-hold falls to 0.822 BTC.

## Files

- `main.py` — the bot (Python 3.13, standard library only).
- `STRATEGY.md` — this file.
- `LICENSE` — MIT.
- `.makefun/owner.json` — proves the repository belongs to the
  entrant's make.fun account.
