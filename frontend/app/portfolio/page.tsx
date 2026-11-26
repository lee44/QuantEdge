"use client";
import { useQuery } from "@tanstack/react-query";
import { WalletCards } from "lucide-react";
import { AppShell } from "@/components/app-shell";
import { api } from "@/lib/api";
const money = (value?: string) => value ? Number(value).toLocaleString("en-US", { style: "currency", currency: "USD" }) : "—";
export default function PortfolioPage() { const account = useQuery({ queryKey: ["account"], queryFn: api.account, refetchInterval: 5_000 }); return <AppShell><div className="workspace"><div className="title-row"><div><span className="eyebrow">HOLDINGS</span><h1>Portfolio</h1><p>Review positions, market value, and unrealized performance.</p></div></div><section className="panel positions">{account.data?.positions.length ? <table><thead><tr><th>Symbol</th><th>Quantity</th><th>Avg. entry</th><th>Market value</th><th>P&amp;L</th></tr></thead><tbody>{account.data.positions.map((position) => <tr key={position.symbol}><td><b>{position.symbol}</b></td><td>{position.quantity}</td><td>{money(position.average_entry_price)}</td><td>{money(position.market_value)}</td><td className={Number(position.unrealized_pl) >= 0 ? "positive" : "negative"}>{money(position.unrealized_pl)}</td></tr>)}</tbody></table> : <div className="empty"><WalletCards /><strong>No open positions</strong><span>Submit a simulated buy order to begin.</span></div>}</section></div></AppShell>; }
