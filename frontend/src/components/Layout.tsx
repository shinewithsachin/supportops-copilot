import { useQuery } from "@tanstack/react-query";
import { NavLink, Outlet } from "react-router";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import type { Refund, Ticket } from "../lib/types";

export function Layout() {
  const { me, signOut } = useAuth();
  const pending = useQuery({
    queryKey: ["refunds", "pending_review"],
    queryFn: () => api.get<Refund[]>("/refunds?status=pending_review"),
    refetchInterval: 15000,
  });
  const tickets = useQuery({
    queryKey: ["tickets", "open"],
    queryFn: () => api.get<Ticket[]>("/tickets?status=open"),
    refetchInterval: 15000,
  });

  const links: { to: string; label: string; count?: number }[] = [
    { to: "/", label: "Dashboard" },
    { to: "/inbox", label: "Inbox" },
    { to: "/approvals", label: "Approvals", count: pending.data?.length },
    { to: "/tickets", label: "Tickets", count: tickets.data?.length },
    { to: "/knowledge", label: "Knowledge base" },
    { to: "/orders", label: "Orders" },
    { to: "/playground", label: "Playground" },
    { to: "/settings", label: "Settings" },
  ];

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">SO</div>
          <div>
            SupportOps
            <small>{me?.tenant_name ?? "Copilot"}</small>
          </div>
        </div>
        <nav style={{ display: "contents" }}>
          {links.map((l) => (
            <NavLink key={l.to} to={l.to} end={l.to === "/"} className={({ isActive }) => `nav-link${isActive ? " active" : ""}`}>
              <span>{l.label}</span>
              {l.count ? <span className="nav-count">{l.count}</span> : null}
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-foot">
          <div style={{ fontWeight: 550, color: "var(--text)" }}>{me?.full_name}</div>
          <div className="small">{me?.email}</div>
          <button className="btn btn-sm" style={{ marginTop: 8 }} onClick={signOut}>
            Sign out
          </button>
        </div>
      </aside>
      <main className="main">
        <Outlet />
      </main>
    </div>
  );
}
