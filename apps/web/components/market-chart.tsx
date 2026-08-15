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
  return overlays.liquidity;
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
  sessions = [],
}: {
  candles: NormalizedCandle[];
  latest: NormalizedCandle | null;
  structure: MarketStructureSnapshot | undefined;
  overlays: OverlayState;
  focusTimestamp: string | null;
  sessions?: GoldSessionState[];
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
      timeScale: { borderColor: "#202938", timeVisible: true, secondsVisible: false },
      localization: { priceFormatter: (price: number) => price.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) },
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
  }, [latest]);

  useEffect(() => {
    const series = seriesRef.current;
    const markerPlugin = markersRef.current;
    if (!series || !markerPlugin) return;
    for (const priceLine of priceLinesRef.current) series.removePriceLine(priceLine);
    priceLinesRef.current = [];
    markerPlugin.setMarkers(buildStructureMarkers(structure, overlays));
    if (structure?.available && overlays.bosChoch) {
      for (const event of structure.structure_events) {
        const choch = event.event_type.includes("CHOCH");
        priceLinesRef.current.push(
          series.createPriceLine({
            price: Number(event.broken_level),
            color: choch ? "rgba(242,184,75,.68)" : "rgba(76,141,255,.58)",
            lineStyle: choch ? LineStyle.Dashed : LineStyle.Dotted,
            lineWidth: 1,
            axisLabelVisible: false,
            title: choch ? "CHOCH" : "BOS",
          }),
        );
      }
    }
    for (const level of structure?.available ? structure.liquidity_levels : []) {
      if (!levelVisible(level.source_type, overlays)) continue;
      priceLinesRef.current.push(
        series.createPriceLine({
          price: Number(level.reference_price),
          color: ["PDH", "PDL"].includes(level.source_type)
            ? "rgba(216,174,85,.50)"
            : "rgba(122,171,255,.35)",
          lineStyle: LineStyle.Dashed,
          lineWidth: 1,
          axisLabelVisible: true,
          title: level.source_type,
        }),
      );
    }
    if (structure?.available && overlays.breakouts) {
      for (const event of structure.breakout_events) {
        priceLinesRef.current.push(
          series.createPriceLine({
            price: Number(event.level),
            color: event.state.includes("FAIL") ? "rgba(240,91,105,.52)" : "rgba(32,201,151,.48)",
            lineStyle: LineStyle.Dotted,
            lineWidth: 1,
            axisLabelVisible: false,
            title: event.state.replaceAll("_", " "),
          }),
        );
      }
    }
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
  }, [overlays, sessions, structure]);

  useEffect(() => {
    if (!focusTimestamp || !chartRef.current) return;
    const center = Number(chartTime(focusTimestamp));
    chartRef.current.timeScale().setVisibleRange({
      from: (center - 60 * 60 * 3) as UTCTimestamp,
      to: (center + 60 * 60 * 3) as UTCTimestamp,
    });
  }, [focusTimestamp]);

  return <div aria-label="Historical replay candlestick chart" className="chart-canvas" ref={containerRef} />;
}
