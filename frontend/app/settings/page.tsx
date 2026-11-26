"use client";
import { useQuery } from "@tanstack/react-query";
import { AppShell } from "@/components/app-shell";
import { UserManagement } from "@/components/user-management";
import { api } from "@/lib/api";
export default function SettingsPage() { const me = useQuery({ queryKey: ["me"], queryFn: api.me }); return <AppShell><div className="workspace"><div className="title-row"><div><span className="eyebrow">WORKSPACE CONFIGURATION</span><h1>Settings</h1><p>Manage your account and administrative controls.</p></div></div>{me.data?.role === "ADMIN" && <UserManagement currentUserId={me.data.id} />}<section className="panel"><h2>Environment</h2><p className="settings-intro">Simulation is enabled by default. Brokerage secrets remain server-side and live trading is not available from the frontend.</p></section></div></AppShell>; }
