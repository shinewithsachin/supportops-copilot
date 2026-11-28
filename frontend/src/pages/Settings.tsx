import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import type { TeamMember, Tenant, TenantSettings } from "../lib/types";

export function Settings() {
  const tenant = useQuery({ queryKey: ["tenant"], queryFn: () => api.get<Tenant>("/tenant") });
  if (!tenant.data) return <div className="empty">Loading...</div>;
  // Keyed on the tenant so the form's initial state resets if the tenant changes.
  return <SettingsForms key={tenant.data.id} tenant={tenant.data} />;
}

function SettingsForms({ tenant }: { tenant: Tenant }) {
  const { me } = useAuth();
  const queryClient = useQueryClient();
  const canEdit = me?.role === "owner" || me?.role === "admin";
  const [name, setName] = useState(tenant.name);
  const [settings, setSettings] = useState<TenantSettings>(tenant.settings);
  const team = useQuery({ queryKey: ["team"], queryFn: () => api.get<TeamMember[]>("/tenant/users") });

  const save = useMutation({
    mutationFn: () => api.patch<Tenant>("/tenant", { name, settings }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["tenant"] }),
  });
  const rotate = useMutation({
    mutationFn: () => api.post<Tenant>("/tenant/rotate-widget-key"),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["tenant"] }),
  });

  const [member, setMember] = useState({ full_name: "", email: "", password: "", role: "agent" });
  const invite = useMutation({
    mutationFn: () => api.post<TeamMember>("/tenant/users", member),
    onSuccess: () => {
      setMember({ full_name: "", email: "", password: "", role: "agent" });
      queryClient.invalidateQueries({ queryKey: ["team"] });
    },
  });

  const setField = <K extends keyof TenantSettings>(key: K, value: TenantSettings[K]) =>
    setSettings((s) => ({ ...s, [key]: value }));
  const origin = window.location.origin;
  const snippet = `<script src="${origin}/embed.js" data-widget-key="${tenant.widget_key}" data-color="${settings.brand_color}" async></script>`;

  function onSave(e: FormEvent) {
    e.preventDefault();
    save.mutate();
  }

  return (
    <div className="stack" style={{ gap: 16 }}>
      <div className="page-head">
        <div>
          <h1>Settings</h1>
          <p>Business details the agent uses, your website widget and your team.</p>
        </div>
      </div>
      <div className="grid grid-2">
        <form className="card stack" onSubmit={onSave}>
          <h2>Business</h2>
          <label className="field">
            Business name
            <input className="input" value={name} onChange={(e) => setName(e.target.value)} disabled={!canEdit} />
          </label>
          <label className="field">
            Chat welcome message
            <input className="input" value={settings.welcome_message} onChange={(e) => setField("welcome_message", e.target.value)} disabled={!canEdit} />
          </label>
          <div className="row" style={{ flexWrap: "nowrap" }}>
            <label className="field" style={{ flex: 1 }}>
              Brand colour
              <input className="input" type="color" value={settings.brand_color} onChange={(e) => setField("brand_color", e.target.value)} disabled={!canEdit} style={{ height: 40, padding: 4 }} />
            </label>
            <label className="field" style={{ flex: 1 }}>
              Damage report window (days)
              <input className="input" type="number" min={0} max={60} value={settings.refund_window_days} onChange={(e) => setField("refund_window_days", Number(e.target.value))} disabled={!canEdit} />
            </label>
          </div>
          <label className="field">
            Support hours
            <input className="input" value={settings.support_hours ?? ""} onChange={(e) => setField("support_hours", e.target.value || null)} disabled={!canEdit} />
          </label>
          <label className="field">
            WhatsApp number (shown to customers)
            <input className="input" value={settings.whatsapp ?? ""} onChange={(e) => setField("whatsapp", e.target.value || null)} disabled={!canEdit} />
          </label>
          {canEdit && (
            <button className="btn btn-primary" disabled={save.isPending}>
              {save.isSuccess && !save.isPending ? "Saved" : "Save changes"}
            </button>
          )}
          {save.isError && <div className="error">{(save.error as Error).message}</div>}
        </form>

        <div className="stack">
          <div className="card stack">
            <h2>Website chat widget</h2>
            <p className="small muted" style={{ margin: 0 }}>
              Paste this before <code>&lt;/body&gt;</code> on your store. It adds a chat button that opens the assistant.
            </p>
            <pre className="snippet">{snippet}</pre>
            <div className="row">
              <button className="btn btn-sm" onClick={() => navigator.clipboard?.writeText(snippet)}>
                Copy snippet
              </button>
              <a className="btn btn-sm" href={`/widget/${tenant.widget_key}`} target="_blank" rel="noreferrer">
                Open widget
              </a>
              {canEdit && (
                <button
                  className="btn btn-sm btn-danger"
                  onClick={() => {
                    if (window.confirm("Rotate the widget key? The old snippet will stop working.")) rotate.mutate();
                  }}
                >
                  Rotate key
                </button>
              )}
            </div>
          </div>

          <div className="card stack">
            <h2>Team</h2>
            {team.data?.map((m) => (
              <div key={m.id} className="row" style={{ justifyContent: "space-between" }}>
                <span>
                  {m.full_name} <span className="small muted">{m.email}</span>
                </span>
                <span className="chip">{m.role}</span>
              </div>
            ))}
            {canEdit && (
              <form
                className="stack"
                style={{ gap: 8 }}
                onSubmit={(e) => {
                  e.preventDefault();
                  invite.mutate();
                }}
              >
                <div className="row" style={{ flexWrap: "nowrap" }}>
                  <input className="input" placeholder="Full name" value={member.full_name} onChange={(e) => setMember({ ...member, full_name: e.target.value })} required minLength={2} />
                  <select className="select" style={{ width: 120 }} value={member.role} onChange={(e) => setMember({ ...member, role: e.target.value })} aria-label="Role">
                    <option value="agent">Agent</option>
                    <option value="admin">Admin</option>
                  </select>
                </div>
                <div className="row" style={{ flexWrap: "nowrap" }}>
                  <input className="input" type="email" placeholder="Email" value={member.email} onChange={(e) => setMember({ ...member, email: e.target.value })} required />
                  <input className="input" type="password" placeholder="Temporary password" value={member.password} onChange={(e) => setMember({ ...member, password: e.target.value })} required minLength={8} />
                </div>
                <button className="btn" disabled={invite.isPending}>
                  Add team member
                </button>
                {invite.isError && <div className="error">{(invite.error as Error).message}</div>}
              </form>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
