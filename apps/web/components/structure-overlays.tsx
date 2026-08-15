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

const OPTIONS: Array<{ key: keyof OverlayState; label: string }> = [
  { key: "structure", label: "STRUCTURE" },
  { key: "bosChoch", label: "BOS / CHOCH" },
  { key: "previousDay", label: "PDH / PDL" },
  { key: "previousWeek", label: "PWH / PWL" },
  { key: "equalLevels", label: "EQH / EQL" },
  { key: "liquidity", label: "LIQUIDITY" },
  { key: "breakouts", label: "BREAKOUTS" },
  { key: "sessions", label: "SESSIONS" },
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
          type="button"
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}
