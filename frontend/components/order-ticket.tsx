"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "@/lib/api";

type OrderTicketProps = {
  symbol: string;
  onSymbolChange: (symbol: string) => void;
};

export function OrderTicket({ symbol, onSymbolChange }: OrderTicketProps) {
  const client = useQueryClient();
  const [side, setSide] = useState<"BUY" | "SELL">("BUY");
  const [quantity, setQuantity] = useState("1");
  const [message, setMessage] = useState<string | null>(null);
  const quote = useQuery({ queryKey: ["quote", symbol], queryFn: () => api.quote(symbol), enabled: symbol.length > 0 });
  const order = useMutation({
    mutationFn: () => api.submitOrder({ symbol, side, quantity, order_type: "MARKET" }),
    onSuccess: (result) => {
      setMessage(result.risk_approved ? `Order ${result.order.status.toLowerCase()}.` : result.risk_reasons.join(" · "));
      void client.invalidateQueries({ queryKey: ["account"] });
      void client.invalidateQueries({ queryKey: ["orders"] });
    },
    onError: (error: Error) => setMessage(error.message),
  });
  const estimate = Number(quantity || 0) * Number(side === "BUY" ? quote.data?.ask : quote.data?.bid);

  return (
    <section className="panel order-ticket" aria-labelledby="ticket-title">
      <div className="panel-heading"><div><span className="eyebrow">SIMULATED EXECUTION</span><h2 id="ticket-title">Order ticket</h2></div><span className="status ok">Risk online</span></div>
      <div className="segmented" role="group" aria-label="Order side">
        <button className={side === "BUY" ? "active buy" : ""} onClick={() => setSide("BUY")}>Buy</button>
        <button className={side === "SELL" ? "active sell" : ""} onClick={() => setSide("SELL")}>Sell</button>
      </div>
      <label>Symbol<input value={symbol} onChange={(e) => onSymbolChange(e.target.value.toUpperCase())} maxLength={10} /></label>
      <div className="quote-line"><span>Bid <strong>${quote.data?.bid ?? "—"}</strong></span><span>Ask <strong>${quote.data?.ask ?? "—"}</strong></span></div>
      <label>Quantity<input type="number" min="0.000001" step="1" value={quantity} onChange={(e) => setQuantity(e.target.value)} /></label>
      <div className="estimate"><span>Estimated value</span><strong>${Number.isFinite(estimate) ? estimate.toLocaleString(undefined, { maximumFractionDigits: 2 }) : "—"}</strong></div>
      <button className={`primary ${side.toLowerCase()}`} disabled={order.isPending || !quote.data} onClick={() => order.mutate()}>{order.isPending ? "Validating…" : `Review & ${side.toLowerCase()}`}</button>
      <p className="fine-print">All orders pass centralized risk controls. Simulated fills do not represent market execution.</p>
      {message && <div className="notice" role="status">{message}</div>}
    </section>
  );
}

