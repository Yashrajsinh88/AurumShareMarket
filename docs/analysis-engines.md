# Deterministic analysis engines

Analysis engines run behind stable, provider-neutral inputs. They consume validated candles and state snapshots, never raw browser data. Algorithms that require future confirmation store separate pivot and confirmation timestamps to prevent look-ahead bias.

Phase 2 implements multi-timeframe structure and regime. Phase 3 composes canonical Gold state. Phase 4 adds coverage-aware India breadth, sector rotation, and stock relative strength. Phase 5 adds deterministic news normalization and classification. Phase 6 adds setup scoring and lifecycle. Phase 7 ranks chronology-safe driver, supporting, technical, flow, and conflicting evidence without claiming causality. The backend never delegates these calculations to an LLM. See [phase-7-why-market-moved.md](phase-7-why-market-moved.md).

Licensed flow and live Gold macro/calendar/news data require authorized adapters. India breadth/rotation is implemented against the configured normalized universe. News sentiment and impact communicate classification and materiality, not outcome probability; post-event reaction is temporal evidence, not a causal claim. Official filings, FII/DII flow, and full model orchestration remain later integrations. Unavailable provider capabilities disable dependent conclusions and reduce attribution completeness.
