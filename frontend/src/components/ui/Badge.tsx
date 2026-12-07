import type { ReactNode } from "react";

export type BadgeTone = "success" | "warning" | "error" | "info" | "neutral";

interface BadgeProps {
  tone?: BadgeTone;
  children: ReactNode;
}

export function Badge({ tone = "neutral", children }: BadgeProps) {
  return <span className={`badge badge-${tone}`}>{children}</span>;
}

export function toneForStatus(status: string): BadgeTone {
  switch (status) {
    case "completed":
    case "published":
    case "ready":
    case "low":
    case "high":
      return "success";
    case "running":
    case "analyzing":
    case "estimating":
    case "validating":
    case "simulated":
      return "info";
    case "pending":
    case "skipped":
    case "skipped_already_optimal":
    case "medium":
    case "completed_with_errors":
      return "warning";
    case "failed":
    case "rejected_validation":
    case "blocked":
    case "cancelled":
      return "error";
    default:
      return "neutral";
  }
}
