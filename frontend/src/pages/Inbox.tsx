import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router";
import { StatusBadge } from "../components/StatusBadge";
import { api } from "../lib/api";
import { formatDate, formatMs, timeAgo, TOOL_NAMES } from "../lib/format";
import type { Conversation, ConversationDetail, ConversationStatus } from "../lib/types";

const FILTERS = [
  { key: "", label: "All" },
  { key: "escalated", label: "Escalated" },
  { key: "open", label: "Open" },
  { key: "negative", label: "Rated unhelpful" },
];

export function Inbox() {
  const { conversationId } = useParams();
  const navigate = useNavigate();
  // The filter lives in the URL (/inbox?filter=escalated) so dashboard tiles can link to it.
  const [searchParams, setSearchParams] = useSearchParams();
  const requested = searchParams.get("filter") ?? "";
  const filter = FILTERS.some((f) => f.key === requested) ? requested : "";
  const query = filter ? `?filter=${filter}` : "";
  const setFilter = (key: string) => setSearchParams(key ? { filter: key } : {}, { replace: true });
  const list = useQuery({
    queryKey: ["conversations", filter],
    queryFn: () =>
      api.get<Conversation[]>(
        filter === "negative" ? "/conversations?feedback=negative" : `/conversations${filter ? `?status=${filter}` : ""}`,
      ),
    refetchInterval: 10000,
  });

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Inbox</h1>
          <p>Every customer conversation, with the agent's tools, sources and latency.</p>
        </div>
        <div className="tabs">
          {FILTERS.map((f) => (
            <button key={f.key} className={`tab ${filter === f.key ? "active" : ""}`} onClick={() => setFilter(f.key)}>
              {f.label}
            </button>
          ))}
        </div>
      </div>
      <div className="inbox">
        <div className="card conv-list">
          {list.data?.length === 0 && <div className="empty small">No conversations here.</div>}
          {list.data?.map((c) => (
            <button
              key={c.id}
              className={`conv-item ${c.id === conversationId ? "active" : ""}`}
              onClick={() => navigate(`/inbox/${c.id}${query}`)}
            >
              <div className="row" style={{ justifyContent: "space-between" }}>
                <strong className="small">{c.customer_name ?? `Visitor ${c.id.slice(0, 6)}`}</strong>
                <span className="small muted">{timeAgo(c.last_message_at)}</span>
              </div>
              <div className="conv-preview">{c.last_message ?? "(no messages)"}</div>
              <div className="row" style={{ marginTop: 4 }}>
                <StatusBadge status={c.status} />
                <span className="chip">{c.channel}</span>
              </div>
            </button>
          ))}
        </div>
        {conversationId ? <ConversationView id={conversationId} /> : <div className="card empty">Select a conversation.</div>}
      </div>
    </div>
  );
}

function ConversationView({ id }: { id: string }) {
  const queryClient = useQueryClient();
  const [reply, setReply] = useState("");
  const detail = useQuery({
    queryKey: ["conversation", id],
    queryFn: () => api.get<ConversationDetail>(`/conversations/${id}`),
    refetchInterval: 8000,
  });
  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["conversation", id] });
    queryClient.invalidateQueries({ queryKey: ["conversations"] });
  };
  const setStatus = useMutation({
    mutationFn: (status: ConversationStatus) => api.patch(`/conversations/${id}`, { status }),
    onSuccess: refresh,
  });
  const sendReply = useMutation({
    mutationFn: (content: string) => api.post(`/conversations/${id}/reply`, { content }),
    onSuccess: () => {
      setReply("");
      refresh();
    },
  });

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (reply.trim()) sendReply.mutate(reply.trim());
  }

  const c = detail.data;
  if (!c) return <div className="card empty">Loading...</div>;
  return (
    <div className="card stack">
      <div className="card-head" style={{ marginBottom: 0 }}>
        <div>
          <h2>{c.customer_name ?? `Visitor ${c.id.slice(0, 6)}`}</h2>
          <div className="small muted">
            Started {formatDate(c.started_at)} via {c.channel}
          </div>
        </div>
        <div className="row">
          <StatusBadge status={c.status} />
          {c.status !== "resolved" ? (
            <button className="btn btn-sm" onClick={() => setStatus.mutate("resolved")}>
              Mark resolved
            </button>
          ) : (
            <button className="btn btn-sm" onClick={() => setStatus.mutate("open")}>
              Reopen
            </button>
          )}
        </div>
      </div>
      <div className="stack" style={{ gap: 10 }}>
        {c.messages.map((m) => (
          <div key={m.id} className={`msg ${m.role}`} style={{ maxWidth: "88%" }}>
            <div className="msg-meta">
              {m.role === "customer" ? "Customer" : m.role === "human_agent" ? `Team (${m.model ?? "member"})` : "AI agent"} ·{" "}
              {formatDate(m.created_at)}
            </div>
            <div className="bubble">{m.content}</div>
            {m.role === "assistant" && (
              <div className="msg-meta">
                {m.tools_used.map((t, i) => (
                  <span key={`${t}-${i}`} className="chip">
                    {TOOL_NAMES[t] ?? t}
                  </span>
                ))}
                {m.sources.map((s) => (
                  <span key={s.title} className="chip">
                    Source: {s.title}
                  </span>
                ))}
                {m.guardrail_flag && <span className="chip">Guardrail: {m.guardrail_flag}</span>}
                {m.latency_ms != null && <span>{formatMs(m.latency_ms)}</span>}
                {m.input_tokens ? <span>{m.input_tokens + (m.output_tokens ?? 0)} tokens</span> : null}
                {m.feedback_score === 1 && <span className="chip">Rated helpful</span>}
                {m.feedback_score === 0 && <span className="chip">Rated unhelpful{m.feedback_comment ? `: ${m.feedback_comment}` : ""}</span>}
                {m.run_id && (
                  <span className="mono" title="LangSmith run id">
                    run {m.run_id.slice(0, 8)}
                  </span>
                )}
              </div>
            )}
          </div>
        ))}
      </div>
      <form className="row" onSubmit={onSubmit} style={{ flexWrap: "nowrap" }}>
        <input
          className="input"
          value={reply}
          onChange={(e) => setReply(e.target.value)}
          placeholder="Reply to the customer as a team member..."
          aria-label="Reply as team member"
        />
        <button className="btn btn-primary" disabled={!reply.trim() || sendReply.isPending}>
          Send
        </button>
      </form>
    </div>
  );
}
