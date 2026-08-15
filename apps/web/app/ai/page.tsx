"use client";

import { AppShell } from "@/components/app-shell";
import { AICommandCenter } from "@/features/ai/ai-command-center";
import { AuthGate } from "@/features/auth/auth-gate";

export default function AIPage() {
  return <AuthGate>{(user) => <AppShell user={user}><AICommandCenter /></AppShell>}</AuthGate>;
}
