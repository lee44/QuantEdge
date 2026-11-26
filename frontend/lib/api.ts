const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";

export type Account = {
  trading_mode: string;
  cash: string;
  equity: string;
  buying_power: string;
  data_source: string;
  positions: Array<{
    symbol: string;
    quantity: string;
    average_entry_price: string;
    market_price: string;
    market_value: string;
    unrealized_pl: string;
  }>;
};

export type Quote = { symbol: string; bid: string; ask: string; last: string; source: string };
export type Order = {
  id: string;
  symbol: string;
  side: "BUY" | "SELL";
  quantity: string;
  order_type: "MARKET" | "LIMIT";
  limit_price: string | null;
  status: string;
  filled_average_price: string | null;
  rejection_reason: string | null;
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({ detail: "Request failed" }));
    throw new Error(body.detail ?? `Request failed (${response.status})`);
  }
  return response.json() as Promise<T>;
}

export const api = {
  account: () => request<Account>("/account"),
  quote: (symbol: string) => request<Quote>(`/quotes/${symbol}`),
  orders: () => request<Order[]>("/orders"),
  submitOrder: (payload: object) => request<{ order: Order; risk_approved: boolean; risk_reasons: string[] }>(
    "/orders",
    { method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() }, body: JSON.stringify(payload) },
  ),
  setKillSwitch: (active: boolean) => request<{ active: boolean }>("/risk/kill-switch", {
    method: "PUT", body: JSON.stringify({ active, acknowledgment: "Confirmed in simulation workspace" }),
  }),
};

