import type { ButtonHTMLAttributes, HTMLAttributes, ReactNode } from "react";

function classes(...values: Array<string | false | null | undefined>): string {
  return values.filter(Boolean).join(" ");
}

export function Panel({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <section className={classes("panel", className)} {...props} />;
}

export function Button({ className, type = "button", ...props }: ButtonHTMLAttributes<HTMLButtonElement>) {
  return <button className={classes("button", className)} type={type} {...props} />;
}

export function StatusBadge({ tone, children }: { tone: "positive" | "warning" | "danger" | "info" | "muted"; children: ReactNode }) {
  return <span className={classes("status-badge", `status-badge--${tone}`)}>{children}</span>;
}

export function Metric({ label, value, detail }: { label: string; value: ReactNode; detail?: ReactNode }) {
  return (
    <div className="metric">
      <span className="metric__label">{label}</span>
      <strong className="metric__value">{value}</strong>
      {detail ? <span className="metric__detail">{detail}</span> : null}
    </div>
  );
}
