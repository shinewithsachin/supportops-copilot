// Status colours never carry meaning alone: every badge pairs a dot with a text label.

type Tone = "good" | "warning" | "serious" | "critical" | "neutral";

const STATUS: Record<string, { label: string; tone: Tone }> = {
  pending_review: { label: "Pending review", tone: "warning" },
  approved: { label: "Approved", tone: "good" },
  rejected: { label: "Rejected", tone: "critical" },
  open: { label: "Open", tone: "warning" },
  in_progress: { label: "In progress", tone: "neutral" },
  closed: { label: "Closed", tone: "good" },
  escalated: { label: "Escalated", tone: "serious" },
  resolved: { label: "Resolved", tone: "good" },
  high: { label: "High", tone: "critical" },
  normal: { label: "Normal", tone: "neutral" },
  low: { label: "Low", tone: "neutral" },
  paid: { label: "Paid", tone: "neutral" },
  pending: { label: "Awaiting payment", tone: "warning" },
  shipped: { label: "Shipped", tone: "neutral" },
  delivered: { label: "Delivered", tone: "good" },
  cancelled: { label: "Cancelled", tone: "critical" },
  refunded: { label: "Refunded", tone: "serious" },
};

const TONE_COLOR: Record<Tone, string> = {
  good: "var(--good)",
  warning: "var(--warning)",
  serious: "var(--serious)",
  critical: "var(--critical)",
  neutral: "var(--text-3)",
};

export function StatusBadge({ status }: { status: string }) {
  const meta = STATUS[status] ?? { label: status, tone: "neutral" as Tone };
  return (
    <span className="badge" data-status={status}>
      <span className="badge-dot" style={{ background: TONE_COLOR[meta.tone] }} />
      {meta.label}
    </span>
  );
}
