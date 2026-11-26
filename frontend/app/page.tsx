"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, Bell, Bot, ChartCandlestick, CircleDollarSign, LayoutDashboard, Octagon, Search, Settings, ShieldCheck, WalletCards } from "lucide-react";
import { OrderTicket } from "@/components/order-ticket";
import { api } from "@/lib/api";
import { AuthGate } from "@/components/auth-gate";
import { UserManagement } from "@/components/user-management";
import { MarketBrowser } from "@/components/market-browser";
import { useState } from "react";
import { Phase5Panel } from "@/components/phase5-panel";
import { Phase5Activity } from "@/components/phase5-activity";

const money = (value?: string) => value ? Number(value).toLocaleString("en-US", { style: "currency", currency: "USD" }) : "—";

export default function Dashboard() {
  return <AuthGate><AuthenticatedDashboard /></AuthGate>;
}

function AuthenticatedDashboard() {
  const client = useQueryClient();
  const [symbolQuery, setSymbolQuery] = useState("");
  const [orderSymbol, setOrderSymbol] = useState("AAPL");
  const account = useQuery({ queryKey: ["account"], queryFn: api.account, refetchInterval: 5_000 });
  const orders = useQuery({ queryKey: ["orders"], queryFn: api.orders, refetchInterval: 5_000 });
  const me = useQuery({ queryKey: ["me"], queryFn: api.me });
  const kill = useMutation({ mutationFn: api.setKillSwitch, onSuccess: () => void client.invalidateQueries() });
  const pnl = (account.data?.positions ?? []).reduce((sum, position) => sum + Number(position.unrealized_pl), 0);
  const tradingMode = account.data?.trading_mode ?? "SIMULATION";
  const isPaper = tradingMode === "PAPER";
  const environmentLabel = isPaper ? "paper trading" : "simulation";

  return (
    <div className="shell">
      <aside>
        <div className="brand"><span className="brand-mark">Q</span><div><strong>QuantEdge</strong><small>AI TRADING</small></div></div>
        <nav aria-label="Primary navigation">
          <a className="selected" href="#overview"><LayoutDashboard /> Overview</a>
          <a href="#markets"><ChartCandlestick /> Markets</a>
          <a href="#portfolio"><WalletCards /> Portfolio</a>
          <a href="#orders"><CircleDollarSign /> Orders</a>
          <a href="#strategies"><Activity /> Strategies</a>
          <a href="#bots"><Bot /> Trading bots</a>
          <a href="#risk"><ShieldCheck /> Risk center</a>
        </nav>
        <div className="aside-foot"><a href="#settings"><Settings /> Settings</a><div className="connection"><i /> {tradingMode} connected<small>{account.data?.data_source ?? "SIMULATED"} feed</small></div></div>
      </aside>
      <main>
        <header><div className="search"><Search /><input aria-label="Search symbols" placeholder="Search symbol…" value={symbolQuery} onChange={(event) => setSymbolQuery(event.target.value.toUpperCase())} onFocus={() => document.getElementById("markets")?.scrollIntoView({ behavior: "smooth", block: "center" })} /></div><div className="header-actions"><span className="market-open"><i /> {tradingMode}</span><button aria-label="Notifications"><Bell /></button><div className="avatar">QE</div></div></header>
        <div className="workspace" id="overview">
          <div className="title-row"><div><span className="eyebrow">TRADING WORKSPACE</span><h1>Good morning, Trader.</h1><p>Here is your {environmentLabel} portfolio and execution activity.</p></div><button className="kill" onClick={() => kill.mutate(true)} disabled={kill.isPending}><Octagon /> Activate kill switch</button></div>
          <div className="simulation-banner"><ShieldCheck /><div><strong>{isPaper ? "Alpaca paper trading environment" : "Safe simulation environment"}</strong><span>{isPaper ? "Orders use paper credentials and no real funds." : "No real funds or brokerage credentials are in use."}</span></div><span className="tag">{isPaper ? "PAPER DATA" : "SIMULATED DATA"}</span></div>
          {account.isError && <div className="error">The API is unavailable. Start the backend and retry.</div>}
          <div className="metrics">
            <article><span>Account equity</span><strong>{money(account.data?.equity)}</strong><small>{isPaper ? "Paper account balance" : "Simulated balance"}</small></article>
            <article><span>Buying power</span><strong>{money(account.data?.buying_power)}</strong><small>Cash only · no margin</small></article>
            <article><span>Unrealized P&amp;L</span><strong className={pnl >= 0 ? "positive" : "negative"}>{money(String(pnl))}</strong><small>Open positions</small></article>
            <article><span>Risk utilization</span><strong>{account.data?.positions.length ?? 0} / 10</strong><small>Active positions</small></article>
          </div>
          <MarketBrowser query={symbolQuery} onQueryChange={setSymbolQuery} onSelectSymbol={(symbol) => { setOrderSymbol(symbol); document.getElementById("ticket-title")?.scrollIntoView({ behavior: "smooth", block: "center" }); }} />
          {me.data?.role === "ADMIN" && <UserManagement currentUserId={me.data.id} />}
          <div className="dashboard-grid">
            <section className="panel chart-panel"><div className="panel-heading"><div><span className="eyebrow">PORTFOLIO</span><h2>Equity overview</h2></div><div className="ranges"><button>1D</button><button>1W</button><button className="active">1M</button><button>1Y</button></div></div><div className="chart-placeholder"><div className="grid-lines" /><svg viewBox="0 0 800 220" preserveAspectRatio="none"><path d="M0 190 C80 180 90 150 160 155 S250 110 320 125 S410 80 480 95 S570 40 640 55 S730 15 800 22" /></svg><span>Equity history begins after your first snapshot</span></div></section>
            <OrderTicket symbol={orderSymbol} onSymbolChange={setOrderSymbol} />
            <section className="panel positions" id="portfolio"><div className="panel-heading"><div><span className="eyebrow">HOLDINGS</span><h2>Open positions</h2></div><span>{account.data?.positions.length ?? 0} positions</span></div>{account.data?.positions.length ? <table><thead><tr><th>Symbol</th><th>Quantity</th><th>Avg. entry</th><th>Market value</th><th>P&amp;L</th></tr></thead><tbody>{account.data.positions.map((position) => <tr key={position.symbol}><td><b>{position.symbol}</b></td><td>{position.quantity}</td><td>{money(position.average_entry_price)}</td><td>{money(position.market_value)}</td><td className={Number(position.unrealized_pl) >= 0 ? "positive" : "negative"}>{money(position.unrealized_pl)}</td></tr>)}</tbody></table> : <div className="empty"><WalletCards /><strong>No open positions</strong><span>Submit a {environmentLabel} buy order to begin.</span></div>}</section>
            <section className="panel activity-panel" id="orders"><div className="panel-heading"><div><span className="eyebrow">EXECUTION</span><h2>Recent orders</h2></div><span>{orders.data?.length ?? 0} total</span></div><div className="order-list">{orders.data?.slice(0, 5).map((order) => <div key={order.id}><span className={`side ${order.side.toLowerCase()}`}>{order.side}</span><b>{order.symbol}</b><span>{order.quantity} shares</span><span className="order-status">{order.status.replaceAll("_", " ")}</span></div>)}{!orders.data?.length && <div className="empty compact"><CircleDollarSign /><strong>No order activity</strong><span>Your {environmentLabel} orders will appear here.</span></div>}</div></section>
            <Phase5Panel />
            <Phase5Activity />
          </div>
        </div>
      </main>
    </div>
  );
}

