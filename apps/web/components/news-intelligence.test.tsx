import type { NewsAlertFeed, NewsFeed } from "@aurum/shared-types";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import {
  NewsAlertsPanel,
  NewsCapabilityPanel,
  NewsFeedTable,
  newsAvailabilityTone,
} from "@/components/news-panels";

const timestamp = "2026-08-15T08:00:00Z";

afterEach(cleanup);

const feed: NewsFeed = {
  as_of: timestamp,
  availability: "AVAILABLE",
  total: 1,
  active_filters: { scope: "GOLD" },
  reason: null,
  capability: {
    capability: "NEWS_INGESTION",
    availability: "AVAILABLE",
    as_of: timestamp,
    provider: "Federal Reserve",
    source_tier: "OFFICIAL",
    freshness: "HISTORICAL",
    quality: "VALID",
    reason: null,
  },
  articles: [
    {
      id: "article-1",
      provider_article_id: "fed-1",
      source: "Federal Reserve",
      source_tier: "OFFICIAL",
      source_reference: "https://federalreserve.gov/release/1",
      title: "Federal Reserve publishes monetary policy decision",
      summary: "The official policy statement describes the rate decision.",
      published_at: timestamp,
      received_at: timestamp,
      language: "en",
      category: "MONETARY_POLICY",
      sentiment: "NEUTRAL",
      materiality: "HIGH",
      evidence_quality: "HIGH",
      original_importance: 88,
      current_importance: 86,
      entities: [],
      affected_assets: ["XAUUSD"],
      affected_sectors: [],
      reactions: [
        {
          symbol: "XAUUSD",
          availability: "AVAILABLE",
          as_of: timestamp,
          window_minutes: 60,
          baseline_at: timestamp,
          observed_at: timestamp,
          price_change_percent: "0.42",
          volume_ratio: "1.10",
          confirmed: true,
          reason: "The observed move crossed the configured reaction threshold.",
        },
      ],
      market_reaction_confirmed: true,
      engine_version: "5.0.0",
      freshness: "HISTORICAL",
      quality: "VALID",
      expires_at: "2026-08-17T08:00:00Z",
    },
  ],
};

const alerts: NewsAlertFeed = {
  as_of: timestamp,
  alerts: [
    {
      id: "alert-1",
      article_id: "article-1",
      alert_type: "NEWS_IMPACT",
      severity: "HIGH",
      instrument: "XAUUSD",
      title: "High-impact monetary policy event",
      message: "Review normalized evidence and measured reaction; this is not a trade signal.",
      triggered_at: timestamp,
      status: "ACTIVE",
      payload: {},
    },
  ],
};

describe("Phase 5 news intelligence UI", () => {
  it("renders the required event columns, source provenance, mappings, and reaction", () => {
    render(<NewsFeedTable feed={feed} />);
    for (const heading of ["Time", "Impact", "Source", "Headline", "Affected", "Market reaction"]) {
      expect(screen.getByText(heading)).toBeTruthy();
    }
    expect(screen.getByText("Federal Reserve")).toBeTruthy();
    expect(screen.getByText("OFFICIAL")).toBeTruthy();
    expect(screen.getByText("XAUUSD")).toBeTruthy();
    expect(screen.getByText("+0.42%")).toBeTruthy();
    expect(screen.getByText("THRESHOLD CONFIRMED")).toBeTruthy();
    expect(screen.queryByText(feed.articles[0].source_reference)).toBeNull();
  });

  it("renders qualifying alerts without converting impact into a trading signal", () => {
    render(<NewsAlertsPanel feed={alerts} />);
    expect(screen.getByText("High-impact monetary policy event")).toBeTruthy();
    expect(screen.getByText(/not a trade signal/i)).toBeTruthy();
    expect(screen.queryByText(/guaranteed buy/i)).toBeNull();
  });

  it("preserves explicit unavailability when no authorized provider exists", () => {
    const unavailable = {
      ...feed.capability,
      availability: "UNAVAILABLE" as const,
      provider: null,
      source_tier: null,
      freshness: "UNAVAILABLE" as const,
      quality: "UNAVAILABLE" as const,
      reason: "No authorized news provider is configured.",
    };
    render(<NewsCapabilityPanel capability={unavailable} />);
    expect(newsAvailabilityTone("UNAVAILABLE")).toBe("danger");
    expect(screen.getByText("NOT CONFIGURED")).toBeTruthy();
    expect(screen.getByText("No authorized news provider is configured.")).toBeTruthy();
  });

  it("does not manufacture headlines or alerts for an empty unavailable feed", () => {
    render(<NewsFeedTable feed={{ ...feed, availability: "UNAVAILABLE", total: 0, articles: [], reason: "No authorized news state was received." }} />);
    expect(screen.getByText("NEWS DATA UNAVAILABLE")).toBeTruthy();
    expect(screen.queryByText("Federal Reserve publishes monetary policy decision")).toBeNull();
  });
});
