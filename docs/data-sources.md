# Data sources and activation

## Data modes

`demo` is the safe default. `DemoMarketDataProvider` replays deterministic, locally generated candles for XAUUSD and 18 India instruments: NIFTY, BANKNIFTY, four sector indices, and twelve equities. Payloads use source `demo_replay`, data mode `demo`, and freshness `HISTORICAL`. The user interface shows `DEMO DATA` prominently. These fixtures are product-validation data, not actual historical NSE observations.

`live` is fail-closed. Twelve Data and Upstox REST adapters are available for authorized XAU/USD and configured NSE feeds. See [activation and limitations](phase-11-live-data.md). Starting live ingestion without an enabled authorized adapter raises a configuration error and never falls back to fixtures.

## Provider contract

Market adapters implement quote, candle, trades, depth, and open-interest capabilities. An adapter must either return normalized provider DTOs or explicitly report a capability as unavailable. Normalization adds receipt time, latency, data mode, freshness, and quality before persistence.

Future live credentials belong only in backend environment variables or a secrets manager. They are never serialized by an API route and must not use any `NEXT_PUBLIC_` name.

## Intended live adapters

- Gold spot: an authorized XAUUSD market-data vendor.
- COMEX futures: a licensed CME redistribution/feed agreement for futures volume, OI, depth, and trade data.
- India: an authorized NSE/broker market-data feed with usage rights.
- Macro: official/licensed sources with frequency-aware freshness.
- News and filings: official sources first, then licensed wires, with explicit provenance and licensing.

Exact credentials and entitlements depend on the selected commercial providers; none are bundled or inferred.

## Phase 3 Gold context

The Gold macro repository models DXY, US 2Y/10Y yields, real yields, Fed expectations, risk sentiment, and silver confirmation independently. Every stored observation carries frequency, source time, receipt time, freshness, and quality. The economic-calendar repository stores only provider-supplied Gold-relevant events. Empty repositories remain `UNAVAILABLE`; demo mode does not generate plausible macro series or scheduled releases.

## Phase 4 India context

India breadth, sector rotation, and relative strength consume only validated normalized candles at or before the state timestamp. The bundled universe is intentionally smaller than the NIFTY 50; the API always returns observed and expected counts and never scales partial counts.

Corporate announcements require an authorized source and provenance reference. FII/DII flow requires an authorized institutional-flow adapter. Neither source is bundled, so both capabilities remain `UNAVAILABLE` with an explicit reason in demo mode. Demo mode never invents announcements, materiality, estimated financial impact, or institutional flows.

## Phase 5 news sources

News ingestion prioritizes official sources, then licensed providers, then explicitly labeled supplemental sources. Every record requires provider identity, source tier, stable source reference, publication time, receipt time, freshness, and quality. Executable or local URI schemes are rejected, full article text remains backend-only, and retrieved text is treated as inert untrusted data.

The repository contains the provider contract and an unavailable implementation but no authorized feed adapter or scraped fallback. `NEWS_PROVIDER_ENABLED=false` is therefore the safe default. Enabling news requires a named, authorized backend adapter; absent credentials or entitlements remain `UNAVAILABLE` and do not generate placeholder headlines.
