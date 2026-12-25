"use client";

import type {
  GoldSessionState,
  MarketStructureSnapshot,
  NormalizedCandle,
} from "@aurum/shared-types";
import {
  CandlestickSeries,
  ColorType,
  createChart,
  createSeriesMarkers,
  LineStyle,
  TickMarkType,
  type IChartApi,
  type IPriceLine,
  type ISeriesApi,
  type ISeriesMarkersPluginApi,
  type SeriesMarker,
  type Time,
  type UTCTimestamp,
} from "lightweight-charts";
import { useEffect, useRef } from "react";

import type { OverlayState } from "@/components/structure-overlays";

function chartCandle(candle: NormalizedCandle) {
  return {
    time: Math.floor(new Date(candle.timestamp).getTime() / 1000) as UTCTimestamp,
    open: Number(candle.open),
    high: Number(candle.high),
    low: Number(candle.low),
    close: Number(candle.close),
  };
}

function chartTime(timestamp: string): UTCTimestamp {
  return Math.floor(new Date(timestamp).getTime() / 1000) as UTCTimestamp;
}

export function levelVisible(source: string, overlays: OverlayState): boolean {
  if (["PDH", "PDL"].includes(source)) return overlays.previousDay;
  if (["PWH", "PWL"].includes(source)) return overlays.previousWeek;
  if (["EQH", "EQL"].includes(source)) return overlays.equalLevels;
  if (["SESSION_HIGH", "SESSION_LOW"].includes(source)) return false;
  if (["NSE_SESSION_HIGH", "NSE_SESSION_LOW"].includes(source)) return overlays.sessions;
  return overlays.liquidity;
}

export interface ChartPriceLevel {
  id: string;
  source_type: string;
  reference_price: string;
  status?: string;
}

const emptySessions: GoldSessionState[] = [];

const periodTypes = new Set(["PDH", "PDL", "PWH", "PWL"]);

export function selectChartLevels(
  structure: MarketStructureSnapshot | undefined,
  overlays: OverlayState,
  calendarLevels?: ChartPriceLevel[],
): ChartPriceLevel[] {
  const calendar = calendarLevels?.filter((level) => levelVisible(level.source_type, overlays)) ?? [];
  if (!structure?.available) return calendar;
  const seenPeriods = new Set<string>();
  const seenPrices = new Set<string>();
  const structureLevels = [...structure.liquidity_levels]
    .sort((left, right) => Date.parse(right.confirmed_at) - Date.parse(left.confirmed_at))
    .filter((level) => {
      const type = level.source_type;
      const price = Number(level.reference_price);
      if (!levelVisible(type, overlays) || !Number.isFinite(price) || price <= 0) return false;
      if (structure.timeframe === "1W" && ["PDH", "PDL", "PDO", "PDC"].includes(type)) return false;
      const periodLevel = periodTypes.has(type);
      if (calendarLevels && periodLevel) return false;
      if (periodLevel && seenPeriods.has(type)) return false;
      if (!periodLevel && !["EQH", "EQL"].includes(type) && level.status !== "ACTIVE" && level.status !== "RECLAIM_PENDING") return false;
      const key = `${type}:${price}`;
      if (seenPrices.has(key)) return false;
      seenPrices.add(key);
      if (periodLevel) seenPeriods.add(type);
      return true;
    });
  const equal = structureLevels.filter((level) => ["EQH", "EQL"].includes(level.source_type)).slice(0, 4);
  const other = structureLevels.filter((level) => !periodTypes.has(level.source_type) && !["EQH", "EQL"].includes(level.source_type)).slice(0, 6);
  return [...calendar, ...structureLevels.filter((level) => periodTypes.has(level.source_type)), ...equal, ...other];
}

export function visibleChartEvents(
  structure: MarketStructureSnapshot | undefined,
  candles: NormalizedCandle[],
  latest: NormalizedCandle | null,
) {
  const times = new Set(candles.map((candle) => chartTime(candle.timestamp)));
  if (latest) times.add(chartTime(latest.timestamp));
  if (!structure?.available) return { structure: [], breakouts: [], liquidity: [] };
  const visible = <T extends { confirmed_at: string }>(events: T[]) => events
    .filter((event) => times.has(chartTime(event.confirmed_at)))
    .sort((left, right) => Date.parse(right.confirmed_at) - Date.parse(left.confirmed_at))
    .slice(0, 4);
  return { structure: visible(structure.structure_events), breakouts: visible(structure.breakout_events), liquidity: visible(structure.liquidity_events) };
}

