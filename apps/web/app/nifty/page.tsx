"use client";

import { AppShell } from "@/components/app-shell";
import { AuthGate } from "@/features/auth/auth-gate";
import { CommandCenter } from "@/features/market/command-center";

export default function NiftyPage() {
  return <AuthGate>{(user) => <AppShell user={user}><CommandCenter niftyFocus /></AppShell>}</AuthGate>;
}
