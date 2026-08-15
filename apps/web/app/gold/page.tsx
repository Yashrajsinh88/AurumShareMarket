"use client";

import { AppShell } from "@/components/app-shell";
import { AuthGate } from "@/features/auth/auth-gate";
import { GoldDashboard } from "@/features/gold/gold-dashboard";

export default function GoldPage() {
  return <AuthGate>{(user) => <AppShell user={user}><GoldDashboard /></AppShell>}</AuthGate>;
}
