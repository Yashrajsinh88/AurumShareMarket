"use client";

import { AppShell } from "@/components/app-shell";
import { AuthGate } from "@/features/auth/auth-gate";
import { NewsDashboard } from "@/features/news/news-dashboard";

export default function NewsPage() {
  return <AuthGate>{(user) => <AppShell user={user}><NewsDashboard /></AppShell>}</AuthGate>;
}
