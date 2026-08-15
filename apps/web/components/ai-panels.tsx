import type { AIChatResponse, AICitation, AIHistoryItem } from "@aurum/shared-types";
import { Panel, StatusBadge } from "@aurum/ui";
import {
  Activity,
  BookOpenCheck,
  CheckCircle2,
  CircleHelp,
  Database,
  GitBranch,
  ShieldAlert,
  Sparkles,
  Wrench,
} from "lucide-react";

import { formatTimestamp } from "@/lib/format";

function readable(value: string): string {
  return value.replaceAll("_", " ");
}

function cleanNumbers(value: string): string {
  return value
    .replace(/-?\d+\.\d{5,}/g, (raw) => {
      const numeric = Number(raw);
      if (!Number.isFinite(numeric)) return raw;
      const magnitude = Math.abs(numeric);
      const rounded = magnitude > 0 && magnitude < 0.001
        ? numeric.toPrecision(4)
        : numeric.toFixed(4);
      return rounded;
    })
    .replace(/(\d+\.\d*?[1-9])0+\b/g, "$1")
    .replace(/(\d+)\.0+\b/g, "$1");
}

function claimTone(claim: string): "positive" | "info" | "warning" | "muted" {
  if (claim === "FACT") return "positive";
  if (claim === "INFERENCE") return "info";
  if (claim === "SCENARIO") return "warning";
  return "muted";
}

function CitationChips({ citations, ids }: { citations: AICitation[]; ids: string[] }) {
  const selected = citations.filter((item) => ids.includes(item.id));
  if (!selected.length) return null;
  return (
    <div className="ai-citation-chips" aria-label="Section sources">
      {selected.map((item) => <span key={item.id}><Database size={11} />{item.source}</span>)}
    </div>
  );
}

function CaseCard({ label, text, tone }: { label: string; text: string | null; tone: string }) {
  if (!text) return null;
  return <article className={`ai-case ai-case--${tone}`}><span>{label}</span><p>{cleanNumbers(text)}</p></article>;
}

function EvidenceList({ empty, items, title }: { empty: string; items: string[]; title: string }) {
  return (
    <div className="ai-evidence-list">
      <span>{title}</span>
      {items.length ? <ul>{items.map((item) => <li key={item}>{cleanNumbers(item)}</li>)}</ul> : <p>{empty}</p>}
    </div>
  );
}

