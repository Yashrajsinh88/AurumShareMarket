"use client";

import { AppShell } from "@/components/app-shell";
import { AuthGate } from "@/features/auth/auth-gate";
import { IndiaDashboard } from "@/features/india/india-dashboard";

export default function IndiaPage() {
  return <AuthGate>{(user) => <AppShell user={user}><IndiaDashboard /></AppShell>}</AuthGate>;
}
