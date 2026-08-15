"use client";

import type { MarketEvent } from "@aurum/shared-types";
import { useEffect, useRef, useState } from "react";

import { createSequenceGuard } from "@/lib/sequence-guard";

export type ConnectionState = "connecting" | "connected" | "reconnecting" | "disconnected";

export function reconnectDelay(attempt: number, random: () => number = Math.random): number {
  const exponential = Math.min(30_000, 1_000 * 2 ** Math.min(Math.max(attempt - 1, 0), 5));
  const jitter = 0.8 + Math.min(1, Math.max(0, random())) * 0.4;
  return Math.min(30_000, Math.round(exponential * jitter));
}

function socketUrl(symbols: string[]): string {
  const configured = process.env.NEXT_PUBLIC_WS_URL;
  const developmentUrl =
    process.env.NODE_ENV === "development" ? "ws://localhost:8000/ws/v1/markets" : null;
  const base =
    configured ??
    developmentUrl ??
    `${window.location.protocol === "https:" ? "wss:" : "ws:"}//${window.location.host}/ws/v1/markets`;
  const url = new URL(base);
  url.searchParams.set("symbols", symbols.join(","));
  return url.toString();
}

export function useMarketStream(
  symbols: string[],
  onEvent: (event: MarketEvent) => void,
): ConnectionState {
  const [state, setState] = useState<ConnectionState>("connecting");
  const handlerRef = useRef(onEvent);
  const symbolKey = symbols.join(",");

  useEffect(() => {
    handlerRef.current = onEvent;
  }, [onEvent]);

  useEffect(() => {
    let socket: WebSocket | null = null;
    let stopped = false;
    let attempts = 0;
    let reconnectTimer: ReturnType<typeof setTimeout> | undefined;
    let heartbeatTimer: ReturnType<typeof setInterval> | undefined;
    let lastPongAt = 0;
    const guard = createSequenceGuard();

    const connect = () => {
      if (stopped) return;
      if (typeof navigator !== "undefined" && !navigator.onLine) {
        setState("reconnecting");
        reconnectTimer = setTimeout(connect, 1_000);
        return;
      }
      setState(attempts === 0 ? "connecting" : "reconnecting");
      socket = new WebSocket(socketUrl(symbolKey.split(",").filter(Boolean)));
      socket.onopen = () => {
        lastPongAt = Date.now();
        heartbeatTimer = setInterval(() => {
          if (socket?.readyState === WebSocket.OPEN) {
            if (Date.now() - lastPongAt > 35_000) {
              socket.close(4000, "heartbeat timeout");
              return;
            }
            socket.send(JSON.stringify({ type: "ping", sequence: Date.now() }));
          }
        }, 15_000);
      };
      socket.onmessage = (message) => {
        try {
          const event = JSON.parse(String(message.data)) as MarketEvent;
          if (event.type === "pong") {
            lastPongAt = Date.now();
            return;
          }
          if (event.type === "connection.ready") {
            attempts = 0;
            guard.reset();
            setState("connected");
            handlerRef.current(event);
            return;
          }
          if (guard.accept(event.sequence)) handlerRef.current(event);
        } catch {
          // Malformed transport data is ignored rather than allowed into state.
        }
      };
      socket.onclose = () => {
        if (heartbeatTimer) clearInterval(heartbeatTimer);
        heartbeatTimer = undefined;
        socket = null;
        if (stopped) return;
        attempts += 1;
        setState("reconnecting");
        reconnectTimer = setTimeout(connect, reconnectDelay(attempts));
      };
      socket.onerror = () => socket?.close();
    };

    const reconnectNow = () => {
      if (stopped || socket?.readyState === WebSocket.OPEN) return;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      reconnectTimer = undefined;
      connect();
    };

    window.addEventListener("online", reconnectNow);
    connect();
    return () => {
      stopped = true;
      window.removeEventListener("online", reconnectNow);
      if (reconnectTimer) clearTimeout(reconnectTimer);
      if (heartbeatTimer) clearInterval(heartbeatTimer);
      socket?.close(1000, "component unmounted");
      setState("disconnected");
    };
  }, [symbolKey]);

  return state;
}
