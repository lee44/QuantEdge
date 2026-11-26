"use client";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { AppShell } from "@/components/app-shell";
import { OrderTicket } from "@/components/order-ticket";
import { api } from "@/lib/api";
export default function OrdersPage() { const [symbol, setSymbol] = useState("AAPL"); const orders = useQuery({ queryKey: ["orders"], queryFn: api.orders, refetchInterval: 5_000 }); return <AppShell><div className="workspace"><div className="title-row"><div><span className="eyebrow">EXECUTION</span><h1>Orders</h1><p>Submit, monitor, and cancel simulated or paper orders.</p></div></div><div className="dashboard-grid"><OrderTicket symbol={symbol} onSymbolChange={setSymbol} /><section className="panel activity-panel"><div className="panel-heading"><h2>Order history</h2><span>{orders.data?.length ?? 0} total</span></div><div className="order-list">{orders.data?.map((order) => <div key={order.id}><span className={`side ${order.side.toLowerCase()}`}>{order.side}</span><b>{order.symbol}</b><span>{order.quantity} shares</span><span className="order-status">{order.status.replaceAll("_", " ")}</span></div>)}</div></section></div></div></AppShell>; }
