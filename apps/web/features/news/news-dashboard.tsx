"use client";

import type { MarketEvent, NewsAlertFeed, NewsFeed } from "@aurum/shared-types";
import { Panel, StatusBadge } from "@aurum/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleAlert, Newspaper, Radio, ShieldCheck } from "lucide-react";
import { useCallback, useMemo, useState } from "react";

import {
  NewsAlertsPanel,
  NewsCapabilityPanel,
  NewsFeedTable,
} from "@/components/news-panels";
import { useMarketStream, type ConnectionState } from "@/hooks/use-market-stream";
import { apiRequest } from "@/lib/api";
import { formatTimestamp } from "@/lib/format";

type NewsScope = "ALL" | "GOLD" | "INDIA" | "WATCHLIST" | "MACRO" | "CORPORATE" | "HIGH_IMPACT";

const FILTERS: Array<{ label: string; value: NewsScope }> = [
  { label: "All", value: "ALL" },
  { label: "Gold", value: "GOLD" },
  { label: "India", value: "INDIA" },
  { label: "My watchlist", value: "WATCHLIST" },
  { label: "Macro", value: "MACRO" },
  { label: "Corporate", value: "CORPORATE" },
  { label: "High impact", value: "HIGH_IMPACT" },
];

function connectionTone(state: ConnectionState): "positive" | "warning" | "danger" {
  if (state === "connected") return "positive";
  if (state === "connecting" || state === "reconnecting") return "warning";
  return "danger";
}

export function NewsDashboard() {
  const [scope, setScope] = useState<NewsScope>("ALL");
  const [watchlist, setWatchlist] = useState("");
  const queryClient = useQueryClient();
  const feedPath = useMemo(() => {
    const query = new URLSearchParams({ scope });
    if (scope === "WATCHLIST" && watchlist.trim()) query.set("assets", watchlist.trim());
    return `/news?${query.toString()}`;
  }, [scope, watchlist]);
  const feedQuery = useQuery({
    queryKey: ["news", "feed", scope, watchlist],
    queryFn: () => apiRequest<NewsFeed>(feedPath),
    enabled: scope !== "WATCHLIST" || Boolean(watchlist.trim()),
  });
  const alertsQuery = useQuery({
    queryKey: ["news", "alerts"],
    queryFn: () => apiRequest<NewsAlertFeed>("/news/alerts"),
  });
  const handleEvent = useCallback((event: MarketEvent) => {
    if (event.type === "news.event") {
      void queryClient.invalidateQueries({ queryKey: ["news"] });
    }
  }, [queryClient]);
  const connection = useMarketStream(["*"], handleEvent);
  const feed = feedQuery.data;
  const highImpact = feed?.articles.filter((article) => article.materiality === "HIGH").length ?? 0;
  const confirmedReactions = feed?.articles.filter((article) => article.market_reaction_confirmed).length ?? 0;

  return (
    <div className="news-dashboard">
      <header className="page-header news-page-header">
        <div><span className="eyebrow">MARKET WORKSPACE / NEWS INTELLIGENCE</span><h1>News intelligence</h1><p>Source-prioritized events, deterministic impact classification, asset mapping, and measured reaction.</p></div>
        <div className="page-header__status"><StatusBadge tone="info">ENGINE V5.0.0</StatusBadge><StatusBadge tone={feed?.capability.availability === "AVAILABLE" ? "positive" : "danger"}>{feed?.capability.availability ?? "UNAVAILABLE"}</StatusBadge><StatusBadge tone={connectionTone(connection)}>{connection.toUpperCase()}</StatusBadge></div>
      </header>

      {feedQuery.isError ? <div className="service-error"><CircleAlert size={20} /><div><strong>News intelligence temporarily unavailable</strong><span>No headlines or impact state have been substituted.</span></div></div> : null}

      <Panel className="news-summary-strip">
        <div className="news-summary-strip__identity"><span><Newspaper size={17} /></span><div><strong>Market-impact event stream</strong><small>OFFICIAL → LICENSED → SUPPLEMENTAL</small></div></div>
        <div><span>VISIBLE EVENTS</span><strong>{feed?.total ?? 0}</strong><small>{feed?.availability ?? "UNAVAILABLE"}</small></div>
        <div><span>HIGH IMPACT</span><strong>{highImpact}</strong><small>Not a probability</small></div>
        <div><span>REACTION CONFIRMED</span><strong>{confirmedReactions}</strong><small>Temporal measurement only</small></div>
        <div><span>ACTIVE ALERTS</span><strong>{alertsQuery.data?.alerts.filter((alert) => alert.status === "ACTIVE").length ?? 0}</strong><small>Evidence threshold applied</small></div>
        <div><span>AS OF</span><strong>{formatTimestamp(feed?.as_of)}</strong><small>{feed?.capability.freshness ?? "UNAVAILABLE"}</small></div>
      </Panel>

      <Panel className="news-filter-panel">
        <div className="news-filters" role="tablist" aria-label="News scope">
          {FILTERS.map((filter) => <button aria-selected={scope === filter.value} disabled={filter.value === "WATCHLIST" && !watchlist.trim()} key={filter.value} onClick={() => setScope(filter.value)} role="tab">{filter.label}</button>)}
        </div>
        <label><span>WATCHLIST SYMBOLS</span><input aria-label="Watchlist symbols" onChange={(event) => setWatchlist(event.target.value.toUpperCase())} placeholder="XAUUSD, RELIANCE" value={watchlist} /></label>
      </Panel>

      {scope === "WATCHLIST" && !watchlist.trim() ? <div className="news-watchlist-note"><CircleAlert size={15} />Enter explicit symbols to activate watchlist news. No watchlist is assumed.</div> : null}

      <section className="news-workspace-grid">
        <NewsFeedTable feed={feed} />
        <aside className="news-side-rail"><NewsAlertsPanel feed={alertsQuery.data} /><NewsCapabilityPanel capability={feed?.capability} /></aside>
      </section>

      <Panel className="boundary-panel news-boundary">
        <div className="boundary-panel__icon"><ShieldCheck size={18} /></div>
        <div><span className="eyebrow">TRUST & INTERPRETATION BOUNDARY</span><h3>Headline sentiment is not a trade recommendation</h3><p>External article text is untrusted data. Asset links and impact are deterministic, full text is not exposed, and a measured post-event move does not prove that the article caused it. Missing authorized sources remain unavailable.</p></div>
        <div className="news-boundary__status"><Radio size={14} /><span>{feed?.capability.provider ?? "NO NEWS PROVIDER"}</span></div>
      </Panel>
    </div>
  );
}
