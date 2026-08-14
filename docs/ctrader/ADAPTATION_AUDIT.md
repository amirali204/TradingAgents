# cTrader Read-Only Adaptation Audit

Branch: `mission/ctrader-001-readonly-marketdata`

## Goal

Adapt this fork into a multi-asset, multi-timeframe market-analysis platform using cTrader as a first-class broker data source, while preserving the existing TradingAgents architecture and keeping trading execution completely out of scope until separately approved.

XAUUSD is only a test instrument. The design must work for any symbol exposed by the connected cTrader account.

## Safety boundary

Phase 1 is **read-only**.

- Use cTrader OAuth scope `accounts`, never `trading`.
- Do not create, modify, cancel, or close orders or positions.
- Do not add any execution code.
- Do not commit credentials, access tokens, refresh tokens, client secrets, account IDs, or `.env` files.
- Live-account execution is out of scope.
- Real-network integration tests are disabled by default.

## Existing architecture worth preserving

### Vendor router

`tradingagents/dataflows/interface.py` already separates tool categories from vendor implementations and supports explicit vendor chains. This is the right extension point for broker data instead of rewriting the graph.

### Technical-analysis tool boundary

`tradingagents/agents/utils/technical_indicators_tools.py` exposes `get_indicators()` and delegates to the vendor router. Keep this public tool boundary backward-compatible.

### Current limitation: indicator whitelist

There are two independent whitelists today:

1. `tradingagents/agents/analysts/market_analyst.py` hard-codes the indicators the LLM may select.
2. `tradingagents/dataflows/y_finance.py` and the Alpha Vantage implementation validate against fixed indicator lists.

This must be replaced later with an extensible indicator registry. Do **not** solve this by adding a larger hard-coded list.

The repository already uses `stockstats`, and `StockstatsUtils` can trigger a calculation dynamically via `df[indicator]`. That capability should become one backend of the future registry, alongside custom deterministic OHLCV calculators and optional libraries.

### LLM support

The repository already supports generic OpenAI-compatible endpoints. `openai_compatible` accepts a custom `backend_url`, including LM Studio at `http://localhost:1234/v1`. Do not build a new LM Studio client unless a real compatibility gap is demonstrated by tests.

### Existing workflow caveat

The current full `TradingAgentsGraph.propagate()` path is still oriented around date-based Yahoo/stock/crypto analysis. Its memory reflection and realized-return logic use yfinance and benchmark tickers. Do not route cTrader intraday runs through that legacy reflection path in Mission 001.

## cTrader Open API facts that drive the design

According to the official cTrader Open API documentation:

- Authentication uses OAuth 2.0.
- Scope `accounts` provides view-only account/statistics access and cannot perform trading operations.
- The official Python SDK is `ctrader-open-api` and uses Twisted.
- Historical bars are requested with `ProtoOAGetTrendbarsReq`.
- Live prices use `ProtoOASubscribeSpotsReq` / `ProtoOASpotEvent`.
- Live trendbars require spot subscription first and then `ProtoOASubscribeLiveTrendbarReq`.
- Available symbols are discovered with `ProtoOASymbolsListReq`.
- Full symbol metadata is retrieved with `ProtoOASymbolByIdReq`.
- Symbol IDs differ between broker/server environments; never hard-code them.
- Relative price fields are represented in 1/100000 price units and must be converted using symbol metadata/digits.
- Historical request rate limit is 5 requests/second/connection; non-historical is 50 requests/second/connection.
- Connections should send a heartbeat at least every 10 seconds.
- The Python SDK does not use the WebSocket standard.

## Target architecture

```text
cTrader Open API (read-only)
        |
        v
cTrader transport/client
        |
        +--> symbol discovery + metadata cache
        |
        +--> historical trendbars
        |
        +--> later: live spots/trendbars
        v
Normalized Candle / Instrument models
        |
        v
Generic OHLCV + multi-timeframe layer
        |
        v
Extensible Indicator Registry
        |
        v
Market structure / deterministic features
        |
        v
TradingAgents analysts + LM Studio
        |
        v
BUY_SETUP / SELL_SETUP / WAIT + explanation
```

