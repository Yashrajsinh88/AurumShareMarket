"use client";

import type { SystemHealth } from "@aurum/shared-types";
import { Panel, StatusBadge } from "@aurum/ui";
import { useQuery } from "@tanstack/react-query";
import { Database, Network, RefreshCw } from "lucide-react";

import { apiRequest } from "@/lib/api";
import { formatTimestamp } from "@/lib/format";
import { RuntimeOperationsPanel } from "@/components/operations-panels";

function tone(status: string): "positive" | "warning" | "danger" | "muted" {
  if (status === "LIVE") return "positive";
  if (["HISTORICAL", "DELAYED", "EOD", "STALE"].includes(status)) return "warning";
  if (status === "UNAVAILABLE") return "danger";
  return "muted";
}

export function DataHealth() {
  const query = useQuery({
    queryKey: ["data-health"],
    queryFn: () => apiRequest<SystemHealth>("/system/data-health"),
    refetchInterval: 15_000,
  });
  return (
    <div>
      <header className="page-header">
        <div><span className="eyebrow">SYSTEM / DATA HEALTH</span><h1>Provider observability</h1><p>Freshness, latency, failures, and capability status from the backend source of truth.</p></div>
        <div className="page-header__status"><StatusBadge tone="warning">{query.data?.data_mode === "demo" ? "DEMO DATA" : query.data?.data_mode === "live" ? "LIVE SOURCE" : "MODE UNAVAILABLE"}</StatusBadge><StatusBadge tone={query.isError ? "danger" : "info"}>{query.isFetching ? "REFRESHING" : query.data?.status ?? "UNAVAILABLE"}</StatusBadge></div>
      </header>
      <section className="health-kpis">
        <Panel><Network size={18} /><span>WebSocket clients</span><strong>{query.data?.websocket_connections ?? "—"}</strong></Panel>
        <Panel><Database size={18} /><span>Registered sources</span><strong>{query.data?.sources.length ?? "—"}</strong></Panel>
        <Panel><RefreshCw size={18} /><span>Refresh cadence</span><strong>15s</strong></Panel>
      </section>
      {query.data?.runtime ? <RuntimeOperationsPanel runtime={query.data.runtime} /> : null}
      <Panel className="health-table-panel">
        <div className="panel-heading"><div><span className="eyebrow">PROVIDER MATRIX</span><h2>Source health</h2></div></div>
        {query.isError ? <div className="service-error"><Database size={20} /><div><strong>Health service unavailable</strong><span>No healthy state is being assumed.</span></div></div> : null}
        <div className="health-table" role="table" aria-label="Provider health">
          <div className="health-row health-row--head" role="row"><span>Provider</span><span>Capability</span><span>Status</span><span>Last update</span><span>Latency</span><span>Failures</span><span>Fallback</span></div>
          {query.data?.sources.map((source) => <div className="health-row" key={`${source.provider}:${source.capability}`} role="row"><span><strong>{source.provider}</strong><small>{source.message ?? "No diagnostic message"}</small></span><span>{source.capability}</span><span><StatusBadge tone={tone(source.status)}>{source.status}</StatusBadge></span><span>{formatTimestamp(source.last_update_at)}</span><span>{source.latency_ms === null ? "—" : `${source.latency_ms}ms`}</span><span>{source.consecutive_failures}</span><span>{source.details.data_mode === "demo" ? "None · labeled demo" : "None"}</span></div>)}
          {!query.data?.sources.length && !query.isError ? <div className="empty-row">Awaiting the first provider health observation.</div> : null}
        </div>
      </Panel>
    </div>
  );
}
