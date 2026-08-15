"use client";

import type { AuthResponse, User } from "@aurum/shared-types";
import { Button, Panel } from "@aurum/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Eye, EyeOff, ShieldCheck } from "lucide-react";
import { useState, type FormEvent, type ReactNode } from "react";

import { ApiError, apiRequest } from "@/lib/api";
import product from "@/lib/product";

export function AuthGate({ children }: { children: (user: User) => ReactNode }) {
  const query = useQuery({
    queryKey: ["auth", "me"],
    queryFn: () => apiRequest<User>("/auth/me"),
    retry: false,
  });

  if (query.isLoading) {
    return (
      <main className="auth-shell">
        <div className="boot-mark">A</div>
        <p className="eyebrow">INITIALIZING SECURE SESSION</p>
      </main>
    );
  }
  if (!query.data) return <AuthScreen />;
  return children(query.data);
}

function AuthScreen() {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const queryClient = useQueryClient();

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitting(true);
    setError(null);
    const form = new FormData(event.currentTarget);
    try {
      const result = await apiRequest<AuthResponse>(`/auth/${mode}`, {
        method: "POST",
        body: JSON.stringify({ email: form.get("email"), password: form.get("password") }),
      });
      queryClient.setQueryData(["auth", "me"], result.user);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "Authentication is temporarily unavailable.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="auth-layout">
      <section className="auth-narrative">
        <div className="brand-lockup brand-lockup--large">
          <span className="brand-mark">A</span>
          <div>
            <strong>{product.shortName}</strong>
            <span>INTELLIGENCE</span>
          </div>
        </div>
        <div className="auth-copy">
          <span className="eyebrow">MARKET INTELLIGENCE, WITH PROVENANCE</span>
          <h1>Understand the market before you act.</h1>
          <p>
            Validated data flows into deterministic market engines before an analyst or AI is allowed to
            explain it. Missing evidence stays missing—never invented.
          </p>
        </div>
        <div className="trust-strip">
          <span><i /> Source-aware</span>
          <span><i /> Freshness-labeled</span>
          <span><i /> Audit-ready</span>
        </div>
      </section>

      <section className="auth-form-column">
        <Panel className="auth-card">
          <div className="auth-card__header">
            <ShieldCheck size={20} />
            <span>SECURE ACCESS</span>
          </div>
          <h2>{mode === "login" ? "Welcome back" : "Create your workspace"}</h2>
          <p>{mode === "login" ? "Sign in to open the market command center." : "Start with the labeled demo replay environment."}</p>
          <div className="segmented" role="tablist" aria-label="Authentication mode">
            <button aria-selected={mode === "login"} onClick={() => setMode("login")} role="tab">Sign in</button>
            <button aria-selected={mode === "register"} onClick={() => setMode("register")} role="tab">Register</button>
          </div>
          <form onSubmit={submit}>
            <label>
              <span>Email address</span>
              <input autoComplete="email" name="email" placeholder="analyst@example.com" required type="email" />
            </label>
            <label>
              <span>Password</span>
              <div className="password-field">
                <input autoComplete={mode === "login" ? "current-password" : "new-password"} minLength={12} name="password" placeholder="At least 12 characters" required type={showPassword ? "text" : "password"} />
                <button aria-label={showPassword ? "Hide password" : "Show password"} onClick={() => setShowPassword((value) => !value)} type="button">
                  {showPassword ? <EyeOff size={17} /> : <Eye size={17} />}
                </button>
              </div>
            </label>
            {error ? <div className="inline-error" role="alert">{error}</div> : null}
            <Button className="button--primary button--full" disabled={submitting} type="submit">
              {submitting ? "Authenticating…" : mode === "login" ? "Open command center" : "Create secure account"}
            </Button>
          </form>
          <div className="demo-notice">
            <span>DEMO ENVIRONMENT</span>
            Historical replay is clearly labeled and never represented as live market data.
          </div>
        </Panel>
      </section>
    </main>
  );
}
