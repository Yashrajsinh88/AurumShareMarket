import type {
  SetupCandidate,
  SetupDirection,
  SetupScanFeed,
  SetupStatus,
} from "@aurum/shared-types";
import { Panel, StatusBadge } from "@aurum/ui";
import { AlertTriangle, Crosshair, Layers3, ShieldAlert } from "lucide-react";

import { formatPrice, formatTimestamp } from "@/lib/format";

type BadgeTone = "positive" | "warning" | "danger" | "info" | "muted";

export function setupStatusTone(status: SetupStatus): BadgeTone {
  if (status === "READY") return "positive";
  if (status === "FORMING") return "info";
  if (status === "INVALIDATED") return "danger";
  return "warning";
}

export function setupDirectionTone(direction: SetupDirection): BadgeTone {
  if (direction === "BULLISH") return "positive";
  if (direction === "BEARISH") return "danger";
  return "muted";
}

function label(value: string): string {
  return value.replaceAll("_", " ");
}

function CandidateRow({
  candidate,
  selected,
  onSelect,
}: {
  candidate: SetupCandidate;
  selected: boolean;
  onSelect: (candidate: SetupCandidate) => void;
}) {
  return (
    <button
      aria-pressed={selected}
      className={selected ? "setup-row setup-row--selected" : "setup-row"}
      onClick={() => onSelect(candidate)}
      type="button"
    >
      <strong className="setup-rank">#{candidate.rank ?? "—"}</strong>
      <span className="setup-instrument">
        <strong>{candidate.symbol}</strong>
        <small>{candidate.display_name}</small>
      </span>
      <StatusBadge tone={candidate.market === "GOLD" ? "warning" : "info"}>
        {candidate.market}
      </StatusBadge>
      <StatusBadge tone={setupStatusTone(candidate.status)}>{candidate.status}</StatusBadge>
      <StatusBadge tone={setupDirectionTone(candidate.direction)}>{candidate.direction}</StatusBadge>
      <span className="setup-type">{label(candidate.setup_type)}</span>
      <span className="setup-score">
        <strong>{candidate.setup_quality}</strong>
        <span><i style={{ width: `${candidate.setup_quality}%` }} /></span>
        <small>of 100</small>
      </span>
      <span className="setup-completeness">
        <strong>{candidate.evidence_completeness}%</strong>
        <small>evidence</small>
      </span>
    </button>
  );
}

export function SetupScannerTable({
  feed,
  selected,
  onSelect,
}: {
  feed: SetupScanFeed | undefined;
  selected: SetupCandidate | undefined;
  onSelect: (candidate: SetupCandidate) => void;
}) {
  return (
    <Panel className="setup-table-panel">
      <div className="panel-heading panel-heading--compact">
        <div><span className="eyebrow">DETERMINISTIC RANKING</span><h2>Setup candidates</h2></div>
        <div className="setup-heading-status"><Layers3 size={14} /><span>{feed?.total ?? 0} visible</span></div>
      </div>
      <div className="setup-table-scroll">
        <div className="setup-table">
          <div className="setup-row setup-row--head">
            <span>Rank</span><span>Instrument</span><span>Market</span><span>Status</span>
            <span>Direction</span><span>Setup</span><span>Setup quality</span><span>Completeness</span>
          </div>
          {feed?.candidates.map((candidate) => (
            <CandidateRow
              candidate={candidate}
              key={candidate.id}
              onSelect={onSelect}
              selected={selected?.id === candidate.id}
            />
          ))}
          {feed && feed.candidates.length === 0 ? (
            <div className="setup-empty"><AlertTriangle size={15} />No candidate matches the active evidence filters.</div>
          ) : null}
          {!feed ? <div className="setup-empty"><AlertTriangle size={15} />SETUP SCAN UNAVAILABLE</div> : null}
        </div>
      </div>
    </Panel>
  );
}

function EvidenceBreakdown({ candidate }: { candidate: SetupCandidate }) {
  return (
    <div className="setup-components">
      {candidate.components.map((component) => (
        <article key={component.key}>
          <header>
            <span>{component.label}<small>{component.weight}% weight</small></span>
            <strong>{component.raw_score ?? "—"}</strong>
          </header>
          <div className="setup-component-track">
            <i style={{ width: `${component.raw_score ?? 0}%` }} />
          </div>
          <p>{component.evidence[0] ?? component.limitations[0] ?? "Evidence unavailable."}</p>
          <StatusBadge tone={component.availability === "AVAILABLE" ? "positive" : component.availability === "PARTIAL" ? "warning" : "danger"}>{component.availability}</StatusBadge>
        </article>
      ))}
    </div>
  );
}

