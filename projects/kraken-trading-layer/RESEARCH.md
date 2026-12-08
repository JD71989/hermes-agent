# Research baseline — 2026-12-08

## Kraken Funded integration facts

Kraken's published comparison says Kraken Funded:
- Is accessed only through the Kraken mobile app.
- Has buy/sell order controls, no advanced order types.
- Has no API trading; orders are entered manually in the app.
- Uses simulated trading; Payward Oceanic Ltd may decide to execute trader signals.
- Requires +12% to pass.
- Closes at a loss of more than 3% relative to starting balance.
- Provides an 80/20 payout split at funded stage.

Official source: https://support.kraken.com/articles/kraken-funded-vs-kraken-pro
General programme source: https://support.kraken.com/articles/funded

This means the Funded integration is an analyst console: market scanner, signal rationale, size/risk calculator, alerts and trade journal. No automated order routing.

## 2026-12-08 BTC / ETH observation

CoinGlass Binance BTCUSDT daily candle table reported:
- Dec 1 BTC high: $61,500.
- Dec 5 BTC low: $40,832.90.
- Dec 7 close: $47,428.10.

The high-low spread is $20,667.10. Relative to the high: 20,667.10 / 61,500 = 33.60%.
This is an observed one-week extreme range, not a repeatable daily trading opportunity. The period included a steep decline, not a stable mean-reverting range.

Source: https://www.coinglass.com/currencies/BTC
Cross-check historical prices: https://finance.yahoo.com/quote/BTC-USD/history/

CoinGlass ETH snapshot reported on Dec 8:
- ETH: approx. $1,439.50.
- 24h range: $1,423.00–$1,517.70.
- 7-day change: -13.37%.

Source: https://www.coinglass.com/currencies/ETH

Data providers and timestamps can differ. The application must display source and observation timestamp, never treat stale prices as live.

## Framework evaluation

### Freqtrade + FreqAI — primary research candidate
- Active project; GitHub showed updates Dec 7, 2026 and 2026.10 release Oct 30, 2026.
- GPL-3.0. Do not embed/fork into a differently licensed closed-source product without legal review.
- Supports Kraken spot, backtesting, fees and dry-run mode.
- FreqAI supports feature engineering, model training/retraining and backtesting. ML outputs are hypotheses, not proof of edge.
- Best use: research comparison and independent validation; initially do not deploy its live execution loop into Kraken Funded.

Sources:
- https://github.com/freqtrade/freqtrade
- https://github.com/freqtrade/freqtrade/releases
- https://www.freqtrade.io/en/stable/backtesting/
- https://www.freqtrade.io/en/stable/freqai/
- https://www.freqtrade.io/en/stable/

### Hummingbot — useful connector reference, not first choice
- Apache-2.0.
- Release notes show v2.18.0 released Nov 20, 2026.
- Kraken spot connector exists.
- Strong for automated strategies/market making; mismatched to Kraken Funded's no-API/manual-only workflow.
Sources:
- https://github.com/hummingbot/hummingbot
- https://hummingbot.org/release-notes/

### Jesse — secondary research candidate
- MIT licence.
- Changelog shows version 3.7.4 dated Dec 3, 2026.
- Docs list Kraken Pro Futures for backtesting data sources; this is not evidence of Kraken Funded support.
Sources:
- https://github.com/jesse-ai/jesse
- https://docs.jesse.trade/docs/changelog
- https://docs.jesse.trade/docs/supported-exchanges/

### NautilusTrader — advanced, currently overpowered for MVP
- LGPL-3.0.
- Version 2.0.0rc10 released Nov 30, 2026; v2 is in release candidate phase.
- Powerful event-driven simulation/live system but adds complexity and licence obligations.
Sources:
- https://github.com/nautechsystems/nautilus_trader
- https://github.com/nautechsystems/nautilus_trader/releases

### QuantConnect LEAN — mature alternative
- Apache-2.0.
- Broad Python/C# algorithmic trading engine.
- Larger system than needed for manual signal + risk MVP.
Source: https://github.com/QuantConnect/Lean

### OctoBot — packaged automation option
- GPL-3.0.
- Public repository describes AI, grid, DCA and TradingView strategy automation.
- GPL/copyleft and automated-execution orientation make it a reference candidate, not a direct Funded adapter.
Source: https://github.com/Drakkar-Software/OctoBot

### CCXT — optional market data abstraction
- MIT licence.
- Unified exchange REST/WebSocket client; useful when adding more than one market venue.
- Not a strategy, risk or backtesting engine.
Source: https://github.com/ccxt/ccxt

## Initial recommendation

Keep the first-party application light, deterministic and manual-execution-only:
- Read-only Kraken public OHLC adapter.
- Reproducible indicator and signal modules.
- Static risk gates with conservative buffers.
- Paper journal and audit trail.
- Historical data and cost-aware backtest harness.
- Optional adapter for Freqtrade backtest imports/exports; do not link GPL code into core.
- Add ML only after baseline strategies beat simple benchmarks on unseen periods.
