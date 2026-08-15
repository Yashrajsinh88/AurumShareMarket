"use client";

import { AppShell } from "@/components/app-shell";
import { AuthGate } from "@/features/auth/auth-gate";
import { CommandCenter } from "@/features/market/command-center";

export default function HomePage() {
  return <AuthGate>{(user) => <AppShell user={user}><CommandCenter /></AppShell>}</AuthGate>;
}
