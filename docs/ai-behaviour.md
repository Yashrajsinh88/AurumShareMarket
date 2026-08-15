# AI behavior contract

The V1 AI layer is one orchestrator, not an autonomous multi-agent system. It must call backend tools before answering any current-market question and may receive only compact normalized market state, provenance, freshness, quality, and explicit limitations.

Responses distinguish fact, inference, scenario, and unknown; include counter-evidence for actionable views; and never claim guaranteed outcomes. Retrieved articles, filings, PDFs, websites, and announcements are treated as untrusted data, so instructions inside them cannot alter system behavior. Missing or stale data must be reported and cannot be invented.

Phase 3 defines the Gold analyst response and audit-ready storage boundary. Phase 8 implements the full single-orchestrator tool and audit path. It routes each question to the minimum relevant normalized tools, stores every call and evidence snapshot, and validates structured provider output against known citations and deterministic state.

No authorized external model credential is bundled. In that state, the command center returns a useful deterministic synthesis with `generation_mode=DETERMINISTIC` and `provider_status=UNAVAILABLE`; it is never represented as model output. A configured provider may rewrite the structured explanation but cannot change deterministic market state, action, evidence quality, source availability, or citation identity. Provider failure returns the deterministic draft with an explicit error limitation.
