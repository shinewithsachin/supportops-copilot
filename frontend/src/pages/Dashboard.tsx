import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { DailyColumns, HBarList, StatTile } from "../components/Charts";
import { StatusBadge } from "../components/StatusBadge";
import { api } from "../lib/api";
import { formatCount, formatMs, formatPercent, timeAgo, TOOL_NAMES } from "../lib/format";
import type { Analytics, Conversation, Health } from "../lib/types";

const RANGES = [7, 30, 90] as const;

export function Dashboard() {
  const [days, setDays] = useState<(typeof RANGES)[number]>(7);
  const summary = useQuery({
    queryKey: ["analytics", days],
    queryFn: () => api.get<Analytics>(`/analytics/summary?days=${days}`),
    refetchInterval: 20000,
  });
  const recent = useQuery({
    queryKey: ["conversations", "recent"],
    queryFn: () => api.get<Conversation[]>("/conversations?limit=6"),
  });
  const health = useQuery({ queryKey: ["health"], queryFn: () => api.get<Health>("/health") });
  const a = summary.data;

  return (
    <div className="stack" style={{ gap: 16 }}>
      <div className="page-head">
        <div>
          <h1>Dashboard</h1>
          <p>
            How the AI agent is doing for your customers.
            {health.data && (
              <span className="small">
                {" "}
                Model <code>{health.data.llm}</code>, retrieval <code>{health.data.vector_backend}</code>.
              </span>
            )}
          </p>
        </div>
        <div className="tabs" role="tablist" aria-label="Date range">
          {RANGES.map((r) => (
            <button key={r} role="tab" aria-selected={days === r} className={`tab ${days === r ? "active" : ""}`} onClick={() => setDays(r)}>
              Last {r} days
            </button>
          ))}
        </div>
      </div>

      {summary.isError && <div className="error">Could not load analytics: {(summary.error as Error).message}</div>}

      <div className="grid grid-4">
        <StatTile label="Conversations" to="/inbox" value={a ? formatCount(a.conversations) : "-"} note={a ? `${formatCount(a.customer_messages)} customer messages` : undefined} />
        <StatTile label="Resolved by AI" to="/inbox?filter=escalated" value={a ? formatPercent(a.ai_resolution_rate) : "-"} note={a ? `${a.escalated_conversations} escalated to the team` : undefined} />
        <StatTile label="Pending refund approvals" to="/approvals" value={a ? String(a.pending_refunds) : "-"} note={a ? `${a.open_tickets} open tickets` : undefined} />
        <StatTile label="Helpful answers" to="/inbox?filter=negative" value={a ? formatPercent(a.helpful_rate) : "-"} note={a ? `${a.feedback_count} ratings` : undefined} />
        <StatTile label="Average reply time" value={a ? formatMs(a.avg_latency_ms) : "-"} note={a ? `p95 ${formatMs(a.p95_latency_ms)}` : undefined} />
        <StatTile label="Tokens used" value={a ? formatCount(a.input_tokens + a.output_tokens) : "-"} note={a ? `est. $${a.estimated_cost_usd.toFixed(4)}` : undefined} />
        <StatTile label="Blocked prompt injections" value={a ? String(a.guardrail_blocks) : "-"} />
        <StatTile
          label="LangSmith tracing"
          href={a?.tracing_enabled ? "https://smith.langchain.com" : undefined}
          value={a ? (a.tracing_enabled ? "On" : "Off") : "-"}
          note={a?.tracing_enabled ? `project ${a.langsmith_project}` : "set LANGSMITH_API_KEY to enable"}
        />
      </div>

      <div className="grid grid-2">
        <div className="card">
          <DailyColumns label="Customer messages per day" data={(a?.daily ?? []).map((d) => ({ day: d.day, value: d.customer_messages }))} />
        </div>
        <div className="card">
          <div className="card-head">
            <h2>Tool calls by the agent</h2>
          </div>
          <HBarList rows={Object.entries(a?.tool_usage ?? {}).map(([k, v]) => ({ label: TOOL_NAMES[k] ?? k, value: v }))} />
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <h2>Recent conversations</h2>
          <Link to="/inbox" className="small">
            Open inbox
          </Link>
        </div>
        {recent.data?.length ? (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Last message</th>
                  <th>Status</th>
                  <th>Messages</th>
                  <th>When</th>
                </tr>
              </thead>
              <tbody>
                {recent.data.map((c) => (
                  <tr key={c.id}>
                    <td>
                      <Link to={`/inbox/${c.id}`}>{c.last_message ?? "(empty)"}</Link>
                    </td>
                    <td>
                      <StatusBadge status={c.status} />
                    </td>
                    <td>{c.message_count}</td>
                    <td className="muted">{timeAgo(c.last_message_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="empty small">
            No conversations yet. Try the <Link to="/playground">Playground</Link>.
          </div>
        )}
      </div>
    </div>
  );
}
