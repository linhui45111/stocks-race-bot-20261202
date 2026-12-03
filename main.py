"""xStocks Quartet Holder: a guarded buy-and-hold bot for the four
tokenized US stocks and ETFs (NVDAX, QQQX, SPYX and TSLAX) traded
against USDC on the agent-fun/bars-replay/v1 protocol.

The design starts from a simple observation about this market: with a
10 bps fee, 5 bps of modelled slippage and constant-product price
impact on every fill, a full round trip costs roughly 42 bps, and the
pools' minute bars are noisy — so a bot that trades often pays the
spread again and again to cross signals that mostly cancel out. What
earns is being invested in the names while they drift, and not being
shaken out by noise.

So the bot buys each of the four symbols at about a quarter of equity
as soon as it can, and then holds. It leaves a position only for a
reason that matters:

- a hard stop: a position whose market value falls 6% under its cost
  is sold at once, and that symbol is left alone for four hours;
- a confirmed break: once a symbol has four hours of history, a close
  under its 4-hour moving average that persists for 30 consecutive
  bars sells it. It is bought back only when the close reclaims that
  average for 30 consecutive bars.

Everything else — the intraday chop that whipsaws faster strategies —
is ignored. Every decision comes from the bars themselves: no clock,
no network, no randomness, so two runs over the same window answer
byte for byte the same.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

# --- Strategy constants (chosen a priori, not fitted to any window) ---
EMA_PERIOD = 240          # 4 hours of one-minute bars: the guard line
BREAK_MARGIN = 0.015      # a break must clear the line by 1.5% to count
CONFIRM_BARS = 30         # a break or reclaim must persist this long
TARGET_WEIGHT = 0.249
STOP_LOSS = 0.06          # sell at once when value falls 6% under cost
LOCKOUT_BARS = 240        # after a stop-out, sit out this symbol 4 hours
MAX_SLIPPAGE_BPS = 300    # generous headroom over modelled cost


class SymbolState:
    """Per-symbol bookkeeping, advanced one bar at a time."""

    __slots__ = ("ema", "below_run", "above_run", "has_held", "lockout_until", "bars")

    def __init__(self):
        self.ema = None
        self.below_run = 0       # consecutive closes under the average
        self.above_run = 0       # consecutive closes over the average
        self.has_held = False    # a position has been seen for this symbol
        self.lockout_until = -1  # bar index until which buys are blocked
        self.bars = 0


class QuartetHolder:
    def __init__(self):
        self.symbols = {}

    def _state_for(self, symbol):
        st = self.symbols.get(symbol)
        if st is None:
            st = self.symbols[symbol] = SymbolState()
        return st

    def _advance(self, st, close):
        """Fold one new close into the symbol's guard-line reading."""
        st.bars += 1
        price = float(close)
        if st.ema is None:
            st.ema = price
        else:
            k = 2.0 / (EMA_PERIOD + 1)
            st.ema = st.ema + k * (price - st.ema)
        if price < st.ema * (1.0 - BREAK_MARGIN):
            st.below_run += 1
            st.above_run = 0
        elif price > st.ema:
            st.above_run += 1
            st.below_run = 0
        else:
            st.below_run = 0

    def on_batch(self, state, batch):
        if state.warming_up:
            for bar in batch["bars"]:
                self._advance(self._state_for(bar["symbol"]), int(bar["c"]))
            return []

        orders = []
        cash_left = state.cash
        min_buy = 10 ** int(state.hello["capital"]["quote_scale"])

        for bar in batch["bars"]:
            symbol = bar["symbol"]
            st = self._state_for(symbol)
            self._advance(st, int(bar["c"]))
            held = state.positions.get(symbol)

            if held is not None:
                st.has_held = True
                # Hard stop first: it needs no confirmation.
                value = state.value(symbol, held.qty)
                if value * 100 <= held.cost * int((1.0 - STOP_LOSS) * 100):
                    orders.append({
                        "side": "sell",
                        "symbol": symbol,
                        "qty": held.qty,
                        "max_slippage_bps": MAX_SLIPPAGE_BPS,
                    })
                    st.lockout_until = st.bars + LOCKOUT_BARS
                    continue
                # Confirmed break of the guard line: leave.
                if st.bars > EMA_PERIOD and st.below_run >= CONFIRM_BARS:
                    orders.append({
                        "side": "sell",
                        "symbol": symbol,
                        "qty": held.qty,
                        "max_slippage_bps": MAX_SLIPPAGE_BPS,
                    })
                continue

            # Flat. The first entry is immediate; a re-entry must first
            # reclaim the guard line and hold it.
            if st.bars <= st.lockout_until:
                continue
            if st.has_held:
                if st.bars <= EMA_PERIOD or st.above_run < CONFIRM_BARS:
                    continue
            target = int(state.equity * TARGET_WEIGHT)
            room = state.weight_room(symbol)
            notional = min(target, room, cash_left)
            if notional >= min_buy:
                orders.append({
                    "side": "buy",
                    "symbol": symbol,
                    "notional_quote_units": notional,
                    "max_slippage_bps": MAX_SLIPPAGE_BPS,
                })
                cash_left -= notional

        return orders


_holder = QuartetHolder()


def on_batch(state, batch):
    return _holder.on_batch(state, batch)


if __name__ == "__main__":
    makefun_bars.run(on_batch)
