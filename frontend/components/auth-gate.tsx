"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ShieldCheck } from "lucide-react";
import { FormEvent, useState } from "react";
import { api } from "@/lib/api";

export function AuthGate({ children }: { children: React.ReactNode }) {
  const client = useQueryClient();
  const session = useQuery({ queryKey: ["auth", "me"], queryFn: api.me, retry: false });
  const [email, setEmail] = useState("admin@quantedge.local");
  const [password, setPassword] = useState("");
  const [setup, setSetup] = useState(false);
  const authenticate = useMutation({
    mutationFn: async () => {
      if (setup) await api.bootstrap(email, password);
      return api.login(email, password);
    },
    onSuccess: () => void client.invalidateQueries({ queryKey: ["auth"] }),
  });

  if (session.isPending) return <div className="auth-loading">Loading secure workspace…</div>;
  if (session.data) return children;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (setup && password.length < 12) return;
    authenticate.mutate();
  }

  return (
    <main className="auth-shell">
      <form className="auth-card" onSubmit={submit}>
        <div className="brand auth-brand"><span className="brand-mark">Q</span><div><strong>QuantEdge</strong><small>LOCAL MVP</small></div></div>
        <ShieldCheck className="auth-shield" />
        <span className="eyebrow">SECURE TRADING WORKSPACE</span>
        <h1>{setup ? "Create local owner" : "Welcome back"}</h1>
        <p>{setup ? "Provision the first administrator. This can only be completed once." : "Sign in to your persistent trading workspace."}</p>
        <label>Email<input type="email" required value={email} onChange={(event) => setEmail(event.target.value)} /></label>
        <label>Password<input type="password" required minLength={12} value={password} onChange={(event) => setPassword(event.target.value)} />{setup && <small className="field-help">Use at least 12 characters.</small>}</label>
        <button className="primary buy" disabled={authenticate.isPending}>{authenticate.isPending ? "Securing session…" : setup ? "Create owner" : "Sign in"}</button>
        {authenticate.error && <div className="error">{authenticate.error.message}</div>}
        <button type="button" className="auth-switch" onClick={() => setSetup(!setup)}>{setup ? "Owner already exists? Sign in" : "First run? Create local owner"}</button>
        <small>HTTP-only session · CSRF protected · paper or simulation mode</small>
      </form>
    </main>
  );
}
