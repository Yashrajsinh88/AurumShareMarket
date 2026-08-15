import type { RuntimeHealth } from "@aurum/shared-types";
import { Panel, StatusBadge } from "@aurum/ui";
import { Activity, Gauge, Network, RotateCcw } from "lucide-react";

function tone(status: string): "positive" | "warning" | "danger" | "muted" {
  if (["READY", "OPERATIONAL"].includes(status)) return "positive";
  if (["DEGRADED"].includes(status)) return "warning";
  if (["NOT_READY", "UNAVAILABLE"].includes(status)) return "danger";
  return "muted";
}

function uptime(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m`;
  const hours = Math.floor(minutes / 60);
  return `${hours}h ${minutes % 60}m`;
}

export function RuntimeOperationsPanel({ runtime }: { runtime: RuntimeHealth }) {
  return (
    <Panel className="runtime-panel">
      <div className="panel-heading">
        <div><span className="eyebrow">PHASE 9 / RUNTIME</span><h2>Production controls</h2></div>
        <StatusBadge tone={tone(runtime.status)}>{runtime.status}</StatusBadge>
      </div>
      <div className="runtime-summary">
        <div><Activity size={16} /><span>Uptime</span><strong>{uptime(runtime.uptime_seconds)}</strong></div>
        <div><Gauge size={16} /><span>Rate limits</span><strong>{runtime.rate_limit_backend.toUpperCase()}</strong></div>
        <div><Network size={16} /><span>Provider route</span><strong>{runtime.active_provider}</strong></div>
        <div><RotateCcw size={16} /><span>Reconnects / failovers</span><strong>{runtime.stream_reconnect_count} / {runtime.provider_failover_count}</strong></div>
      </div>
      <div className="runtime-components" role="list" aria-label="Runtime components">
        {runtime.components.map((component) => (
          <div key={component.name} role="listitem">
            <span><strong>{component.name.replaceAll("_", " ")}</strong><small>{component.detail ?? (component.required ? "Required dependency" : "Optional dependency")}</small></span>
            <span>{component.latency_ms === null ? "--" : `${component.latency_ms}ms`}</span>
            <StatusBadge tone={tone(component.status)}>{component.status}</StatusBadge>
          </div>
        ))}
      </div>
    </Panel>
  );
}
