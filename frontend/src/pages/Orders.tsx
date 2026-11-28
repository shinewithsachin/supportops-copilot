import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { StatusBadge } from "../components/StatusBadge";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { formatDate, formatRupees } from "../lib/format";
import type { Order } from "../lib/types";

const CSV_HEADER =
  "order_number,customer_name,customer_phone,total_amount,status,placed_at,items,carrier,tracking_number,tracking_url,shipped_at,delivered_at";

export function Orders() {
  const { me } = useAuth();
  const queryClient = useQueryClient();
  const [q, setQ] = useState("");
  const orders = useQuery({
    queryKey: ["orders", q],
    queryFn: () => api.get<Order[]>(`/orders${q ? `?q=${encodeURIComponent(q)}` : ""}`),
  });
  const importCsv = useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return api.upload<{ created: number; updated: number }>("/orders/import-csv", form);
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["orders"] }),
  });
  const canEdit = me?.role === "owner" || me?.role === "admin";

  return (
    <div className="stack" style={{ gap: 16 }}>
      <div className="page-head">
        <div>
          <h1>Orders</h1>
          <p>The agent looks these up only after the customer verifies the last 4 digits of their phone number.</p>
        </div>
        <input className="input" style={{ maxWidth: 260 }} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search order or customer" aria-label="Search orders" />
      </div>

      {canEdit && (
        <div className="card stack">
          <h2>Import from your store</h2>
          <p className="small muted" style={{ margin: 0 }}>
            Upload a CSV (re-uploading updates existing orders by order number), or call <code>POST /api/v1/orders/import</code> with JSON from your store backend.
          </p>
          <pre className="snippet">{CSV_HEADER}{"\n"}RC-1050,Asha Rao,9876500011,1499,shipped,2026-11-20T10:00:00+05:30,Lau Candle x2; Shila Coaster Set x1,India Post Speed Post,EE999999999IN,https://www.indiapost.gov.in,2026-11-22T10:00:00+05:30,</pre>
          <div className="row">
            <input className="input" style={{ maxWidth: 320 }} type="file" accept=".csv" aria-label="Orders CSV" onChange={(e) => e.target.files?.[0] && importCsv.mutate(e.target.files[0])} />
            {importCsv.data && (
              <span className="small">
                Imported: {importCsv.data.created} new, {importCsv.data.updated} updated
              </span>
            )}
            {importCsv.isError && <span className="error">{(importCsv.error as Error).message}</span>}
          </div>
        </div>
      )}

      <div className="card table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th>Order</th>
              <th>Customer</th>
              <th>Items</th>
              <th>Total</th>
              <th>Status</th>
              <th>Tracking</th>
              <th>Placed</th>
            </tr>
          </thead>
          <tbody>
            {orders.data?.map((o) => (
              <tr key={o.id}>
                <td>
                  <strong>{o.order_number}</strong>
                </td>
                <td>
                  {o.customer_name}
                  <div className="small muted">phone ending {o.customer_phone.slice(-4)}</div>
                </td>
                <td className="small">{o.items.map((i) => `${i.name} x${i.qty}`).join(", ")}</td>
                <td>{formatRupees(o.total_amount)}</td>
                <td>
                  <StatusBadge status={o.status} />
                </td>
                <td className="small mono">{o.tracking_number ?? "-"}</td>
                <td className="small muted">{formatDate(o.placed_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {orders.data?.length === 0 && <div className="empty">No orders yet.</div>}
      </div>
    </div>
  );
}
