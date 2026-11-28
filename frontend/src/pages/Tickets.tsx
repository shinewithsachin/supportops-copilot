import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { StatusBadge } from "../components/StatusBadge";
import { api } from "../lib/api";
import { formatDate } from "../lib/format";
import type { Ticket } from "../lib/types";

export function Tickets() {
  const queryClient = useQueryClient();
  const [filter, setFilter] = useState("open");
  const tickets = useQuery({
    queryKey: ["tickets", filter],
    queryFn: () => api.get<Ticket[]>(`/tickets${filter ? `?status=${filter}` : ""}`),
    refetchInterval: 10000,
  });
  const update = useMutation({
    mutationFn: ({ id, status }: { id: string; status: Ticket["status"] }) => api.patch(`/tickets/${id}`, { status }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["tickets"] }),
  });

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Tickets</h1>
          <p>Escalations the agent handed to your team, with a summary so you don't need to read the whole chat.</p>
        </div>
        <div className="tabs">
          {[
            ["open", "Open"],
            ["in_progress", "In progress"],
            ["closed", "Closed"],
            ["", "All"],
          ].map(([key, label]) => (
            <button key={key} className={`tab ${filter === key ? "active" : ""}`} onClick={() => setFilter(key)}>
              {label}
            </button>
          ))}
        </div>
      </div>
      <div className="card table-wrap">
        {tickets.data?.length === 0 ? (
          <div className="empty">No tickets here.</div>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Ticket</th>
                <th>Summary</th>
                <th>Priority</th>
                <th>Status</th>
                <th>Created</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {tickets.data?.map((t) => (
                <tr key={t.id}>
                  <td>
                    <strong>{t.reference}</strong>
                    <div className="small muted">{t.subject}</div>
                  </td>
                  <td style={{ maxWidth: 360 }}>
                    {t.summary}
                    {t.conversation_id && (
                      <div>
                        <Link className="small" to={`/inbox/${t.conversation_id}`}>
                          Open conversation
                        </Link>
                      </div>
                    )}
                  </td>
                  <td>
                    <StatusBadge status={t.priority} />
                  </td>
                  <td>
                    <StatusBadge status={t.status} />
                  </td>
                  <td className="muted small">{formatDate(t.created_at)}</td>
                  <td>
                    <select
                      className="select"
                      value={t.status}
                      aria-label={`Change status of ${t.reference}`}
                      onChange={(e) => update.mutate({ id: t.id, status: e.target.value as Ticket["status"] })}
                    >
                      <option value="open">Open</option>
                      <option value="in_progress">In progress</option>
                      <option value="closed">Closed</option>
                    </select>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
