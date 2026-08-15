"use client";

import { AppShell } from "@/components/app-shell";
import { AuthGate } from "@/features/auth/auth-gate";
import { SetupScannerDashboard } from "@/features/setups/scanner-dashboard";

export default function ScannerPage() {
  return <AuthGate>{(user) => <AppShell user={user}><SetupScannerDashboard /></AppShell>}</AuthGate>;
}
