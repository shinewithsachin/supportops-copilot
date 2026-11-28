const compact = new Intl.NumberFormat("en-IN", { notation: "compact", maximumFractionDigits: 1 });
const whole = new Intl.NumberFormat("en-IN");

export function formatCount(n: number): string {
  return n >= 10000 ? compact.format(n) : whole.format(n);
}

export function formatRupees(value: string | number): string {
  const n = typeof value === "string" ? Number(value) : value;
  return `Rs ${whole.format(Math.round(n))}`;
}

export function formatPercent(value: number | null | undefined): string {
  return value === null || value === undefined ? "No data" : `${Math.round(value * 100)}%`;
}

export function formatMs(value: number | null | undefined): string {
  if (value === null || value === undefined) return "No data";
  return value >= 1000 ? `${(value / 1000).toFixed(1)} s` : `${Math.round(value)} ms`;
}

export function timeAgo(iso: string): string {
  const seconds = Math.round((Date.now() - new Date(iso).getTime()) / 1000);
  if (seconds < 60) return "just now";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  return new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}

export function formatDate(iso: string | null): string {
  if (!iso) return "-";
  return new Date(iso).toLocaleString("en-IN", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export const TOOL_NAMES: Record<string, string> = {
  search_knowledge_base: "Knowledge search",
  get_order_status: "Order lookup",
  request_refund: "Refund request",
  escalate_to_human: "Escalation",
  refund_workflow: "Refund workflow",
};
