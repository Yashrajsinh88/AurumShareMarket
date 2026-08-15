"use client";

import type {
  Availability,
  NewsAlertFeed,
  NewsArticle,
  NewsFeed,
  NewsMateriality,
  NewsProviderCapability,
} from "@aurum/shared-types";
import { Panel, StatusBadge } from "@aurum/ui";
import { BellRing, CircleAlert, DatabaseZap, RadioTower, ShieldAlert } from "lucide-react";

import { formatTimestamp } from "@/lib/format";

type BadgeTone = "positive" | "warning" | "danger" | "info" | "muted";

export function newsAvailabilityTone(value: Availability): BadgeTone {
  if (value === "AVAILABLE") return "positive";
  if (value === "PARTIAL") return "warning";
  return "danger";
}

export function newsMaterialityTone(value: NewsMateriality): BadgeTone {
  if (value === "HIGH") return "danger";
  if (value === "MEDIUM") return "warning";
  if (value === "LOW") return "info";
  return "muted";
}

function signedPercent(value: string | null): string {
  if (value === null || Number.isNaN(Number(value))) return "NOT MEASURED";
  const number = Number(value);
  return `${number > 0 ? "+" : ""}${number.toFixed(2)}%`;
}

function affected(article: NewsArticle): string[] {
  return [...article.affected_assets, ...article.affected_sectors];
}

export function NewsFeedTable({ feed }: { feed: NewsFeed | undefined }) {
  return (
    <Panel className="news-feed-panel">
      <div className="panel-heading panel-heading--compact">
        <div><span className="eyebrow">NORMALIZED MARKET-IMPACT NEWS</span><h2>Source-backed event stream</h2></div>
        <div className="news-heading-status"><StatusBadge tone={feed ? newsAvailabilityTone(feed.availability) : "muted"}>{feed?.availability ?? "UNAVAILABLE"}</StatusBadge><RadioTower size={18} /></div>
      </div>
      <div className="news-table-scroll">
        <div className="news-table">
          <div className="news-row news-row--head"><span>Time</span><span>Impact</span><span>Source</span><span>Headline</span><span>Affected</span><span>Market reaction</span></div>
          {feed?.articles.map((article) => {
            const reaction = article.reactions[0];
            return (
              <article className="news-row" key={article.id}>
                <time><strong>{formatTimestamp(article.published_at, { timeOnly: true })}</strong><small>{formatTimestamp(article.published_at)}</small></time>
                <div className="news-impact"><StatusBadge tone={newsMaterialityTone(article.materiality)}>{article.materiality}</StatusBadge><small>{article.current_importance} / 100</small></div>
                <div className="news-source"><strong>{article.source}</strong><span>{article.source_tier}</span><small>{article.freshness} / {article.quality}</small></div>
                <div className="news-headline"><span>{article.category.replaceAll("_", " ")}</span><strong>{article.title}</strong><p>{article.summary ?? "No licensed summary supplied."}</p></div>
                <div className="news-affected">{affected(article).length ? affected(article).map((item) => <span key={item}>{item}</span>) : <small>NO EXPLICIT ASSET MAPPING</small>}</div>
                <div className="news-reaction"><strong className={Number(reaction?.price_change_percent ?? 0) >= 0 ? "text-positive" : "text-negative"}>{signedPercent(reaction?.price_change_percent ?? null)}</strong><span>{reaction?.confirmed ? "THRESHOLD CONFIRMED" : "NOT CONFIRMED"}</span><small>{reaction?.reason ?? "No validated reaction window is available."}</small></div>
              </article>
            );
          })}
          {!feed?.articles.length ? (
            <div className="news-empty"><CircleAlert size={17} /><strong>NEWS DATA UNAVAILABLE</strong><span>{feed?.reason ?? "No authorized news state was received."}</span></div>
          ) : null}
        </div>
      </div>
    </Panel>
  );
}

export function NewsAlertsPanel({ feed }: { feed: NewsAlertFeed | undefined }) {
  return (
    <Panel className="news-alerts-panel">
      <div className="panel-heading panel-heading--compact">
        <div><span className="eyebrow">IMPACT ALERTS</span><h2>Material events</h2></div>
        <BellRing size={18} />
      </div>
      <div className="news-alert-list">
        {feed?.alerts.map((alert) => (
          <article key={alert.id}>
            <header><StatusBadge tone={alert.severity === "HIGH" ? "danger" : alert.severity === "MEDIUM" ? "warning" : "info"}>{alert.severity}</StatusBadge><time>{formatTimestamp(alert.triggered_at)}</time></header>
            <strong>{alert.title}</strong><p>{alert.message}</p>
            <footer><span>{alert.instrument ?? "MARKET-WIDE"}</span><span>{alert.status}</span></footer>
          </article>
        ))}
        {!feed?.alerts.length ? <div className="news-empty news-empty--rail"><ShieldAlert size={17} /><strong>NO ACTIVE IMPACT ALERTS</strong><span>No alert is manufactured without a qualifying article.</span></div> : null}
      </div>
    </Panel>
  );
}

export function NewsCapabilityPanel({ capability }: { capability: NewsProviderCapability | undefined }) {
  return (
    <Panel className="news-capability-panel">
      <div className="panel-heading panel-heading--compact">
        <div><span className="eyebrow">SOURCE CAPABILITY</span><h2>News ingestion</h2></div>
        <DatabaseZap size={18} />
      </div>
      <div className="news-capability-state">
        <StatusBadge tone={capability ? newsAvailabilityTone(capability.availability) : "muted"}>{capability?.availability ?? "UNAVAILABLE"}</StatusBadge>
        <div><span>PROVIDER</span><strong>{capability?.provider ?? "NOT CONFIGURED"}</strong></div>
        <div><span>SOURCE TIER</span><strong>{capability?.source_tier ?? "UNAVAILABLE"}</strong></div>
        <div><span>FRESHNESS</span><strong>{capability?.freshness ?? "UNAVAILABLE"}</strong></div>
        <div><span>QUALITY</span><strong>{capability?.quality ?? "UNAVAILABLE"}</strong></div>
        <p>{capability?.reason ?? "No source capability state was received."}</p>
      </div>
    </Panel>
  );
}
