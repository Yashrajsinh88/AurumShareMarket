"use client";

import type { IndiaMarketState, MarketEvent, MarketStructureSnapshot } from "@aurum/shared-types";
import { Panel, StatusBadge } from "@aurum/ui";
import { useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleAlert, DatabaseZap, Radio, ShieldCheck } from "lucide-react";
import { useCallback } from "react";

import {
  IndiaBreadthPanel,
  IndiaIndexCard,
  IndiaOfficialContextPanel,
  RelativeStrengthPanel,
  SectorRotationPanel,
  indiaAvailabilityTone,
} from "@/components/india-panels";
import { useMarketStream, type ConnectionState } from "@/hooks/use-market-stream";
import { useMarketMode } from "@/hooks/use-market-mode";
import { apiRequest } from "@/lib/api";
import { formatTimestamp } from "@/lib/format";

function connectionTone(state: ConnectionState): "positive" | "warning" | "danger" {
  if (state === "connected") return "positive";
  if (state === "connecting" || state === "reconnecting") return "warning";
  return "danger";
}

export function IndiaDashboard() {
  const queryClient = useQueryClient();
  const { label: modeLabel } = useMarketMode();
  const indiaQuery = useQuery({
    queryKey: ["india", "state"],
    queryFn: () => apiRequest<IndiaMarketState>("/india/state"),
  });
  const handleEvent = useCallback((event: MarketEvent) => {
    if (event.type.startsWith("india.")) {
      void queryClient.invalidateQueries({ queryKey: ["india"] });
    }
  }, [queryClient]);
  const connection = useMarketStream(["NIFTY", "BANKNIFTY"], handleEvent);
  const structureQueries = useQueries({
    queries: ["NIFTY", "BANKNIFTY"].map((symbol) => ({
      queryKey: ["structure", symbol, "5m"],
      queryFn: () => apiRequest<MarketStructureSnapshot>(`/structure/${symbol}?timeframe=5m`),
      refetchInterval: 60_000,
    })),
  });
  const state = indiaQuery.data;

  return (
    <div className="india-dashboard">
      <header className="page-header india-page-header">
        <div>
          <span className="eyebrow">MARKET WORKSPACE / INDIA INTELLIGENCE</span>
          <h1>India intelligence</h1>
          <p>Index structure, observed breadth, sector leadership, and stock relative strength.</p>
        </div>
        <div className="page-header__status">
          <StatusBadge tone="info">ENGINE V{state?.engine_version ?? "4.0.0"}</StatusBadge>
          <StatusBadge tone="warning">{modeLabel}</StatusBadge>
          <StatusBadge tone={connectionTone(connection)}>{connection.toUpperCase()}</StatusBadge>
        </div>
      </header>

      {indiaQuery.isError ? (
        <div className="service-error"><CircleAlert size={20} /><div><strong>India intelligence temporarily unavailable</strong><span>No index, breadth, or sector state has been substituted. Confirm API, database, and engine startup health.</span></div></div>
      ) : null}

      <Panel className="india-market-strip">
        <div><span>CANONICAL STATE</span><StatusBadge tone={state?.available ? "positive" : "danger"}>{state?.available ? "AVAILABLE" : "UNAVAILABLE"}</StatusBadge></div>
        <div><span>UNIVERSE COVERAGE</span><strong>{state ? `${state.universe.available_count} / ${state.universe.expected_count}` : "UNAVAILABLE"}</strong><small>{state?.universe.availability ?? "NO STATE"}</small></div>
        <div><span>BREADTH</span><strong>{state?.breadth.label.replaceAll("_", " ") ?? "UNAVAILABLE"}</strong><small>{state?.breadth.coverage_percent ?? "--"}% coverage</small></div>
        <div><span>SECTOR LEADER</span><strong>{state?.sector_rotation.strongest ?? "UNAVAILABLE"}</strong><small>{state?.sector_rotation.ranked_sectors ?? 0} sectors ranked</small></div>
        <div><span>AS OF</span><strong>{formatTimestamp(state?.as_of)}</strong><small>{state?.freshness ?? "UNAVAILABLE"} / {state?.quality ?? "UNAVAILABLE"}</small></div>
      </Panel>

      <section className="india-index-grid">
        {state ? (
          <>
            <IndiaIndexCard index={state.indices.nifty} structure={structureQueries[0].data} />
            <IndiaIndexCard index={state.indices.banknifty} structure={structureQueries[1].data} />
          </>
        ) : <div className="india-index-loading">LOADING VALIDATED INDEX STATE...</div>}
      </section>

      <section className="india-intelligence-grid">
        <IndiaBreadthPanel breadth={state?.breadth} />
        <SectorRotationPanel rotation={state?.sector_rotation} />
      </section>

      <RelativeStrengthPanel snapshots={state?.relative_strength ?? []} />
      <IndiaOfficialContextPanel corporate={state?.corporate_events} flow={state?.fii_dii} />

      <Panel className="boundary-panel india-boundary">
        <div className="boundary-panel__icon"><ShieldCheck size={18} /></div>
        <div>
          <span className="eyebrow">PROVENANCE & SCOPE BOUNDARY</span>
          <h3>Observed coverage is not the full NIFTY 50</h3>
          <p>{state?.limitations.join(" ") ?? "The India universe is a limited watchlist. Official announcements and FII/DII flow remain unavailable until authorized sources are configured."}</p>
        </div>
        <div className="india-boundary__status">
          <StatusBadge tone={state ? indiaAvailabilityTone(state.universe.availability) : "muted"}>{state?.universe.availability ?? "UNAVAILABLE"}</StatusBadge>
          <span><DatabaseZap size={14} /> {state?.freshness ?? "UNAVAILABLE"}</span>
          <span><Radio size={14} /> {connection.toUpperCase()}</span>
        </div>
      </Panel>
    </div>
  );
}