export function SetupCandidateDetail({ candidate }: { candidate: SetupCandidate | undefined }) {
  if (!candidate) {
    return (
      <Panel className="setup-detail-panel setup-detail-empty">
        <Crosshair size={22} /><strong>Select a ranked setup</strong>
        <span>Its confirmation, invalidation, counter-thesis, and weighted evidence will appear here.</span>
      </Panel>
    );
  }
  return (
    <Panel className="setup-detail-panel">
      <header className="setup-detail-header">
        <div>
          <span className="eyebrow">#{candidate.rank} / {candidate.market} / {candidate.scoring_profile}</span>
          <h2>{candidate.symbol} <small>{candidate.display_name}</small></h2>
          <span>{label(candidate.setup_type)} · {formatPrice(candidate.price, candidate.market === "INDIA" ? "INR" : "USD")}</span>
        </div>
        <div><StatusBadge tone={setupStatusTone(candidate.status)}>{candidate.status}</StatusBadge><StatusBadge tone={setupDirectionTone(candidate.direction)}>{candidate.direction}</StatusBadge></div>
      </header>
      <section aria-label="Confirmed price levels" className="setup-levels">
        <div><span>CURRENT OBSERVED PRICE</span><strong>{formatPrice(candidate.price, candidate.market === "INDIA" ? "INR" : "USD")}</strong><small>{candidate.freshness} · {formatTimestamp(candidate.as_of)}</small></div>
        {(["UPSIDE", "DOWNSIDE"] as const).map((side) => {
          const level = candidate.reference_levels.find((item) => item.role === side);
          return <div key={side}><span>CONFIRMED {side} LEVEL</span><strong>{level ? formatPrice(level.value, candidate.market === "INDIA" ? "INR" : "USD") : "UNAVAILABLE"}</strong><small>{level ? `${label(level.label)} · ${level.timeframe}` : "No validated structural level"}</small></div>;
        })}
      </section>
      <p className="setup-level-guidance">{candidate.status === "READY" ? "Trigger confirmed. Review the exact condition and invalidation below before acting." : "No entry is confirmed. Wait for the stated condition; these are structural reference levels, not automatic orders."}</p>
      <div className="setup-detail-kpis">
        <div><span>SETUP QUALITY</span><strong>{candidate.setup_quality}<small>/100</small></strong></div>
        <div><span>EVIDENCE COMPLETE</span><strong>{candidate.evidence_completeness}<small>%</small></strong></div>
        <div><span>ACTION LABEL</span><strong>{candidate.action_label ? label(candidate.action_label) : "DISABLED"}</strong></div>
        <div><span>AS OF</span><strong>{formatTimestamp(candidate.as_of)}</strong></div>
      </div>
      <section className="setup-thesis-grid">
        <article><span className="eyebrow">WHY IT RANKS HERE</span><ul>{candidate.why.map((item) => <li key={item}>{item}</li>)}</ul></article>
        <article><span className="eyebrow">CONFIRMATION</span><ul>{candidate.confirmation.length ? candidate.confirmation.map((item) => <li key={item}>{item}</li>) : <li>No confirmed trigger is available; retain WAIT.</li>}</ul></article>
        <article><span className="eyebrow">INVALIDATION</span><ul>{candidate.invalidation.length ? candidate.invalidation.map((item) => <li key={item}>{item}</li>) : <li>Structural invalidation level is unavailable.</li>}</ul></article>
        <article className="setup-counter"><span className="eyebrow">COUNTER-THESIS</span><p>{candidate.counter_thesis}</p></article>
      </section>
      <div className="panel-heading panel-heading--compact setup-evidence-heading">
        <div><span className="eyebrow">WEIGHTED INPUTS</span><h2>Evidence breakdown</h2></div>
        <span>No missing component is renormalized</span>
      </div>
      <EvidenceBreakdown candidate={candidate} />
      <footer className="setup-risk-footer">
        <ShieldAlert size={15} />
        <div><strong>Risk and data boundary</strong><span>{candidate.risks[0] ?? candidate.limitations[0] ?? "No additional risk text was supplied."}</span></div>
      </footer>
    </Panel>
  );
}
