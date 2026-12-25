import type { AlertEvent, AlertEventFeed, AlertSeverity, AlertStatus } from "@aurum/shared-types";
import { Panel, StatusBadge } from "@aurum/ui";
import Link from "next/link";
import { Bell, Check, CircleAlert } from "lucide-react";

import { formatTimestamp } from "@/lib/format";

type BadgeTone = "positive" | "warning" | "danger" | "info" | "muted";

export function alertSeverityTone(severity: AlertSeverity): BadgeTone {
  if (severity === "HIGH") return "danger";
  if (severity === "MEDIUM") return "warning";
  return "info";
}

export function alertStatusTone(status: AlertStatus): BadgeTone {
  if (status === "ACTIVE") return "warning";
  if (status === "ACKNOWLEDGED") return "positive";
  return "muted";
}

export function alertSourceTypeTone(sourceType: AlertEvent["source_type"]): BadgeTone {
  return sourceType === "SETUP" ? "info" : "positive";
}

function label(value: string): string {
  return value.replaceAll("_", " ");
}

export function AlertEventRow({
  alert,
  onAcknowledge,
  onDismiss,
  pending = false,
}: {
  alert: AlertEvent;
  onAcknowledge?: (alert: AlertEvent) => void;
  onDismiss?: (alert: AlertEvent) => void;
  pending?: boolean;
}) {
  const actionable = alert.status !== "DISMISSED";
  return (
    <div className="alert-row" data-alert-id={alert.id}>
      <StatusBadge tone={alertSourceTypeTone(alert.source_type)}>{alert.source_type}</StatusBadge>
      <div className="alert-row__body">
        <strong>{alert.instrument ? `${alert.instrument} · ` : ""}{label(alert.alert_type)}</strong>
        <span>{alert.title}</span>
        <small>{alert.message}</small>
        <div className="alert-row__provenance">
          <StatusBadge tone={alert.freshness === "HISTORICAL" ? "warning" : "muted"}>{alert.freshness}</StatusBadge>
          <small>{alert.quality} · at trigger</small>
          <Link href={alert.source_type === "SETUP" ? "/scanner" : "/news"}>Review {alert.source_type === "SETUP" ? "setups" : "news"}</Link>
        </div>
      </div>
      <StatusBadge tone={alertSeverityTone(alert.severity)}>{alert.severity}</StatusBadge>
      <StatusBadge tone={alertStatusTone(alert.status)}>{alert.status}</StatusBadge>
      <span className="alert-row__time">{formatTimestamp(alert.triggered_at)}</span>
      {actionable ? (
        <div className="alert-row__actions">
          {onAcknowledge && alert.status === "ACTIVE" ? (
            <button disabled={pending} aria-label={`Acknowledge ${alert.alert_type}`} onClick={() => onAcknowledge(alert)} type="button">
              <Check size={14} /> Ack
            </button>
          ) : null}
          {onDismiss ? (
            <button disabled={pending} aria-label={`Dismiss ${alert.alert_type}`} onClick={() => onDismiss(alert)} type="button">
              <CircleAlert size={14} /> Dismiss
            </button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

export function AlertCenterTable({
  feed,
  loading = false,
  onAcknowledge,
  onDismiss,
  pending = false,
}: {
  feed: AlertEventFeed | undefined;
  loading?: boolean;
  onAcknowledge?: (alert: AlertEvent) => void;
  onDismiss?: (alert: AlertEvent) => void;
  pending?: boolean;
}) {
  return (
    <Panel className="alert-table-panel">
      <div className="panel-heading panel-heading--compact">
        <div>
          <span className="eyebrow">RECORDED OPERATOR EVENTS</span>
          <h2>Alert events</h2>
        </div>
        <div className="alert-heading-status">
          <Bell size={14} />
          <span>{feed?.total ?? "—"} total</span>
        </div>
      </div>
      <div className="alert-table-scroll">
        {loading ? <div className="alert-empty" role="status">Loading alert events…</div> : feed && feed.alerts.length === 0 ? (
          <div className="alert-empty">No alert events match the current filters.</div>
        ) : (
          (feed?.alerts ?? []).map((alert) => (
            <AlertEventRow
              alert={alert}
              key={alert.id}
              onAcknowledge={onAcknowledge}
              onDismiss={onDismiss}
              pending={pending}
            />
          ))
        )}
      </div>
    </Panel>
  );
}
