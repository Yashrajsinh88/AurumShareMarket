"use client";

import type { User } from "@aurum/shared-types";
import { StatusBadge } from "@aurum/ui";
import { useQueryClient } from "@tanstack/react-query";
import { Activity, Bell, BrainCircuit, Coins, Database, Flag, LayoutDashboard, LogOut, Newspaper, Radar, Shield, Waypoints } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

import { useMarketMode } from "@/hooks/use-market-mode";
import { apiRequest } from "@/lib/api";
import product from "@/lib/product";

const primaryNavigation = [
  { href: "/", label: "Market overview", icon: LayoutDashboard },
  { href: "/nifty", label: "NIFTY workspace", icon: Activity },
  { href: "/india", label: "India intelligence", icon: Flag },
  { href: "/scanner", label: "Setup scanner", icon: Radar },
  { href: "/strategies", label: "Strategies", icon: Waypoints },
  { href: "/alerts", label: "Alert center", icon: Bell },
] as const;
const moreNavigation = [
  { href: "/gold", label: "Gold intelligence", icon: Coins },
  { href: "/news", label: "News intelligence", icon: Newspaper },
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
  const { mode, label: modeLabel } = useMarketMode();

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
        <div className="sidebar__environment"><span>AURUM / MARKETS</span><StatusBadge tone="warning">{modeLabel}</StatusBadge></div>
        <nav aria-label="Primary navigation">
          <span className="nav-section">WORKSPACE</span>
          {primaryNavigation.map((item) => {
            const Icon = item.icon;
            const active = pathname === item.href;
            return <Link className={active ? "nav-item nav-item--active" : "nav-item"} href={item.href} key={item.href}><Icon size={17} />{item.label}</Link>;
          })}
          <details className="nav-more" open={moreNavigation.some((item) => item.href === pathname)}>
            <summary>More tools</summary>
            {moreNavigation.filter((item) => mode !== "live" || item.href !== "/gold").map((item) => {
              const Icon = item.icon;
              const active = pathname === item.href;
              return <Link className={active ? "nav-item nav-item--active" : "nav-item"} href={item.href} key={item.href}><Icon size={17} />{item.label}</Link>;
            })}
          </details>
        </nav>
        <div className="sidebar__footer">
          <div className="user-chip"><span>{user.email.slice(0, 1).toUpperCase()}</span><div><strong>{user.email}</strong><small>{user.role}</small></div></div>
          <button aria-label="Sign out" className="icon-button" onClick={logout}><LogOut size={17} /></button>
        </div>
      </aside>
      <div className="workspace-main">
        <header className="topbar">
          <div className="market-flags"><span><i className="dot dot--muted" /> AURUM · {mode === "demo" ? "DEMO REPLAY" : "INDIAN MARKETS"}</span></div>
          <div className="topbar__actions">
            <Link className="topbar__data-link" href="/system/data-health">Check data status</Link>
            <Clock />
            <Link aria-label="Notifications" className="icon-button" href="/alerts"><Bell size={17} /></Link>
          </div>
        </header>
        <main className="content">{children}</main>
        <footer className="data-rail"><span><Shield size={14} /> {mode === "demo" ? "Demo observations cannot be promoted to LIVE" : "Source timestamps and freshness accompany market observations"}</span><span><Activity size={14} /> Deterministic analysis</span></footer>
      </div>
    </div>
  );
}