Execution is not part of this architecture yet.

## Mission 001 — Codex implementation scope

Implement only the read-only cTrader market-data foundation. Keep the mission small.

### Required changes

1. Add a small cTrader data-provider package under `tradingagents/dataflows/`.
2. Define normalized, broker-agnostic data models for:
   - instrument/symbol metadata
   - OHLCV candle/trendbar
   - timeframe
3. Add configurable timeframe mapping at minimum for:
   - M1
   - M5
   - M15
   - H1
   - H4
   - D1
4. Add pure deterministic conversion helpers for cTrader relative prices and trendbar deltas.
5. Add symbol discovery/lookup abstractions based on light-symbol then full-symbol metadata.
6. Add a historical-bars client interface that can be tested with a fake/mock transport.
7. Add environment-variable configuration placeholders only; no real values.
8. Add focused unit tests for:
   - timeframe mapping
   - price conversion
   - trendbar OHLC reconstruction
   - symbol lookup by broker-visible name
   - metadata isolation across symbols
   - mocked historical-bar response normalization
9. Keep all existing default vendors and TradingAgents behavior unchanged.
10. Run the relevant tests plus the existing test suite if practical, and report exact results.

### Environment variable names

Use names such as:

- `CTRADER_CLIENT_ID`
- `CTRADER_CLIENT_SECRET`
- `CTRADER_ACCESS_TOKEN`
- `CTRADER_REFRESH_TOKEN`
- `CTRADER_ACCOUNT_ID`
- `CTRADER_ENVIRONMENT` (`demo` / `live`)

Do not place values in source control.

### Explicitly out of scope for Mission 001

- OAuth browser flow implementation
- live connection to the user's cTrader account
- live spot subscriptions
- live trendbar subscriptions
- order/position execution
- risk sizing
- Telegram
- LM Studio changes
- rewriting the multi-agent graph
- adding a fixed catalog of more indicators
- changing `market_analyst.py` prompts
- scanner/ranking UI

## Mission 002 — planned, not yet authorized

Build an extensible indicator registry over normalized OHLCV.

Requirements:

- No fixed global indicator whitelist.
- Indicator name + parameter specification is data/configuration, not hard-coded strategy logic.
- Support deterministic custom indicators.
- Preserve stockstats as one optional backend.
- Allow future TA-Lib / other backends without coupling strategies to a library.
- Cache repeated calculations per symbol/timeframe/bar set.
- Validate indicator parameters and return machine-readable errors.

## Mission 003 — planned, not yet authorized

Integrate normalized cTrader multi-timeframe data and the indicator registry into the Market Analyst while maintaining the verified-data/no-fabrication safety behavior.

The analyst must be able to inspect D1/H4/H1/M15/M5/M1 (configurable) and must not be restricted to gold or a fixed indicator set.

## Mission 004 — planned, not yet authorized

Use the repository's existing `openai_compatible` LLM path with LM Studio, minimize prompt/token cost, and validate tool-calling compatibility with the selected local model.

## Mission 005 — planned, not yet authorized

Add a read-only multi-symbol scanner/ranker and optional Telegram alerts.

## Files Codex should inspect first

Read only these files before editing anything else:

- `tradingagents/dataflows/interface.py`
- `tradingagents/dataflows/config.py`
- `tradingagents/default_config.py`
- `tradingagents/agents/utils/technical_indicators_tools.py`
- `tradingagents/agents/analysts/market_analyst.py`
- `tradingagents/dataflows/y_finance.py`
- `tradingagents/dataflows/stockstats_utils.py`
- `tradingagents/dataflows/symbol_utils.py`
- `tests/conftest.py`
- the most relevant existing dataflow/vendor tests

Do not scan or rewrite unrelated parts of the repository unless a failing test proves they are required.

## Token-efficiency rule for Codex

- Inspect the narrow file list above first.
- Do not perform a repository-wide rewrite.
- Do not refactor unrelated code.
- Prefer additive modules and backward-compatible router extensions.
- Stop when Mission 001 tests pass.
- Return a short diff summary, exact test commands/results, changed file list, and remaining risks.
