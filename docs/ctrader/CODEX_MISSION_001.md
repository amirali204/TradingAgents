# CODEX MISSION 001 — cTrader Read-Only Foundation

Work only in this repository and branch:

- Repository: `amirali204/TradingAgents`
- Branch: `mission/ctrader-001-readonly-marketdata`

Read `docs/ctrader/ADAPTATION_AUDIT.md` first and implement **Mission 001 only**.

## Hard constraints

- READ-ONLY market-data foundation only.
- No order/position creation, modification, cancellation, closing, or execution code.
- No real cTrader network connection in this mission.
- No OAuth browser flow.
- No credentials or secrets in source control.
- Do not change the current TradingAgents default behavior.
- Do not change `market_analyst.py` or expand its hard-coded indicator list in this mission.
- Do not build a new LM Studio client.
- Do not refactor unrelated code.

## Implementation target

Add the smallest clean cTrader data-provider foundation needed for later integration:

1. broker-agnostic models for instrument metadata, candles, and timeframes;
2. M1/M5/M15/H1/H4/D1 timeframe mapping;
3. pure price/trendbar conversion helpers;
4. symbol discovery + full metadata abstraction;
5. mockable historical trendbar client interface;
6. environment-variable configuration placeholders only;
7. focused unit tests using fake/mock data only.

Prefer additive modules under `tradingagents/dataflows/` and backward-compatible changes.

## Read-first budget

Before editing, inspect only:

- `docs/ctrader/ADAPTATION_AUDIT.md`
- `tradingagents/dataflows/interface.py`
- `tradingagents/dataflows/config.py`
- `tradingagents/default_config.py`
- `tradingagents/dataflows/symbol_utils.py`
- `tests/conftest.py`
- relevant existing vendor/dataflow tests

Only inspect more files if a concrete dependency or failing test requires it.

## Definition of done

- Focused new cTrader unit tests pass.
- Relevant existing regression tests pass.
- No execution/trading capability was added.
- No secret was added.
- Existing vendors remain the default.
- Commit the implementation to this branch.

Final response must be short and contain only:

1. changed files;
2. test commands and exact results;
3. commit SHA;
4. remaining blockers/risks;
5. confirmation that no live network call and no trading action occurred.
