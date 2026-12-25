"use client";

import type {
  AlertEvent,
  AlertEventFeed,
  AlertEventSummary,
  AlertSeverity,
  AlertSourceType,
  AlertStatus,
  MarketEvent,
} from "@aurum/shared-types";
import { Panel, StatusBadge } from "@aurum/ui";
import { Bell, CircleAlert } from "lucide-react";
import { useCallback, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { AlertCenterTable } from "@/components/alert-panels";
import { useMarketStream, type ConnectionState } from "@/hooks/use-market-stream";
import { apiRequest } from "@/lib/api";
import { formatTimestamp } from "@/lib/format";

type SourceFilter = "ALL" | AlertSourceType;
type StatusFilter = "ALL" | AlertStatus;

const PAGE_SIZE = 25;
const REFRESH_INTERVAL_MS = 15_000;

const SOURCE_FILTERS: SourceFilter[] = ["ALL", "NEWS", "SETUP"];
const STATUS_FILTERS: StatusFilter[] = ["ALL", "ACTIVE", "ACKNOWLEDGED", "DISMISSED"];

function connectionTone(state: ConnectionState): "positive" | "warning" | "danger" {
  if (state === "connected") return "positive";
  if (state === "connecting" || state === "reconnecting") return "warning";
  return "danger";
}

export function AlertsDashboard() {
  const [source, setSource] = useState<SourceFilter>("ALL");
  const [status, setStatus] = useState<StatusFilter>("ALL");
  const [selectedSeverity, setSelectedSeverity] = useState<AlertSeverity | "ALL">("ALL");
  const [offset, setOffset] = useState(0);
  const queryClient = useQueryClient();

  const feedPath = useMemo(() => {
    const query = new URLSearchParams();
    if (source !== "ALL") query.set("source_type", source);
    if (status !== "ALL") query.set("status", status);
    if (selectedSeverity !== "ALL") query.set("severity", selectedSeverity);
    query.set("limit", String(PAGE_SIZE));
    query.set("offset", String(offset));
    const suffix = query.toString();
    return `/alerts${suffix ? `?${suffix}` : ""}`;
  }, [source, status, selectedSeverity, offset]);

  const feedQuery = useQuery({
    queryKey: ["alerts", "feed", source, status, selectedSeverity, offset],
    refetchInterval: REFRESH_INTERVAL_MS,
    queryFn: () => apiRequest<AlertEventFeed>(feedPath),
  });
  const summaryQuery = useQuery({
    queryKey: ["alerts", "summary"],
    refetchInterval: REFRESH_INTERVAL_MS,
    queryFn: () => apiRequest<AlertEventSummary>("/alerts/summary"),
  });

  const handleEvent = useCallback(
    (event: MarketEvent) => {
      if (event.type === "alert.event" || event.type === "connection.ready") {
        void queryClient.invalidateQueries({ queryKey: ["alerts"] });
      }
    },
    [queryClient],
  );
  const connection = useMarketStream(["*"], handleEvent);

  const invalidateAlerts = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: ["alerts"] });
  }, [queryClient]);

  const actionMutation = useMutation({
    mutationFn: ({ alert, action }: { alert: AlertEvent; action: "acknowledge" | "dismiss" }) =>
      apiRequest<AlertEvent>(`/alerts/${alert.id}/${action}`, { method: "POST" }),
    onSettled: invalidateAlerts,
  });

  const summary = summaryQuery.data;
  const feed = feedQuery.data;

  const hasFilters = source !== "ALL" || status !== "ALL" || selectedSeverity !== "ALL";

  return (
    <div className="alerts-dashboard">
      <header className="page-header alerts-page-header">
        <div>
          <span className="eyebrow">MARKET WORKSPACE / ALERT CENTER</span>
          <h1>Alert center</h1>
          <p>Review setup transitions and high-impact news, with source evidence and shared review status.</p>
        </div>
        <div className="page-header__status">
          <StatusBadge tone="info">SHARED WORKSPACE</StatusBadge>
          <StatusBadge tone={connectionTone(connection)}>{connection.toUpperCase()}</StatusBadge>
        </div>
      </header>

      {feedQuery.isError || summaryQuery.isError ? (
        <div className="service-error">
          <CircleAlert size={20} />
          <div>
            <strong>Alert center temporarily unavailable</strong>
            <span>{feed ? "Showing the last retrieved alerts. Refresh to check for updates." : "Alerts could not be loaded. Try refreshing."}</span>
            <button onClick={invalidateAlerts} type="button">Retry</button>
          </div>
        </div>
      ) : null}

      {actionMutation.isError ? (
        <div className="service-error" role="alert">
          <CircleAlert size={20} />
          <div><strong>Alert action failed</strong><span>{actionMutation.error.message}</span></div>
        </div>
      ) : null}

      <Panel className="alert-summary-strip">
        <div className="alert-summary-strip__identity">
          <span><Bell size={18} /></span>
          <div>
            <strong>Operator alert feed</strong>
            <small>SETUP + NEWS SIGNALS</small>
          </div>
        </div>
        <div><span>TOTAL</span><strong>{summary?.total ?? "—"}</strong><small>retained events</small></div>
        <div><span>ACTIVE</span><strong className="text-warning">{summary?.active ?? "—"}</strong><small>needs review</small></div>
        <div><span>ACKNOWLEDGED</span><strong className="text-positive">{summary?.acknowledged ?? "—"}</strong><small>marked seen</small></div>
        <div><span>DISMISSED</span><strong>{summary?.dismissed ?? "—"}</strong><small>cleared</small></div>
        <div><span>LAST EVENT</span><strong>{formatTimestamp(summary?.most_recent_at, { timeOnly: true })}</strong><small>most recent</small></div>
      </Panel>

      <Panel className="alert-filter-panel">
        <div className="alert-filter-group">
          <span>SOURCE</span>
          {SOURCE_FILTERS.map((item) => (
            <button aria-pressed={source === item} key={item} onClick={() => { setSource(item); setOffset(0); }} type="button">{item}</button>
          ))}
        </div>
        <div className="alert-filter-group">
          <span>STATUS</span>
          {STATUS_FILTERS.map((item) => (
            <button aria-pressed={status === item} key={item} onClick={() => { setStatus(item); setOffset(0); }} type="button">{item}</button>
          ))}
        </div>
        <div className="alert-filter-group">
          <span>SEVERITY</span>
          {(["ALL", "HIGH", "MEDIUM", "LOW"] as const).map((item) => (
            <button aria-pressed={selectedSeverity === item} key={item} onClick={() => { setSelectedSeverity(item); setOffset(0); }} type="button">{item}</button>
          ))}
        </div>
        {hasFilters ? (
          <button
            className="alert-filter-reset"
            onClick={() => {
              setSource("ALL");
              setStatus("ALL");
              setSelectedSeverity("ALL");
              setOffset(0);
            }}
            type="button"
          >
            Reset
          </button>
        ) : null}
      </Panel>

      <AlertCenterTable
        feed={feed}
        loading={feedQuery.isPending}
        pending={actionMutation.isPending}
        onAcknowledge={(alert) => actionMutation.mutate({ alert, action: "acknowledge" })}
        onDismiss={(alert) => actionMutation.mutate({ alert, action: "dismiss" })}
      />

      <nav className="alert-pagination" aria-label="Alert pages">
        <button type="button" disabled={offset === 0 || feedQuery.isFetching}
          onClick={() => setOffset(Math.max(0, offset - (feed?.limit ?? PAGE_SIZE)))}>Previous</button>
        <span>{feed ? `${feed.alerts.length ? offset + 1 : 0}–${offset + feed.alerts.length} of ${feed.total}` : "Loading alerts…"}</span>
        <button type="button" disabled={!feed || offset + feed.alerts.length >= feed.total || feedQuery.isFetching}
          onClick={() => setOffset(offset + (feed?.limit ?? PAGE_SIZE))}>Next</button>
      </nav>
      <p className="alert-refresh-note">New events and review changes refresh automatically. Scheduled alerts are checked every 15 seconds. Review actions apply to everyone in this workspace.</p>

      <Panel className="boundary-panel alerts-boundary">
        <div className="boundary-panel__icon"><CircleAlert size={18} /></div>
        <div>
          <span className="eyebrow">SIGNAL BOUNDARY</span>
          <h3>Alerts surface signals, not instructions</h3>
          <p>Each alert points at an evidence-bearing source record. A setup reaching READY or a high-impact news event is a cue to review normalized evidence — not a trade signal or a recommendation.</p>
        </div>
      </Panel>
    </div>
  );
}
