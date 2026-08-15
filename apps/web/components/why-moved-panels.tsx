import type {
  AttributionCapability,
  AttributionTimelineEvent,
  EvidenceQuality,
  RankedAttributionEvidence,
} from "@aurum/shared-types";
import { Panel, StatusBadge } from "@aurum/ui";
import {
  Activity,
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  CircleHelp,
  Clock3,
  DatabaseZap,
} from "lucide-react";

import { formatTimestamp } from "@/lib/format";

type Tone = "positive" | "warning" | "danger" | "info" | "muted";

export function evidenceQualityTone(quality: EvidenceQuality): Tone {
  if (quality === "HIGH") return "positive";
  if (quality === "MEDIUM") return "info";
  if (quality === "LOW") return "warning";
  return "danger";
}

function evidenceTone(evidence: RankedAttributionEvidence): Tone {
  if (evidence.direction === "CONFLICTS_MOVE") return "danger";
  if (evidence.category === "PRIMARY_DRIVER") return "positive";
  if (evidence.category === "TECHNICAL_AMPLIFIER") return "info";
  return "warning";
}

function DriverRow({ evidence }: { evidence: RankedAttributionEvidence }) {
  const DirectionIcon = evidence.direction === "CONFLICTS_MOVE" ? ArrowDownRight : ArrowUpRight;
  return (
    <article className="why-driver-row">
      <span className={`why-driver-rank why-driver-rank--${evidenceTone(evidence)}`}>{evidence.rank}</span>
      <div className="why-driver-copy">
        <header><span>{evidence.claim_language}</span><StatusBadge tone={evidenceTone(evidence)}>{evidence.evidence_type.replaceAll("_", " ")}</StatusBadge></header>
        <strong>{evidence.title}</strong>
        <p>{evidence.detail}</p>
        <footer><span><DirectionIcon size={11} /> {evidence.direction.replaceAll("_", " ")}</span><span>{formatTimestamp(evidence.observed_at)}</span><span>{evidence.source}</span></footer>
      </div>
      <div className="why-driver-score"><strong>{evidence.score}</strong><small>EVIDENCE<br />SCORE</small></div>
    </article>
  );
}

export function PrimaryDriverPanel({ evidence }: { evidence: RankedAttributionEvidence | null }) {
  return (
    <Panel className="why-primary-panel">
      <header className="panel-heading"><div><Activity size={16} /><span>PRIMARY DRIVER</span></div><StatusBadge tone={evidence ? "positive" : "danger"}>{evidence ? "EVIDENCE BACKED" : "UNAVAILABLE"}</StatusBadge></header>
      {evidence ? <DriverRow evidence={evidence} /> : (
        <div className="why-primary-empty"><CircleHelp size={22} /><div><strong>No evidence-backed primary driver</strong><p>Available market-internal evidence can describe how the move developed, but unavailable macro, news, corporate, or flow feeds prevent a defensible causal attribution.</p></div></div>
      )}
    </Panel>
  );
}

export function EvidenceGroup({
  title,
  evidence,
  empty,
}: {
  title: string;
  evidence: RankedAttributionEvidence[];
  empty: string;
}) {
  return (
    <Panel className="why-evidence-panel">
      <header className="panel-heading"><div><DatabaseZap size={16} /><span>{title}</span></div><StatusBadge tone={evidence.length ? "info" : "muted"}>{evidence.length}</StatusBadge></header>
      {evidence.length ? <div className="why-driver-list">{evidence.slice(0, 6).map((item) => <DriverRow evidence={item} key={item.id} />)}{evidence.length > 6 ? <div className="why-more-evidence">Showing the 6 strongest of {evidence.length} ranked items.</div> : null}</div> : <div className="why-empty-group">{empty}</div>}
    </Panel>
  );
}

export function AttributionTimeline({ timeline }: { timeline: AttributionTimelineEvent[] }) {
  return (
    <Panel className="why-timeline-panel">
      <header className="panel-heading"><div><Clock3 size={16} /><span>EVENT TIMELINE</span></div><StatusBadge tone={timeline.length ? "info" : "muted"}>{timeline.length} EVENTS</StatusBadge></header>
      {timeline.length ? <div className="why-timeline">{timeline.map((event) => (
        <article key={event.id}>
          <time>{formatTimestamp(event.occurred_at)}</time>
          <i />
          <div><header><span>{event.event_type.replaceAll("_", " ")}</span><strong>{event.importance}</strong></header><h4>{event.title}</h4><p>{event.detail}</p><small>{event.source} · {event.quality}</small></div>
        </article>
      ))}</div> : <div className="why-empty-group why-empty-group--timeline">No validated events occurred inside this selected price window.</div>}
    </Panel>
  );
}

export function CapabilityMatrix({ capabilities }: { capabilities: AttributionCapability[] }) {
  return (
    <Panel className="why-capability-panel">
      <header className="panel-heading"><div><DatabaseZap size={16} /><span>EVIDENCE COVERAGE</span></div><span className="why-capability-note">MISSING FEEDS EARN NO CONFIDENCE</span></header>
      <div className="why-capability-grid">{capabilities.map((item) => (
        <article key={item.capability}>
          <header><strong>{item.capability.replaceAll("_", " ")}</strong><StatusBadge tone={item.availability === "AVAILABLE" ? "positive" : item.availability === "PARTIAL" ? "warning" : "danger"}>{item.availability}</StatusBadge></header>
          <div><span>WEIGHT</span><strong>{item.weight}</strong></div>
          <p>{item.reason ?? `${item.source ?? "Deterministic engine"} · ${item.freshness}`}</p>
        </article>
      ))}</div>
    </Panel>
  );
}

export function AttributionLimitations({ limitations }: { limitations: string[] }) {
  if (!limitations.length) return null;
  return <div className="why-limitations"><AlertTriangle size={15} /><div><strong>DATA LIMITATIONS</strong>{limitations.map((item) => <span key={item}>{item}</span>)}</div></div>;
}
