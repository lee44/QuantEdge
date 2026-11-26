const configuredApiUrl = process.env.NEXT_PUBLIC_API_URL;
const API_URL = configuredApiUrl ?? (
  typeof window === "undefined"
    ? "http://localhost:8000/api/v1"
    : `${window.location.protocol}//${window.location.hostname}:8000/api/v1`
);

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
export type Assets = { symbols: string[] };
export type Bar = { symbol: string; timestamp: string; open: string; high: string; low: string; close: string; volume: number; source: string };
export type WatchlistItem = { symbol: string; created_at: string };
export type Order = {
  id: string;
  client_order_id: string;
  broker_order_id: string | null;
  symbol: string;
  side: "BUY" | "SELL";
  quantity: string;
  order_type: "MARKET" | "LIMIT";
  limit_price: string | null;
  status: string;
  filled_average_price: string | null;
  rejection_reason: string | null;
};
export type User = { id: string; email: string; role: "ADMIN" | "TRADER" | "ANALYST" | "VIEWER"; is_active: boolean };

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const csrf = typeof document === "undefined"
    ? undefined
    : document.cookie.split("; ").find((item) => item.startsWith("qe_csrf="))?.split("=")[1];
  const response = await fetch(`${API_URL}${path}`, {
    ...init,
    credentials: "include",
    headers: { "Content-Type": "application/json", ...(csrf ? { "X-CSRF-Token": decodeURIComponent(csrf) } : {}), ...init?.headers },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({ detail: "Request failed" }));
    const detail = Array.isArray(body.detail)
      ? body.detail.map((item: { loc?: unknown[]; msg?: string }) => {
          const field = item.loc?.at(-1);
          return field ? `${String(field)}: ${item.msg ?? "Invalid value"}` : (item.msg ?? "Invalid value");
        }).join("; ")
      : typeof body.detail === "string" ? body.detail : `Request failed (${response.status})`;
    throw new Error(detail);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export const api = {
  me: () => request<{ id: string; email: string; role: string }>("/auth/me"),
  users: () => request<User[]>("/auth/users"),
  createUser: (payload: { email: string; password: string; role: User["role"] }) => request<User>("/auth/users", { method: "POST", body: JSON.stringify(payload) }),
  updateUser: (id: string, payload: { role?: User["role"]; active?: boolean }) => request<User>(`/auth/users/${id}`, { method: "PATCH", body: JSON.stringify(payload) }),
  revokeUserSessions: (id: string) => request<void>(`/auth/users/${id}/revoke-sessions`, { method: "POST" }),
  login: (email: string, password: string) => request<{ id: string; email: string; role: string }>("/auth/login", {
    method: "POST", body: JSON.stringify({ email, password }),
  }),
  bootstrap: (email: string, password: string) => request<{ id: string; email: string; role: string }>("/auth/bootstrap", {
    method: "POST", body: JSON.stringify({ email, password }),
  }),
  logout: () => request<void>("/auth/logout", { method: "POST" }),
  account: () => request<Account>("/account"),
  assets: () => request<Assets>("/assets"),
  quote: (symbol: string) => request<Quote>(`/quotes/${symbol}`),
  bars: (symbol: string, limit = 30) => request<Bar[]>(`/bars/${symbol}?limit=${limit}`),
  watchlist: () => request<WatchlistItem[]>("/watchlist"),
  addWatchlist: (symbol: string) => request<WatchlistItem>("/watchlist", { method: "POST", body: JSON.stringify({ symbol }) }),
  removeWatchlist: (symbol: string) => request<void>(`/watchlist/${symbol}`, { method: "DELETE" }),
  orders: () => request<Order[]>("/orders"),
  submitOrder: (payload: object) => request<{ order: Order; risk_approved: boolean; risk_reasons: string[] }>(
    "/orders",
    { method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() }, body: JSON.stringify(payload) },
  ),
  setKillSwitch: (active: boolean) => request<{ active: boolean }>("/risk/kill-switch", {
    method: "PUT", body: JSON.stringify({ active, acknowledgment: "Confirmed in simulation workspace" }),
  }),
};

