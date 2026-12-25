"use client";

import { AppShell } from "@/components/app-shell";
import { AuthGate } from "@/features/auth/auth-gate";
import { AlertsDashboard } from "@/features/alerts/alerts-dashboard";

export default function AlertsPage() {
  return <AuthGate>{(user) => <AppShell user={user}><AlertsDashboard /></AppShell>}</AuthGate>;
}
