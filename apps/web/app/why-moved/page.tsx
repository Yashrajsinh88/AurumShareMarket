"use client";

import { AppShell } from "@/components/app-shell";
import { AuthGate } from "@/features/auth/auth-gate";
import { WhyMovedDashboard } from "@/features/why-moved/why-moved-dashboard";

export default function WhyMovedPage() {
  return <AuthGate>{(user) => <AppShell user={user}><WhyMovedDashboard /></AppShell>}</AuthGate>;
}
