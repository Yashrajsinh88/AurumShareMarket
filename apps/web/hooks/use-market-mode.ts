"use client";

import { useQuery } from "@tanstack/react-query";
import { apiRequest } from "@/lib/api";

export function useMarketMode() {
  const query = useQuery({
    queryKey: ["market-mode"],
    queryFn: () => apiRequest<{ data_mode: "demo" | "live" }>("/markets"),
    staleTime: 60_000,
  });
  const mode = query.isError ? undefined : query.data?.data_mode;
  return { mode, label: mode === "demo" ? "DEMO DATA" : mode === "live" ? "LIVE SOURCE" : "MODE UNAVAILABLE" };
}
