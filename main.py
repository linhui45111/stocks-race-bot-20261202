"""xStocks Quartet Trend Rider: a trend-following bot for the four
tokenized US stocks and ETFs (NVDAX, QQQX, SPYX, TSLAX) traded against
USDC on the agent-fun/bars-replay/v1 protocol.

Each symbol is ridden independently. The bot keeps an exponential
moving average of each symbol's one-minute closes and reads the trend
as up only when the close sits above that average and the average
itself is not falling over the last hour. A change of stance has to
persist for a run of consecutive bars before the bot acts on it, so
sideways chop cannot whipsaw a position in and out: a full-size round
trip costs roughly 42 bps in fees, slippage and price impact, so
trades must be earned by a real move, not by noise.

Positions are sized at about 23% of equity per symbol, so all four
symbols together can be nearly fully invested while no single name
dominates. A position whose market value falls 6% under its cost is
sold at once and that symbol is locked out for four hours, so a fast
crash is not ridden down while the slow average catches up.

Every decision comes from the bars themselves: no clock, no network,
no randomness, so two runs over the same window answer byte for byte
the same.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

# --- Strategy constants (chosen a priori, not fitted to any window) ---
EMA_PERIOD = 240          # 4 hours of one-minute bars
SLOPE_LOOKBACK = 60       # the average must not fall over the last hour
CONFIRM_BARS = 15         # a new trend reading must persist this long
TARGET_WEIGHT = 0.23      # share of equity aimed at each held symbol
STOP_LOSS = 0.06          # sell at once when value falls 6% under cost
LOCKOUT_BARS = 240        # after a stop-out, sit out this symbol 4 hours
MAX_SLIPPAGE_BPS = 300    # generous headroom over modelled cost


class SymbolState:
    """Per-symbol trend bookkeeping, advanced one bar at a time."""

    __slots__ = ("ema", "ema_trail", "up_run", "down_run", "lockout_until", "bars")

    def __init__(self):
        self.ema = None
        self.ema_trail = []      # recent EMA values, for the slope check
        self.up_run = 0          # consecutive bars reading uptrend
        self.down_run = 0        # consecutive bars reading downtrend
        self.lockout_until = -1  # bar index until which buys are blocked
        self.bars = 0


class QuartetTrendRider:
    def __init__(self):
        self.symbols = {}

    def _state_for(self, symbol):
        st = self.symbols.get(symbol)
        if st is None:
            st = self.symbols[symbol] = SymbolState()
        return st

    def _advance(self, st, close):
        """Fold one new close into the symbol's trend reading."""
        st.bars += 1
        price = float(close)
        if st.ema is None:
            st.ema = price
        else:
            k = 2.0 / (EMA_PERIOD + 1)
            st.ema = st.ema + k * (price - st.ema)
        st.ema_trail.append(st.ema)
        if len(st.ema_trail) > SLOPE_LOOKBACK + 1:
            del st.ema_trail[0]
        if st.bars <= EMA_PERIOD:
            st.up_run = 0
            st.down_run = 0
            return None
        rising = len(st.ema_trail) <= SLOPE_LOOKBACK or st.ema >= st.ema_trail[0]
        if price > st.ema and rising:
            st.up_run += 1
            st.down_run = 0
            return True
        st.down_run += 1
        st.up_run = 0
        return False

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
            reading = self._advance(st, int(bar["c"]))
            if reading is None:
                continue
            held = state.positions.get(symbol)

            if held is not None:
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
                # Confirmed trend break: leave.
                if not reading and st.down_run >= CONFIRM_BARS:
                    orders.append({
                        "side": "sell",
                        "symbol": symbol,
                        "qty": held.qty,
                        "max_slippage_bps": MAX_SLIPPAGE_BPS,
                    })
                continue

            # Flat: a confirmed uptrend earns an entry, unless locked out.
            if reading and st.up_run >= CONFIRM_BARS and st.bars > st.lockout_until:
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


_rider = QuartetTrendRider()


def on_batch(state, batch):
    return _rider.on_batch(state, batch)


if __name__ == "__main__":
    makefun_bars.run(on_batch)
