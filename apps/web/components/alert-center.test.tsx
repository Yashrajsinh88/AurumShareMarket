import type { AlertEvent, AlertEventFeed } from "@aurum/shared-types";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  AlertCenterTable,
  alertSeverityTone,
  alertStatusTone,
  alertSourceTypeTone,
} from "@/components/alert-panels";

afterEach(cleanup);

const feed: AlertEventFeed = {
  as_of: "2026-08-15T08:00:00Z",
  total: 2,
  limit: 25,
  offset: 0,
  active_filters: {},
  reason: null,
  alerts: [
    {
      id: "alert-1",
      source_type: "SETUP",
      reference_id: "ref-1",
      instrument: "XAUUSD",
      alert_type: "SETUP_READY",
      severity: "HIGH",
      title: "Gold setup is ready",
      message: "Setup reached READY.",
      triggered_at: "2026-08-15T07:00:00Z",
      status: "ACTIVE",
      payload: {},
      freshness: "HISTORICAL",
      quality: "VALID",
    },
    {
      id: "alert-2",
      source_type: "NEWS",
      reference_id: "ref-2",
      instrument: "NIFTY",
      alert_type: "NEWS_IMPACT",
      severity: "MEDIUM",
      title: "High-impact event",
      message: "Review evidence.",
      triggered_at: "2026-08-15T06:00:00Z",
      status: "ACKNOWLEDGED",
      payload: {},
      freshness: "HISTORICAL",
      quality: "VALID",
    },
  ],
};

describe("alert severity/status tones", () => {
  it("maps severity to a badge tone", () => {
    expect(alertSeverityTone("HIGH")).toBe("danger");
    expect(alertSeverityTone("MEDIUM")).toBe("warning");
    expect(alertSeverityTone("LOW")).toBe("info");
  });

  it("maps status to a badge tone", () => {
    expect(alertStatusTone("ACTIVE")).toBe("warning");
    expect(alertStatusTone("ACKNOWLEDGED")).toBe("positive");
    expect(alertStatusTone("DISMISSED")).toBe("muted");
  });

  it("maps source type to a badge tone", () => {
    expect(alertSourceTypeTone("SETUP")).toBe("info");
    expect(alertSourceTypeTone("NEWS")).toBe("positive");
  });
});

describe("AlertCenterTable", () => {
  it("renders alerts and hides actions for non-active rows", () => {
    const onAcknowledge = vi.fn();
    const onDismiss = vi.fn();
    render(<AlertCenterTable feed={feed} onAcknowledge={onAcknowledge} onDismiss={onDismiss} />);
    expect(screen.getByText(/Gold setup is ready/i)).toBeTruthy();
    expect(screen.getByText(/High-impact event/i)).toBeTruthy();
    // Only the ACTIVE alert exposes acknowledge/dismiss controls.
    expect(screen.getByRole("button", { name: /Acknowledge SETUP_READY/i })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Acknowledge NEWS_IMPACT/i })).toBeNull();
  });

  it("invokes acknowledge and dismiss callbacks", () => {
    const active: AlertEvent = feed.alerts[0];
    const onAcknowledge = vi.fn();
    const onDismiss = vi.fn();
    render(<AlertCenterTable feed={feed} onAcknowledge={onAcknowledge} onDismiss={onDismiss} />);
    fireEvent.click(screen.getByRole("button", { name: /Acknowledge SETUP_READY/i }));
    expect(onAcknowledge).toHaveBeenCalledWith(active);
    fireEvent.click(screen.getByRole("button", { name: /Dismiss SETUP_READY/i }));
    expect(onDismiss).toHaveBeenCalledWith(active);
  });

  it("shows an empty state when no alerts match", () => {
    render(<AlertCenterTable feed={{ ...feed, alerts: [], total: 0 }} />);
    expect(screen.getByText(/No alert events match/i)).toBeTruthy();
  });
});
