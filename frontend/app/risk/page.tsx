"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Octagon, ShieldCheck } from "lucide-react";
import { AppShell } from "@/components/app-shell";
import { api } from "@/lib/api";
export default function RiskPage() { const client = useQueryClient(); const account = useQuery({ queryKey: ["account"], queryFn: api.account }); const kill = useMutation({ mutationFn: api.setKillSwitch, onSuccess: () => void client.invalidateQueries() }); return <AppShell><div className="workspace"><div className="title-row"><div><span className="eyebrow">SAFETY CONTROLS</span><h1>Risk center</h1><p>Review account state and control simulated order intake.</p></div><button className="kill" onClick={() => kill.mutate(true)} disabled={kill.isPending}><Octagon /> Activate kill switch</button></div><section className="panel"><div className="panel-heading"><div><ShieldCheck /><h2>Trading safeguards</h2></div></div><p className="settings-intro">Every order is validated by the centralized risk service before submission. Current positions: {account.data?.positions.length ?? 0} / 10.</p></section></div></AppShell>; }
