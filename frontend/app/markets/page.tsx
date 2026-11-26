"use client";
import { useEffect, useState } from "react";
import { AppShell } from "@/components/app-shell";
import { MarketBrowser } from "@/components/market-browser";
export default function MarketsPage() { const [query, setQuery] = useState(""); useEffect(() => setQuery(new URLSearchParams(window.location.search).get("symbol") ?? ""), []); return <AppShell><div className="workspace"><div className="title-row"><div><span className="eyebrow">MARKET DATA</span><h1>Markets</h1><p>Browse deterministic quotes, charts, and watchlists.</p></div></div><MarketBrowser query={query} onQueryChange={setQuery} onSelectSymbol={() => undefined} /></div></AppShell>; }
