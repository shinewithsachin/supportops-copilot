import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { Check, Cross } from "../components/Icons";
import { StatusBadge } from "../components/StatusBadge";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { formatDate, formatRupees } from "../lib/format";
import type { Refund } from "../lib/types";

export function Approvals() {
  const [tab, setTab] = useState<"pending_review" | "">("pending_review");
  const refunds = useQuery({
    queryKey: ["refunds", tab],
    queryFn: () => api.get<Refund[]>(`/refunds${tab ? `?status=${tab}` : ""}`),
    refetchInterval: 10000,
  });

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Refund approvals</h1>
          <p>The agent never issues money. Each request waits here, paused in a durable LangGraph workflow, until a person decides.</p>
        </div>
        <div className="tabs">
          <button className={`tab ${tab === "pending_review" ? "active" : ""}`} onClick={() => setTab("pending_review")}>
            Pending
          </button>
          <button className={`tab ${tab === "" ? "active" : ""}`} onClick={() => setTab("")}>
            All
          </button>
        </div>
      </div>
      <div className="stack">
        {refunds.data?.length === 0 && <div className="card empty">Nothing waiting for approval.</div>}
        {refunds.data?.map((r) => <RefundCard key={r.id} refund={r} />)}
      </div>
    </div>
  );
}

function RefundCard({ refund }: { refund: Refund }) {
  const { me } = useAuth();
  const queryClient = useQueryClient();
  const [amount, setAmount] = useState(refund.requested_amount);
  const [note, setNote] = useState("");
  const canDecide = me?.role === "owner" || me?.role === "admin";
  const decide = useMutation({
    mutationFn: (decision: "approve" | "reject") =>
      api.post<Refund>(`/refunds/${refund.id}/decision`, {
        decision,
        amount: decision === "approve" ? amount : undefined,
        note: note || undefined,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["refunds"] });
      queryClient.invalidateQueries({ queryKey: ["analytics"] });
    },
  });
  const checks = refund.policy_check.checks ?? [];

  return (
    <div className="card stack">
      <div className="card-head" style={{ marginBottom: 0 }}>
        <div>
          <h2>
            {refund.reference} · Order {refund.order_number}
          </h2>
          <div className="small muted">
            {refund.customer_name} · requested {formatDate(refund.created_at)} · {formatRupees(refund.requested_amount)}
          </div>
        </div>
        <StatusBadge status={refund.status} />
      </div>
      <div>
        <div className="small muted">Customer's reason</div>
        <div>{refund.reason}</div>
      </div>
      <div>
        <div className="small muted" style={{ marginBottom: 4 }}>
          Automatic policy check:{" "}
          <strong style={{ color: "var(--text)" }}>
            {refund.policy_check.passed ? "all checks passed" : "needs a careful look"}
          </strong>
        </div>
        {checks.map((c) => (
          <div key={c.check} className="row small" style={{ gap: 6 }}>
            <span style={{ color: c.passed ? "var(--good-text)" : "var(--critical-text)", display: "inline-flex" }}>
              {c.passed ? <Check /> : <Cross />}
            </span>
            <span>{c.check}</span>
            <span className="muted">({c.detail})</span>
          </div>
        ))}
      </div>
      {refund.conversation_id && (
        <Link className="small" to={`/inbox/${refund.conversation_id}`}>
          View conversation
        </Link>
      )}
      {refund.status === "pending_review" ? (
        canDecide ? (
          <div className="row" style={{ alignItems: "flex-end" }}>
            <label className="field" style={{ width: 140 }}>
              Amount (Rs)
              <input className="input" type="number" min={0} max={Number(refund.requested_amount)} value={amount} onChange={(e) => setAmount(e.target.value)} />
            </label>
            <label className="field" style={{ flex: 1, minWidth: 200 }}>
              Note to customer (optional)
              <input className="input" value={note} onChange={(e) => setNote(e.target.value)} placeholder="e.g. Replacement shipping tomorrow" />
            </label>
            <button className="btn btn-primary" disabled={decide.isPending} onClick={() => decide.mutate("approve")}>
              Approve
            </button>
            <button className="btn btn-danger" disabled={decide.isPending} onClick={() => decide.mutate("reject")}>
              Reject
            </button>
          </div>
        ) : (
          <div className="small muted">Only owners and admins can decide refunds.</div>
        )
      ) : (
        <div className="small muted">
          Decided {formatDate(refund.decided_at)}
          {refund.approved_amount ? ` · approved ${formatRupees(refund.approved_amount)}` : ""}
          {refund.decision_note ? ` · "${refund.decision_note}"` : ""}
        </div>
      )}
      {decide.isError && <div className="error">{(decide.error as Error).message}</div>}
    </div>
  );
}
