"use client";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AppShell } from "@/components/app-shell";
import { api } from "@/lib/api";

export default function BotsPage() {
  const client = useQueryClient();
  const bots = useQuery({ queryKey: ["bots"], queryFn: api.bots });
  const [name, setName] = useState(""); const [symbol, setSymbol] = useState("AAPL"); const [error, setError] = useState("");
  const create = useMutation({ mutationFn: () => api.createBot({ name, symbol, strategy_id: "ema-trend", fast_period: 5, slow_period: 20, quantity: "1" }), onSuccess: () => { setName(""); setError(""); client.invalidateQueries({ queryKey: ["bots"] }); }, onError: (e: Error) => setError(e.message) });
  const change = useMutation({ mutationFn: ({ id, action }: { id: string; action: "start" | "stop" }) => api.changeBot(id, action), onSuccess: () => client.invalidateQueries({ queryKey: ["bots"] }), onError: (e: Error) => setError(e.message) });
  return <AppShell><div className="workspace"><div className="title-row"><div><span className="eyebrow">AUTOMATION · SIMULATION</span><h1>Trading bots</h1><p>Risk-gated strategy automation. Bots cannot trade live.</p></div></div>{error && <div className="error">{error}</div>}<section className="panel"><div className="panel-heading"><div><span className="eyebrow">CREATE BOT</span><h2>New EMA trend bot</h2></div></div><div className="settings-grid"><label>Name<input value={name} onChange={e => setName(e.target.value)} placeholder="Morning trend" /></label><label>Symbol<input value={symbol} onChange={e => setSymbol(e.target.value.toUpperCase())} /></label></div><button className="primary buy" disabled={!name || create.isPending} onClick={() => create.mutate()}>{create.isPending ? "Creating…" : "Create simulation bot"}</button></section><section className="panel" style={{ marginTop: 13 }}><div className="panel-heading"><div><span className="eyebrow">BOT FLEET</span><h2>{bots.data?.length ?? 0} configured bots</h2></div></div>{bots.isLoading ? <p className="settings-intro">Loading bots…</p> : bots.data?.length ? <div className="order-list">{bots.data.map(bot => <div key={bot.id}><b>{bot.name}</b><span>{bot.symbol} · EMA {bot.parameters.fast_period}/{bot.parameters.slow_period}</span><span className={`status ${bot.status === "RUNNING" ? "ok" : ""}`}>{bot.status}</span><button className="secondary" onClick={() => change.mutate({ id: bot.id, action: bot.status === "RUNNING" ? "stop" : "start" })}>{bot.status === "RUNNING" ? "Stop" : "Start"}</button></div>)}</div> : <div className="empty"><strong>No bots configured</strong><span>Create a simulation bot above to begin.</span></div>}</section></div></AppShell>;
}