export function buildStructureMarkers(
  structure: MarketStructureSnapshot | undefined,
  overlays: OverlayState,
): SeriesMarker<Time>[] {
  if (!structure?.available || !overlays.structure) return [];
  return structure.swings
    .filter((swing) => swing.label !== "UNCLASSIFIED")
    .map((swing): SeriesMarker<Time> => ({
      time: chartTime(swing.pivot_timestamp),
      position: swing.swing_type === "SWING_HIGH" ? "aboveBar" : "belowBar",
      color: swing.structure_class === "EXTERNAL" ? "#d8ae55" : "#7aabff",
      shape: "circle",
      text: swing.label,
      size: swing.structure_class === "EXTERNAL" ? 1.25 : 0.8,
    }))
    .sort((left, right) => Number(left.time) - Number(right.time));
}

export function MarketChart({
  candles,
  latest,
  structure,
  overlays,
  focusTimestamp,
  sessions = emptySessions,
  calendarLevels,
}: {
  candles: NormalizedCandle[];
  latest: NormalizedCandle | null;
  structure: MarketStructureSnapshot | undefined;
  overlays: OverlayState;
  focusTimestamp: string | null;
  sessions?: GoldSessionState[];
  calendarLevels?: ChartPriceLevel[];
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const seriesRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const markersRef = useRef<ISeriesMarkersPluginApi<Time> | null>(null);
  const priceLinesRef = useRef<IPriceLine[]>([]);
  const latestTimestampRef = useRef<number>(0);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;
    const chart = createChart(container, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "#0d1117" }, textColor: "#738096", attributionLogo: false },
      grid: { vertLines: { color: "#151c27" }, horzLines: { color: "#151c27" } },
      crosshair: { vertLine: { color: "#3b526f", labelBackgroundColor: "#1a2431" }, horzLine: { color: "#3b526f", labelBackgroundColor: "#1a2431" } },
      rightPriceScale: { borderColor: "#202938", scaleMargins: { top: 0.12, bottom: 0.12 } },
      timeScale: {
        borderColor: "#202938", timeVisible: true, secondsVisible: false,
        tickMarkFormatter: (time: Time, type: TickMarkType) => {
          if (typeof time !== "number") return null;
          const date = new Date(time * 1000);
          return type === TickMarkType.Time || type === TickMarkType.TimeWithSeconds
            ? new Intl.DateTimeFormat("en-IN", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit", hour12: false }).format(date)
            : new Intl.DateTimeFormat("en-IN", { timeZone: "Asia/Kolkata", day: "2-digit", month: "short" }).format(date);
        },
      },
      localization: {
        priceFormatter: (price: number) => price.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }),
        timeFormatter: (time: Time) => typeof time === "number"
          ? new Intl.DateTimeFormat("en-IN", { timeZone: "Asia/Kolkata", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", hour12: false }).format(new Date(time * 1000)) + " IST"
          : String(time),
      },
    });
    const series = chart.addSeries(CandlestickSeries, {
      upColor: "#20c997", downColor: "#f05b69", borderVisible: false, wickUpColor: "#20c997", wickDownColor: "#f05b69",
    });
    const chartCandles = candles.map(chartCandle);
    series.setData(chartCandles);
    markersRef.current = createSeriesMarkers(series, []);
    latestTimestampRef.current = Number(chartCandles.at(-1)?.time ?? 0);
    chart.timeScale().fitContent();
    chartRef.current = chart;
    seriesRef.current = series;
    return () => {
      chart.remove();
      chartRef.current = null;
      seriesRef.current = null;
      markersRef.current = null;
      priceLinesRef.current = [];
    };
  }, [candles]);

  useEffect(() => {
    if (!latest || !seriesRef.current) return;
    const candle = chartCandle(latest);
    if ((candle.time as number) < latestTimestampRef.current) return;
    seriesRef.current.update(candle);
    latestTimestampRef.current = candle.time as number;
  }, [candles, latest]);

  useEffect(() => {
    const series = seriesRef.current;
    const markerPlugin = markersRef.current;
    if (!series || !markerPlugin) return;
    for (const priceLine of priceLinesRef.current) series.removePriceLine(priceLine);
    priceLinesRef.current = [];
    const candleTimes = new Set(candles.map((candle) => chartTime(candle.timestamp)));
    if (latest) candleTimes.add(chartTime(latest.timestamp));
    const markers = buildStructureMarkers(structure, overlays).filter((marker) =>
      candleTimes.has(marker.time as UTCTimestamp),
    );
    const events = visibleChartEvents(structure, candles, latest);
    if (overlays.bosChoch) {
      for (const event of events.structure) {
        const choch = event.event_type.includes("CHOCH");
        markers.push({ time: chartTime(event.confirmed_at), position: "aboveBar", color: choch ? "#efb84b" : "#7aabff", shape: "square", text: choch ? "CHOCH" : "BOS" });
        priceLinesRef.current.push(
          series.createPriceLine({
            price: Number(event.broken_level),
            color: choch ? "#efb84b" : "#7aabff",
            lineStyle: choch ? LineStyle.Dashed : LineStyle.Dotted,
            lineWidth: 1,
            axisLabelVisible: true,
            title: choch ? "CHOCH" : "BOS",
          }),
        );
      }
    }
    for (const level of selectChartLevels(structure, overlays, calendarLevels)) {
      priceLinesRef.current.push(
        series.createPriceLine({
          price: Number(level.reference_price),
          color: ["PDH", "PDL"].includes(level.source_type)
            ? "rgba(216,174,85,.50)"
            : "rgba(122,171,255,.35)",
          lineStyle: LineStyle.Dashed,
          lineWidth: 1,
          axisLabelVisible: true,
          title: level.source_type.replace("NSE_SESSION_", "SESSION "),
        }),
      );
    }
    if (overlays.breakouts) {
      for (const event of events.breakouts) {
        markers.push({ time: chartTime(event.confirmed_at), position: "belowBar", color: event.state.includes("FAIL") ? "#f05b69" : "#20c997", shape: "circle", text: "Breakout" });
        priceLinesRef.current.push(
          series.createPriceLine({
            price: Number(event.level),
            color: event.state.includes("FAIL") ? "rgba(240,91,105,.52)" : "rgba(32,201,151,.48)",
            lineStyle: LineStyle.Dotted,
            lineWidth: 1,
            axisLabelVisible: true,
            title: event.state.replaceAll("_", " "),
          }),
        );
      }
    }
    if (overlays.liquidity) {
      for (const event of events.liquidity) {
        markers.push({ time: chartTime(event.confirmed_at), position: "aboveBar", color: "#bd9fff", shape: "circle", text: "Liquidity" });
      }
    }
    markerPlugin.setMarkers(markers.sort((left, right) => Number(left.time) - Number(right.time)));
    if (overlays.sessions) {
      const colors: Record<GoldSessionState["session"], string> = {
        ASIA: "rgba(138, 123, 220, .48)",
        LONDON: "rgba(76, 141, 255, .48)",
        NEW_YORK: "rgba(216, 174, 85, .52)",
      };
      for (const session of sessions) {
        if (session.high === null || session.low === null) continue;
        for (const [label, price] of [["H", session.high], ["L", session.low]] as const) {
          priceLinesRef.current.push(
            series.createPriceLine({
              price: Number(price),
              color: colors[session.session],
              lineStyle: LineStyle.Dotted,
              lineWidth: 1,
              axisLabelVisible: true,
              title: `${session.session.replace("NEW_YORK", "NY")} ${label}`,
            }),
          );
        }
      }
    }
  }, [calendarLevels, candles, latest, overlays, sessions, structure]);

  useEffect(() => {
    if (!focusTimestamp || !chartRef.current) return;
    const center = Number(chartTime(focusTimestamp));
    chartRef.current.timeScale().setVisibleRange({
      from: (center - 60 * 60 * 3) as UTCTimestamp,
      to: (center + 60 * 60 * 3) as UTCTimestamp,
    });
  }, [focusTimestamp]);

  return <div aria-label="Market candlestick chart" className="chart-canvas" ref={containerRef} />;
}
