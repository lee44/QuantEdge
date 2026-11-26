"use client";

import { useQuery } from "@tanstack/react-query";
import { Bell, Newspaper } from "lucide-react";
import { api } from "@/lib/api";

export function Phase5Activity() {
  const performance = useQuery({ queryKey: ["performance"], queryFn: api.performance });
  const notifications = useQuery({ queryKey: ["notifications"], queryFn: api.notifications });
  const news = useQuery({ queryKey: ["news"], queryFn: api.news });
  return <section className="phase5-activity" id="risk">
    <article className="panel"><div className="panel-heading"><div><span className="eyebrow">PERFORMANCE</span><h2>Ledger returns</h2></div></div><strong className="large-number">{performance.data ? `${Number(performance.data.return_percent).toFixed(2)}%` : "—"}</strong><p className="fine-print">Calculated from persisted simulation snapshots.</p></article>
    <article className="panel"><div className="panel-heading"><div><span className="eyebrow">NOTIFICATIONS</span><h2>Audit alerts</h2></div><Bell /></div>{notifications.data?.slice(0, 3).map((item) => <p className="activity-row" key={item.id}>{item.message}</p>)}{!notifications.data?.length && <p className="fine-print">No notifications yet.</p>}</article>
    <article className="panel"><div className="panel-heading"><div><span className="eyebrow">SIMULATED NEWS</span><h2>Research feed</h2></div><Newspaper /></div>{news.data?.slice(0, 3).map((item) => <p className="activity-row" key={item.id}><b>{item.symbol}</b> {item.title}</p>)}</article>
  </section>;
}
