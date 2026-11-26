"use client";

import { useQuery } from "@tanstack/react-query";
import { Lightbulb, ScanSearch } from "lucide-react";
import { api } from "@/lib/api";

export function Phase5Panel() {
  const screener = useQuery({ queryKey: ["screener"], queryFn: api.screener });
  const symbol = screener.data?.[0]?.symbol ?? "AAPL";
  const advice = useQuery({ queryKey: ["advisory", symbol], queryFn: () => api.advisory(symbol), enabled: Boolean(symbol) });
  return <section className="panel phase5-panel" id="strategies">
    <div className="panel-heading"><div><span className="eyebrow">ADVISORY LAB</span><h2>Market insights</h2></div><ScanSearch /></div>
    <p className="fine-print">Deterministic simulated analysis for research only. No recommendations can submit orders.</p>
    <div className="screener-list">{screener.data?.map((row) => <div key={row.symbol}><b>{row.symbol}</b><span>{row.trend}</span><strong className={Number(row.change_percent) >= 0 ? "positive" : "negative"}>{Number(row.change_percent).toFixed(2)}%</strong></div>)}</div>
    {advice.data && <div className="advice"><Lightbulb /><div><b>{symbol}: {advice.data.analysis.action.replaceAll("_", " ")}</b><span>{advice.data.analysis.reason}</span></div></div>}
  </section>;
}
