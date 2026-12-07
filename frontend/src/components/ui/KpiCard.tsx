import type { ReactNode } from "react";

interface KpiCardProps {
  label: string;
  value: string | number;
  meta?: string;
  highlight?: boolean;
  tone?: "default" | "success" | "error";
  badge?: ReactNode;
}

export function KpiCard({
  label,
  value,
  meta,
  highlight = false,
  tone = "default",
  badge,
}: KpiCardProps) {
  const valueStyle =
    tone === "success"
      ? { color: "var(--color-success)" }
      : tone === "error"
        ? { color: "var(--color-error)" }
        : undefined;

  return (
    <article className={`kpi-card ${highlight ? "kpi-card-highlight" : ""}`}>
      <div className="kpi-head">
        <span>{label}</span>
        {badge}
      </div>
      <strong className="kpi-value tabular" style={valueStyle}>
        {value}
      </strong>
      {meta && <span className="kpi-meta">{meta}</span>}
    </article>
  );
}