export function AIAnswerPanel({ answer }: { answer: AIChatResponse }) {
  return (
    <article className="ai-answer" aria-label="Market analyst response">
      <div className="ai-answer__question"><CircleHelp size={15} /><span>{answer.question}</span></div>
      <Panel className="ai-answer__body">
        <header className="ai-answer__header">
          <div className="ai-answer__mark"><Sparkles size={18} /></div>
          <div><span className="eyebrow">AURUM ANALYST / {readable(answer.intent)}</span><h2>{cleanNumbers(answer.summary)}</h2><p>{answer.instrument ?? answer.scope} · as of {formatTimestamp(answer.as_of)}</p></div>
          <div className="ai-answer__badges"><StatusBadge tone={answer.provider_status === "AVAILABLE" ? "positive" : answer.provider_status === "ERROR" ? "danger" : "warning"}>{answer.provider_status === "AVAILABLE" ? "AI PROVIDER" : "DETERMINISTIC"}</StatusBadge><StatusBadge tone="info">{answer.evidence_quality} EVIDENCE</StatusBadge></div>
        </header>

        <div className="ai-verdict-strip">
          <div><span>MARKET STATE</span><strong>{readable(answer.market_state)}</strong></div>
          <div><span>ACTION</span><strong>{readable(answer.action)}</strong></div>
          <div><span>TOOLS USED</span><strong>{answer.tool_calls.filter((item) => item.succeeded).length}/{answer.tool_calls.length}</strong></div>
          <div><span>SOURCES</span><strong>{answer.citations.length}</strong></div>
        </div>

        <div className="ai-section-grid">
          {answer.sections.map((section) => (
            <section className="ai-section" key={`${section.key}-${section.summary}`}>
              <div><span>{section.title}</span><StatusBadge tone={claimTone(section.claim_type)}>{section.claim_type}</StatusBadge></div>
              <p>{cleanNumbers(section.summary)}</p>
              {section.bullets.length ? <ul>{section.bullets.map((item) => <li key={item}>{cleanNumbers(item)}</li>)}</ul> : null}
              <CitationChips citations={answer.citations} ids={section.citation_ids} />
            </section>
          ))}
        </div>

        {answer.bull_case || answer.bear_case || answer.range_case ? (
          <div className="ai-cases">
            <CaseCard label="BULL CASE" text={answer.bull_case} tone="bull" />
            <CaseCard label="BEAR CASE" text={answer.bear_case} tone="bear" />
            <CaseCard label="RANGE CASE" text={answer.range_case} tone="range" />
          </div>
        ) : null}

        <div className="ai-evidence-grid">
          <EvidenceList empty="No confirmation condition was returned." items={answer.confirmation} title="CONFIRMATION" />
          <EvidenceList empty="No explicit invalidation was returned." items={answer.invalidation} title="INVALIDATION" />
          <EvidenceList empty="No additional risk was reported." items={answer.risks} title="RISKS" />
          <EvidenceList empty="No additional watch item was returned." items={answer.what_to_watch} title="WATCH NEXT" />
        </div>

        <div className="ai-audit-grid">
          <section className="ai-source-register">
            <div className="ai-subheading"><BookOpenCheck size={15} /><span>SOURCE REFERENCES</span></div>
            {answer.citations.map((item) => <article key={item.id}><div><strong>{item.label}</strong><StatusBadge tone={item.quality === "VALID" ? "positive" : "warning"}>{item.freshness}</StatusBadge></div><p>{item.source} · {formatTimestamp(item.as_of)}</p><code>{item.source_reference}</code></article>)}
          </section>
          <section className="ai-tool-register">
            <div className="ai-subheading"><Wrench size={15} /><span>TOOL AUDIT</span></div>
            {answer.tool_calls.map((item) => <article key={`${item.name}-${item.observed_at}`}><span className={item.succeeded ? "tool-state tool-state--ok" : "tool-state tool-state--error"}>{item.succeeded ? <CheckCircle2 size={13} /> : <ShieldAlert size={13} />}</span><div><strong>{readable(item.name)}</strong><p>{formatTimestamp(item.observed_at)}{item.error ? ` · ${item.error}` : ""}</p></div></article>)}
          </section>
        </div>

        <section className="ai-limitations">
          <div className="ai-subheading"><ShieldAlert size={15} /><span>DATA LIMITATIONS</span></div>
          {answer.data_limitations.length ? <ul>{answer.data_limitations.map((item) => <li key={item}>{cleanNumbers(item)}</li>)}</ul> : <p>No additional limitation was reported.</p>}
        </section>
        <footer className="ai-answer__disclaimer"><GitBranch size={14} /><span>{answer.disclaimer}</span></footer>
      </Panel>
    </article>
  );
}

export function AIHistoryPanel({ items }: { items: AIHistoryItem[] }) {
  return (
    <Panel className="ai-history-panel">
      <div className="ai-side-heading"><div><span className="eyebrow">AUDIT HISTORY</span><h3>Recent questions</h3></div><Activity size={17} /></div>
      {items.length ? <div className="ai-history-list">{items.slice(0, 8).map((item) => <article key={item.analysis_id}><span className="ai-history-list__dot" /><div><strong>{item.question}</strong><p>{readable(item.intent)} · {formatTimestamp(item.requested_at)}</p></div><StatusBadge tone={item.provider_status === "AVAILABLE" ? "positive" : "muted"}>{item.generation_mode === "AI_PROVIDER" ? "AI" : "DET"}</StatusBadge></article>)}</div> : <div className="ai-side-empty">Your audited questions will appear here.</div>}
    </Panel>
  );
}
