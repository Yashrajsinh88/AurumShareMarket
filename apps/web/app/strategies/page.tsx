"use client";

import { AppShell } from "@/components/app-shell";
import { AuthGate } from "@/features/auth/auth-gate";
import { StrategyWorkspace } from "@/features/market/strategy-workspace";

export default function StrategiesPage() {
  return <AuthGate>{(user) => <AppShell user={user}><StrategyWorkspace /></AppShell>}</AuthGate>;
}
