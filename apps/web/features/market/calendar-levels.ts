import type { NormalizedCandle } from "@aurum/shared-types";
import type { ChartPriceLevel } from "@/components/market-chart";

export function previousPeriodLevels(
  anchor: NormalizedCandle,
  candles: NormalizedCandle[],
  timeframe: "1D" | "1W",
  timeZone: string,
): ChartPriceLevel[] {
  const day = new Intl.DateTimeFormat("en-CA", { timeZone, year: "numeric", month: "2-digit", day: "2-digit" });
  const period = (timestamp: string) => {
    const date = day.format(new Date(timestamp));
    if (timeframe === "1D") return date;
    const monday = new Date(`${date}T00:00:00Z`);
    monday.setUTCDate(monday.getUTCDate() - (monday.getUTCDay() + 6) % 7);
    return monday.toISOString().slice(0, 10);
  };
  const current = period(anchor.timestamp);
  const previous = candles.filter((candle) => candle.instrument === anchor.instrument &&
    candle.timeframe === timeframe && candle.data_mode === anchor.data_mode && candle.source === anchor.source &&
    candle.quality === "VALID" && Number.isFinite(Date.parse(candle.timestamp)) && period(candle.timestamp) < current)
    .sort((left, right) => Date.parse(right.timestamp) - Date.parse(left.timestamp))[0];
  if (!previous || ![previous.high, previous.low].every((value) => Number.isFinite(Number(value)) && Number(value) > 0) || Number(previous.high) < Number(previous.low)) return [];
  const prefix = timeframe === "1D" ? "PD" : "PW";
  return [[`${prefix}H`, previous.high], [`${prefix}L`, previous.low]].map(([type, price]) => ({
    id: `${previous.instrument}:${previous.timestamp}:${type}`,
    source_type: type,
    reference_price: price,
  }));
}
