import { useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate } from "react-router";
import { request } from "../lib/api";
import { useAuth } from "../lib/auth";

interface TokenOut {
  access_token: string;
}

export function Login() {
  const { me, signIn } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("rooh.owner@example.com");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (me) return <Navigate to="/" replace />;

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await request<TokenOut>("/auth/login", {
        method: "POST",
        auth: false,
        body: JSON.stringify({ email, password }),
      });
      await signIn(res.access_token);
      navigate("/");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-page">
      <form className="card auth-card stack" onSubmit={onSubmit}>
        <div>
          <h1>Sign in</h1>
          <p className="muted">SupportOps Copilot team dashboard</p>
        </div>
        <label className="field">
          Email
          <input className="input" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="email" />
        </label>
        <label className="field">
          Password
          <input className="input" type="password" value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete="current-password" />
        </label>
        {error && <div className="error">{error}</div>}
        <button className="btn btn-primary" disabled={busy}>
          {busy ? "Signing in..." : "Sign in"}
        </button>
        {/* Demo logins exist only where `python -m app.seed` ran, so show the hint in dev builds only. */}
        {import.meta.env.DEV && (
          <div className="demo-box">
            Demo account (after <code>python -m app.seed</code>): <strong>rooh.owner@example.com</strong> /{" "}
            <strong>demo12345</strong>
          </div>
        )}
        <p className="small muted" style={{ margin: 0 }}>
          New business? <Link to="/register">Create an account</Link>
        </p>
      </form>
    </div>
  );
}

export function Register() {
  const { signIn } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState({ business_name: "", full_name: "", email: "", password: "" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const set = (key: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setForm((f) => ({ ...f, [key]: e.target.value }));

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await request<TokenOut>("/auth/register", {
        method: "POST",
        auth: false,
        body: JSON.stringify(form),
      });
      await signIn(res.access_token);
      navigate("/knowledge");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-page">
      <form className="card auth-card stack" onSubmit={onSubmit}>
        <div>
          <h1>Create your workspace</h1>
          <p className="muted">One workspace per business. You can invite your team later.</p>
        </div>
        <label className="field">
          Business name
          <input className="input" value={form.business_name} onChange={set("business_name")} required minLength={2} />
        </label>
        <label className="field">
          Your name
          <input className="input" value={form.full_name} onChange={set("full_name")} required minLength={2} />
        </label>
        <label className="field">
          Email
          <input className="input" type="email" value={form.email} onChange={set("email")} required />
        </label>
        <label className="field">
          Password (8+ characters)
          <input className="input" type="password" value={form.password} onChange={set("password")} required minLength={8} />
        </label>
        {error && <div className="error">{error}</div>}
        <button className="btn btn-primary" disabled={busy}>
          {busy ? "Creating..." : "Create workspace"}
        </button>
        <p className="small muted" style={{ margin: 0 }}>
          Already have an account? <Link to="/login">Sign in</Link>
        </p>
      </form>
    </div>
  );
}
