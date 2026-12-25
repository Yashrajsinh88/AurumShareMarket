export function formatPrice(value: string | number | null | undefined, currency = "USD"): string {
  if (value === undefined || value === null || Number.isNaN(Number(value))) {
    return "DATA UNAVAILABLE";
  }
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency,
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(Number(value));
}

export function formatTimestamp(
  value: string | null | undefined,
  options: { timeOnly?: boolean } = {},
): string {
  if (!value) return "No update received";
  return new Intl.DateTimeFormat("en-IN", {
    ...(options.timeOnly ? {} : { day: "2-digit" as const, month: "short" as const, year: "numeric" as const }),
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Asia/Kolkata",
    ...(options.timeOnly ? {} : { second: "2-digit" as const, timeZoneName: "short" as const }),
  }).format(new Date(value));
}
