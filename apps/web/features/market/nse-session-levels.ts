import type { NormalizedCandle } from "@aurum/shared-types";
import type { ChartPriceLevel } from "@/components/market-chart";

const istDay = new Intl.DateTimeFormat("en-CA", {
  timeZone: "Asia/Kolkata", year: "numeric", month: "2-digit", day: "2-digit",
});

export function nseSessionLevels(candles: NormalizedCandle[], anchor: NormalizedCandle): ChartPriceLevel[] {
  if (anchor.timeframe !== "5m" && anchor.timeframe !== "15m") return [];
  const last = Date.parse(anchor.timestamp);
  const day = istDay.format(last);
  const open = Date.parse(`${day}T09:15:00+05:30`);
  const close = Date.parse(`${day}T15:30:00+05:30`);
  const step = (anchor.timeframe === "5m" ? 5 : 15) * 60_000;
  const observations = new Map(candles.filter((candle) => candle.source === anchor.source &&
    candle.instrument === anchor.instrument && candle.timeframe === anchor.timeframe &&
    candle.data_mode === anchor.data_mode && candle.quality === "VALID")
    .map((candle) => [Date.parse(candle.timestamp), candle]));
  observations.set(last, anchor);
  let high = 0;
  let low = Infinity;
  for (let time = open; time <= last && time + step <= close; time += step) {
    const candle = observations.get(time);
    if (!candle) return [];
    high = Math.max(high, Number(candle.high));
    low = Math.min(low, Number(candle.low));
  }
  if (!Number.isFinite(high) || !Number.isFinite(low) || low <= 0 || high < low) return [];
  return [
    { id: `${day}:NSE:H`, source_type: "NSE_SESSION_HIGH", reference_price: String(high) },
    { id: `${day}:NSE:L`, source_type: "NSE_SESSION_LOW", reference_price: String(low) },
  ];
}
