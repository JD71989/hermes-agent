# Kraken Trading Layer

A standalone-by-design research, signal, risk and paper-trading application for BTC/USD and ETH/USD.

> **Current integration boundary:** Kraken Funded does not provide API trading and its app interface is buy/sell only. This software is therefore research and decision support for Funded accounts; it does not place Kraken Funded orders.

## Current status

This is an isolated bootstrap branch. It is not merged into Hermes, not deployed, and not connected to a live trading account.

- Public Kraken market data only; no credentials.
- Deterministic, explainable signals.
- Hard risk checks independent of AI models.
- Paper-trade record keeping only.
- No live order execution, leverage, or challenge purchase.

## Design

- Python 3.11+
- Standard-library core to keep deployment light.
- Kraken public REST OHLC endpoint as initial data adapter.
- Exchange data adapter boundary for later Freqtrade/CCXT research.
- Strategy and risk modules kept deterministic and independently testable.

## Run

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

## Research candidates

- Freqtrade/FreqAI: strategy research, historical backtesting, dry-run infrastructure. GPL-3.0; integration/forking requires copyleft review.
- Hummingbot: exchange connectors and market-making framework. Apache-2.0; execution-centric and not suitable for Kraken Funded order routing.
- Jesse: research/backtesting framework. MIT. Its documented exchange support must be checked per mode.
- NautilusTrader: event-driven backtesting/execution platform. LGPL-3.0; likely excessive for the first manual-signal milestone.
- QuantConnect LEAN: broad algorithmic engine. Apache-2.0; more infrastructure than required initially.
- CCXT: unified exchange API library. MIT; useful optional adapter, not a strategy engine.

No strategy is assumed profitable. Backtests must include costs, realistic fills, time-separated validation and drawdown reporting.

## Sources

- Kraken Funded programme comparison: https://support.kraken.com/articles/kraken-funded-vs-kraken-prop
- Kraken public API documentation: https://docs.kraken.com/api/
- Freqtrade: https://github.com/freqtrade/freqtrade
- Hummingbot: https://github.com/hummingbot/hummingbot
- Jesse: https://github.com/jesse-ai/jesse
- NautilusTrader: https://github.com/nautechsystems/nautilus_trader
- LEAN: https://github.com/QuantConnect/Lean
- CCXT: https://github.com/ccxt/ccxt

## Safety

Never put API secrets in this repository. Do not add live execution adapters without a separate approval and explicit review of the target account's rules. Kraken Funded order automation is prohibited by its current documented interface constraints.
