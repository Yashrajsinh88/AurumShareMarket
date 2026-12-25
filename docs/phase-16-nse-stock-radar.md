# NSE stock radar — first phase

The authenticated `/scanner` page shows a daily stock radar for configured NSE equities. The backend reads only recorded quotes and daily candles from the active data mode. It excludes stocks with missing or invalid data. It never substitutes demo observations into live mode.

For each included stock:

- Previous high and low are taken from the most recent valid daily candle before the quote's IST calendar date. A break means the recorded last price is strictly above or below that level. It is an observation, not a filled trade or a closing breakout.
- ATR 14 is the mean of 14 daily true ranges, divided by the recorded price and expressed as a percentage. It ranks volatility; it does not forecast direction.
- The 10 session context uses historical close-to-close returns for each overlapping 10 session window in the last 160 recorded daily bars. P10 and P90 are multiplied by the last quote. At least 30 windows are required. These are historical scenario bounds, not calibrated probabilities, price targets, or a backtest.
- `CURRENT` requires a valid live quote no more than three minutes old during NSE regular hours in IST. Otherwise the card says `LAST RECORDED`. Weekends and closed sessions never show a current card.
- News is explicitly unavailable until an authorized provider is configured. The current news pipeline does not claim live coverage.

Coverage is intentionally limited to configured NSE stocks. The radar does not decide entry, stop, position size, or order execution. Those require a strategy rule, execution assumptions, and out of sample review. An eventual auto trading phase must remain separate from this read only board.
