"use client";

import type { User } from "@aurum/shared-types";
import { StatusBadge } from "@aurum/ui";
import { useQueryClient } from "@tanstack/react-query";
import { Activity, Bell, BrainCircuit, ChartCandlestick, Coins, Database, Flag, LayoutDashboard, LogOut, Newspaper, Radar, Search, Shield, Waypoints } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

import { apiRequest } from "@/lib/api";
import product from "@/lib/product";

const navigation = [
  { href: "/", label: "Command center", icon: LayoutDashboard },
  { href: "/gold", label: "Gold intelligence", icon: Coins },
  { href: "/india", label: "India intelligence", icon: Flag },
  { href: "/news", label: "News intelligence", icon: Newspaper },
  { href: "/scanner", label: "Setup scanner", icon: Radar },
  { href: "/why-moved", label: "Why market moved", icon: Waypoints },
  { href: "/ai", label: "Ask Market AI", icon: BrainCircuit },
  { href: "/system/data-health", label: "Data health", icon: Database },
] as const;

function Clock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(timer);
  }, []);
  return (
    <time className="topbar__time" suppressHydrationWarning>
      {new Intl.DateTimeFormat("en-IN", { hour: "2-digit", minute: "2-digit", second: "2-digit", timeZoneName: "short" }).format(now)}
    </time>
  );
}

export function AppShell({ user, children }: { user: User; children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const queryClient = useQueryClient();

  async function logout() {
    await apiRequest<{ message: string }>("/auth/logout", { method: "POST" }).catch(() => undefined);
    queryClient.clear();
    router.replace("/");
    router.refresh();
  }

  return (
    <div className="workstation">
      <aside className="sidebar">
        <div className="brand-lockup">
          <span className="brand-mark">A</span>
          <div><strong>{product.shortName}</strong><span>INTELLIGENCE</span></div>
        </div>
        <div className="sidebar__environment"><span>V9 / PHASE 9</span><StatusBadge tone="warning">DEMO DATA</StatusBadge></div>
        <nav aria-label="Primary navigation">
          <span className="nav-section">WORKSPACE</span>
          {navigation.map((item) => {
            const Icon = item.icon;
            const active = pathname === item.href;
            return <Link className={active ? "nav-item nav-item--active" : "nav-item"} href={item.href} key={item.href}><Icon size={17} />{item.label}</Link>;
          })}
          <span className="nav-section nav-section--spaced">MARKETS</span>
          <div className="nav-context"><ChartCandlestick size={17} /><span>Gold + India<small>Dedicated intelligence workspaces</small></span></div>
        </nav>
        <div className="sidebar__footer">
          <div className="user-chip"><span>{user.email.slice(0, 1).toUpperCase()}</span><div><strong>{user.email}</strong><small>{user.role}</small></div></div>
          <button aria-label="Sign out" className="icon-button" onClick={logout}><LogOut size={17} /></button>
        </div>
      </aside>
      <div className="workspace-main">
        <header className="topbar">
          <div className="market-flags">
            <span><i className="dot dot--gold" /> GOLD REPLAY</span>
            <span><i className="dot dot--muted" /> NSE REPLAY</span>
          </div>
          <div className="topbar__actions">
            <div className="search-placeholder"><Search size={15} /><span>Search instruments</span><kbd>⌘ K</kbd></div>
            <StatusBadge tone="warning">HISTORICAL</StatusBadge>
            <Clock />
            <button aria-label="Notifications" className="icon-button"><Bell size={17} /></button>
          </div>
        </header>
        <main className="content">{children}</main>
        <footer className="data-rail"><span><Shield size={14} /> Demo observations cannot be promoted to LIVE</span><span><Activity size={14} /> Deterministic ingestion active</span></footer>
      </div>
    </div>
  );
}
