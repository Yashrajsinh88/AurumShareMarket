"use client";

export interface OverlayState {
  structure: boolean;
  bosChoch: boolean;
  previousDay: boolean;
  previousWeek: boolean;
  equalLevels: boolean;
  liquidity: boolean;
  breakouts: boolean;
  sessions: boolean;
}

export const DEFAULT_OVERLAYS: OverlayState = {
  structure: true,
  bosChoch: true,
  previousDay: true,
  previousWeek: false,
  equalLevels: false,
  liquidity: false,
  breakouts: false,
  sessions: false,
};

export const GOLD_OVERLAYS: OverlayState = {
  ...DEFAULT_OVERLAYS,
  liquidity: true,
  breakouts: true,
  sessions: true,
};

const OPTIONS: Array<{ key: keyof OverlayState; label: string; description: string }> = [
  { key: "structure", label: "STRUCTURE", description: "Confirmed swing highs and lows." },
  { key: "bosChoch", label: "BOS / CHOCH", description: "Break of structure and changes in the direction of structure." },
  { key: "previousDay", label: "PDH / PDL", description: "Previous trading day high and low." },
  { key: "previousWeek", label: "PWH / PWL", description: "Previous trading week high and low." },
  { key: "equalLevels", label: "EQH / EQL", description: "Confirmed swing highs or lows near the same price." },
  { key: "liquidity", label: "LIQUIDITY", description: "Price-based levels and sweep or reclaim events." },
  { key: "breakouts", label: "BREAKOUTS", description: "Confirmed breakout states and the price level involved." },
  { key: "sessions", label: "SESSIONS", description: "High and low of the observed trading session." },
];

export function toggleOverlay(state: OverlayState, key: keyof OverlayState): OverlayState {
  return { ...state, [key]: !state[key] };
}

export function StructureOverlayToggles({
  value,
  onChange,
}: {
  value: OverlayState;
  onChange: (next: OverlayState) => void;
}) {
  return (
    <div aria-label="Chart overlays" className="overlay-toggles">
      {OPTIONS.map((option) => (
        <button
          aria-pressed={value[option.key]}
          key={option.key}
          onClick={() => onChange(toggleOverlay(value, option.key))}
          title={option.description}
          type="button"
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}
