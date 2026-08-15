"use client";

import { AppShell } from "@/components/app-shell";
import { AuthGate } from "@/features/auth/auth-gate";
import { DataHealth } from "@/features/system/data-health";

export default function DataHealthPage() {
  return <AuthGate>{(user) => <AppShell user={user}><DataHealth /></AppShell>}</AuthGate>;
}
