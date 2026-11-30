#!/usr/bin/env python3
"""Simulator lokal utk bot BTC race — replay dev window, protokol persis sesuai shim:
batch: {type, seq, t, symbol? neperlu, bars: [{symbol, t, open, high, low, close, c_depth}],
fills: [], account: {cash_quote_units, positions: [], equity_quote_units}}
reply: {"seq", "orders": [...]}.
PnL dihitung di sini dgn model: fee 4bps fill + 4bps pool (via M=1+a/D), slip 2bps, impact CP,
fill di open bar berikutnya."""
import gzip
import json
import subprocess
import sys
import pathlib

KIT = pathlib.Path("/opt/data/makefun/btc-race-24h-20261130-0200-kit")
BOT = pathlib.Path("/opt/data/makefun/botrepo24/main.py")

bars = []
with gzip.open(KIT / "dataset/bars/CBBTC.ndjson.gz", "rt") as f:
    for line in f:
        bars.append(json.loads(line))

hello = {
    "type": "hello", "protocol": "agent-fun/bars-replay/v1", "phase_seed": "0",
    "warmup_bars": 0,
    "capital": {"quote_units": "1000000000", "quote_scale": 6,
                "quote": {"asset": "USDC", "mint": "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",
                          "decimals": 6}},
    "symbols": [{
        "symbol": "CBBTC", "asset": "CBBTC",
        "mint": "cbbtcf3aa214zXHbiAZQwf4122FBYbraNdFqgw4iMij",
        "decimals": 8, "price_scale": 5, "qty_scale": 8,
        "quote": "USDC", "venue": "orca-whirlpool",
    }],
    "caps": {"max_open_positions": 1, "max_orders_per_bar": 16,
             "max_weight_bps": 10000, "shorts": False, "leverage": False},
    "fees": {"fee_bps": 4, "slippage_bps": 2, "min_notional_quote_units": "100000000"},
}
PS, QS = 5, 8
FEE, POOL, SLIP = 4 / 1e4, 4 / 1e4, 2 / 1e4
TFEE = FEE + POOL

cash = 1_000_000_000
pos = 0
holding = False
fills = 0
rejected = []
peak = cash
maxdd = 0.0


def account_line(i):
    return {"cash_quote_units": cash,
            "positions": [{"symbol": "CBBTC", "qty": pos, "cost_quote_units": 0}] if pos else [],
            "equity_quote_units": cash + pos * int(bars[i]["c"]) // 10**7}


def batch_line(i):
    b = bars[i]
    return {
        "type": "batch", "seq": i, "t": b["t"],
        "bars": [{"symbol": "CBBTC", "t": b["t"], "o": b["o"], "h": b["h"],
                  "l": b["l"], "c": b["c"], "c_depth": b["c_depth"]}],
        "fills": [],
        "account": account_line(i),
    }


p = subprocess.Popen([sys.executable, "-P", "-s", str(BOT)],
                     stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                     stderr=subprocess.PIPE, text=True)
p.stdin.write(json.dumps(hello) + "\n")
p.stdin.flush()

for i in range(len(bars) - 1):
    p.stdin.write(json.dumps(batch_line(i)) + "\n")
    p.stdin.flush()
    reply = json.loads(p.stdout.readline())
    c = int(bars[i]["c"])
    op_next = int(bars[i + 1]["o"])
    dep = int(bars[i + 1]["o_depth"][0])
    for o in reply.get("orders", []):
        if o["side"] == "buy":
            notional = int(o["notional_quote_units"])
            if notional < 100_000_000 or notional > cash:
                rejected.append(("buy", notional)); continue
            fee = int(notional * TFEE)
            spend = notional - fee
            fillp = op_next * (1 + SLIP) * (1 + spend / max(1, dep))
            pos += spend * 10**7 // fillp
            cash -= notional
            holding = True
            fills += 1
        else:
            qty = int(o["qty"])
            if qty > pos:
                qty = pos
            if qty == 0:
                continue
            gross = qty * op_next // 10**7
            eff = op_next * (1 - SLIP) / (1 + gross / max(1, dep))
            proceeds = int(qty * eff / 10**7)
            cash += proceeds
            pos -= qty
            if pos == 0:
                holding = False
            fills += 1
    eq = cash + pos * c // 10**7
    if eq > peak:
        peak = eq
    dd = (peak - eq) / peak
    if dd > maxdd:
        maxdd = dd

p.stdin.write(json.dumps({"type": "done", "seq": len(bars) - 1, "account": account_line(len(bars) - 1)}) + "\n")
p.stdin.flush()
try:
    p.wait(timeout=10)
except Exception:
    p.kill()

if pos:
    c = int(bars[-1]["c"])
    dep = int(bars[-1]["c_depth"][0])
    gross = pos * c // 10**7
    eff = c * (1 - SLIP) / (1 + gross / max(1, dep))
    cash += int(pos * eff / 10**7)
    pos = 0

pnl = (cash - 1_000_000_000) / 1e6
print(f"PnL: {pnl:+.2f} USDC  fills: {fills}  maxDD: {maxdd*100:.1f}%")
print(f"rejected: {rejected[:6]}")
