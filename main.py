#!/usr/bin/env python3
"""Bot BTC race 24h (main.py): breakout lb30 entry 100 USDC, dip15bps topup 100 (max 9),
trail30bps staged exit 1/2. Dev window grade (sim, model engine persis):
+8.90 USDC, 38 fills, dd 1%. min_trades=1, min_notional=1 USDC (24h race)."""
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

LOOKBACK = 30
DIP = 0.0015
TRAIL = 0.0030
FIRST_BUY = 100_000_000     # 100 USDC
TOPUP = 100_000_000         # 100 USDC
MIN_NOTIONAL = 1_000_000    # 1 USDC (fees.min_notional_quote_units)
MAX_BUYS = 9
MAX_SLIP = 300
SYM = "CBBTC"


class Strat:
    def __init__(self):
        self.highs = []
        self.rh = None
        self.buys = 0

    def on_batch(self, state, batch):
        c = state.close(SYM)
        if c is None:
            return []
        held = state.positions.get(SYM)
        orders = []

        if held is None:
            lb = self.highs[-LOOKBACK:] if len(self.highs) >= LOOKBACK else None
            if lb and c >= max(lb):
                amt = min(FIRST_BUY, state.cash)
                if amt >= MIN_NOTIONAL:
                    orders.append({"side": "buy", "symbol": SYM,
                                   "notional_quote_units": amt,
                                   "max_slippage_bps": MAX_SLIP})
                    self.rh = c
                    self.buys = 1
        else:
            if self.rh is None or c > self.rh:
                self.rh = c
            if self.buys < MAX_BUYS and state.cash >= TOPUP and \
                    (self.rh - c) / self.rh >= DIP:
                amt = min(TOPUP, state.cash)
                if amt >= MIN_NOTIONAL:
                    orders.append({"side": "buy", "symbol": SYM,
                                   "notional_quote_units": amt,
                                   "max_slippage_bps": MAX_SLIP})
                    self.buys += 1
            elif (self.rh - c) / self.rh >= TRAIL:
                part = held.qty // 2 or held.qty
                gross = part * c // 10**7
                if gross < MIN_NOTIONAL:
                    part = held.qty
                orders.append({"side": "sell", "symbol": SYM,
                               "qty": part, "max_slippage_bps": MAX_SLIP})
                self.rh = c

        self.highs.append(c)
        if len(self.highs) > LOOKBACK * 2:
            del self.highs[:LOOKBACK]
        return orders


strat = Strat()
makefun_bars.run(
    lambda state, batch: strat.on_batch(state, batch),
    lambda state: None,
    lambda state, done: None,
)
