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
export type AssetSearch = { assets: Array<{ symbol: string; name: string }> };
export type AlpacaFields = Record<string, unknown>;
export type AssetMarket = { symbol: string; source: string; asset: AlpacaFields; snapshot: AlpacaFields; bars: AlpacaFields[] };
export type AssetIntraday = { symbol: string; period: 'today' | '7d'; source: string; bars: AlpacaFields[] };
export type AssetForecast = { symbol: string; source: 'ALPACA_IEX'; model: string; tokenizer: string; interval: '1d' | '1h'; generated_at: string; input_end: string; bars: Array<{ t: string; o: number; h: number; l: number; c: number; v: number }> };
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
  filled_quantity: string;
  filled_average_price: string | null;
  rejection_reason: string | null;
  created_at: string;
};
export type ConnectedOrder = { id: string; client_order_id: string; symbol: string; side: string; quantity: string; order_type: string; status: string; filled_quantity: string; filled_average_price: string | null; submitted_at: string | null };
export type User = { id: string; email: string; role: "ADMIN" | "TRADER" | "ANALYST" | "VIEWER"; is_active: boolean };
export type CredentialName = 'alpaca_api_key' | 'alpaca_secret_key' | 'alpaca_paper_api_key' | 'alpaca_paper_secret_key' | 'alpaca_live_api_key' | 'alpaca_live_secret_key' | 'alpaca_market_data_source' | 'openai_api_key' | 'tauric_api_key' | 'local_llm_host' | 'local_llm_model' | 'ollama_model' | 'lm_studio_model' | 'research_provider';
export type CredentialStatus = Record<CredentialName, boolean> & { market_data_archive_available: boolean; local_llm_host_value: string | null; local_llm_model_value: string | null; ollama_model_value: string | null; lm_studio_model_value: string | null; research_provider_value: ResearchProvider | null };
export type TradingEnvironment = 'SIMULATION' | 'PAPER' | 'LIVE';
export type TradingEnvironmentStatus = { selected: TradingEnvironment; active: boolean; paper_configured: boolean; live_configured: boolean; live_enabled: boolean; live_orders_enabled: boolean; paper_available: boolean; paper_reason?: string | null; live_available: boolean; reason?: string | null };
export type ScreenerRow = { symbol: string; last: string; change_percent: string; short_average: string; long_average: string; trend: string; volume: number };
export type DiscoverPriceRow = { symbol: string; price: number; change_percent: number; volume: number | null; reason: string; as_of: string };
export type DiscoverNewsRow = { symbol: string; article_count: number; reason: string; as_of: string; articles: Array<{ headline: string; url: string; source: string; published_at: string }> };
export type DiscoverResults = { source: 'ALPACA'; as_of: string; rising_today: DiscoverPriceRow[]; upward_trend: DiscoverPriceRow[]; in_news: DiscoverNewsRow[]; errors: { rising_today?: string; upward_trend?: string; in_news?: string } };
export type BotStrategyId = 'ema-trend' | 'sma-crossover' | 'fear-rebound' | 'long-dip-buy' | 'scheduled-investing';
export type Bot = { id: string; name: string; strategy_id: string; bot_type: 'DAY_TRADING' | 'LONG_TERM'; symbol: string; parameters: { fast_period: number; slow_period: number; quantity: string; drop_percent?: string; investment_amount?: string; frequency_count?: number; frequency_unit?: 'hours' | 'days' | 'weeks' | 'months' }; environment: string; status: string; last_state: string | null; last_error: string | null; last_heartbeat_at: string | null; created_at: string; updated_at: string };
export type BotActivity = { id: string; event_type: string; detail: string | null; created_at: string };
export type SimulationStatus = 'QUEUED' | 'RUNNING' | 'SUCCEEDED' | 'FAILED';
export type SimulationProgress = { percent: number; stage?: string | null; message?: string | null };
export type SimulationSummary = { id: string; name: string; strategy_id: string; created_at: string; started_at?: string | null; finished_at?: string | null; dataset_path: string; configuration_count: number; start_date?: string | null; end_date?: string | null; status?: SimulationStatus; progress?: SimulationProgress | null; error?: string | null; job_id?: string | null };
export type SimulationParameters = Record<string, unknown>;
export type SimulationValidation = {
  method: 'holdout' | 'walk_forward';
  test_fraction: number;
  train_fraction?: number;
  test_window?: number;
  step_size?: number;
};
export type SimulationCosts = { commission: string; slippage_bps: string; assumptions?: string | null };
export type SimulationRequest = {
  strategy_id: string;
  data_source?: 'parquet' | 'alpaca';
  timeframe: 'intraday' | 'daily';
  name?: string;
  symbols: string[];
  parameters: SimulationParameters;
  quantity?: string;
  initial_cash?: string;
  slippage_bps?: string;
  commission?: string;
  liquidate_at_end?: boolean;
  validation_mode?: 'holdout' | 'walk_forward';
  benchmark_symbol?: string | null;
  costs?: SimulationCosts;
  validation?: SimulationValidation;
  start_date?: string;
  end_date?: string;
  optimize?: boolean;
  optimization_objective?: 'sharpe_ratio' | 'total_return' | 'profit_factor';
  optimization_min_trades?: number;
  optimization_max_drawdown?: string | null;
  [key: string]: unknown;
};
export type SimulationJob = {
  job_id: string;
  simulation_id?: string | null;
  name?: string | null;
  strategy_id: string;
  started_at?: string | null;
  finished_at?: string | null;
  status: SimulationStatus;
  progress?: SimulationProgress | null;
  error?: string | null;
  result?: SimulationRun | null;
};
export type SimulationResult = {
  fast_period?: number;
  slow_period?: number;
  parameters?: Record<string, unknown>;
  metrics: Record<string, string>;
  training_metrics?: Record<string, string>;
  benchmark_metrics?: Record<string, string>;
  risk_metrics?: Record<string, string>;
  comparison?: Record<string, string>;
  trades: Array<{ side: string; quantity: string; price: string; timestamp: string; reason: string }>;
};
export type SimulationExplanation = { explanation: string; provider: ResearchProvider; model: string };
export type SimulationRun = { id: string; name: string; strategy_id: string; started_at?: string | null; finished_at?: string | null; results: SimulationResult[]; configuration?: Record<string, unknown>; costs?: SimulationCosts; validation?: SimulationValidation };
export type ResearchProvider = 'openai' | 'ollama' | 'lm_studio';
export type ResearchReport = { symbol: string; analysis_date: string; generated_at: string; rating: string; verdict: 'Buy' | 'Hold' | 'Sell' | "Don't Buy" | null; provider: ResearchProvider; data_source: string; model: string; sections: Record<string, string>; position_context?: { positions: Array<{ ticker: string; quantity: string; average_price: string }>; unrealized_pl: string; quote_source: string; captured_at: string } | null; disclaimer: string };
export type ResearchJob = { id: string; symbol: string; analysis_date: string; provider: ResearchProvider; scope: 'markets' | 'portfolio'; status: 'QUEUED' | 'RUNNING' | 'SUCCEEDED' | 'FAILED'; error: string | null; created_at: string; updated_at: string; report?: ResearchReport };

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
  /** Return configured flags for the signed-in user's integrations.
   *
   * Returns:
   *   Secret names mapped to configured flags.
   */
  credentials: () => request<CredentialStatus>("/credentials"),
  downloadMarketDataArchive: () => request<{ downloaded: boolean }>("/credentials/market-data/download", { method: "POST" }),
  /** Save one user-owned secret without reading it back.
   *
   * Args:
   *   name: Integration credential identifier.
   *   value: New secret value.
   *
   * Returns:
   *   Configured status without the saved value.
   */
  saveCredential: (name: CredentialName, value: string) => request<{ configured: boolean }>(`/credentials/${name}`, { method: "PUT", body: JSON.stringify({ value }) }),
  /** Remove one user-owned secret.
   *
   * Args:
   *   name: Integration credential identifier.
   *
   * Returns:
   *   A promise resolved after removal.
   */
  removeCredential: (name: CredentialName) => request<void>(`/credentials/${name}`, { method: "DELETE" }),
  /** Read the server-confirmed trading environment and availability.
   *
   * Returns:
   *   Current selection and server-side eligibility flags.
   */
  tradingEnvironment: () => request<TradingEnvironmentStatus>("/trading/environment"),
  /** Request a user-owned trading environment change from the backend.
   *
   * Args:
   *   environment: Requested trading environment.
   *
   * Returns:
   *   Server-confirmed selection and availability.
   */
  selectTradingEnvironment: (environment: TradingEnvironment) => request<TradingEnvironmentStatus>("/trading/environment", { method: "PUT", body: JSON.stringify({ environment }) }),
  setLiveTrading: (enabled: boolean) => request<TradingEnvironmentStatus>("/trading/environment/live-trading", { method: "PUT", body: JSON.stringify({ enabled }) }),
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
  searchAssets: (query: string) => request<AssetSearch>(`/assets/search?q=${encodeURIComponent(query)}`),
  assetMarket: (symbol: string) => request<AssetMarket>(`/assets/${encodeURIComponent(symbol)}/market`),
  assetIntraday: (symbol: string, period: 'today' | '7d') => request<AssetIntraday>(`/assets/${encodeURIComponent(symbol)}/market/intraday?period=${period}`),
  assetForecast: (symbol: string, steps = 5, interval: '1d' | '1h' = '1d') => request<AssetForecast>(`/assets/${encodeURIComponent(symbol)}/market/forecast?steps=${steps}&interval=${interval}`),
  quote: (symbol: string) => request<Quote>(`/quotes/${symbol}`),
  bars: (symbol: string, limit = 30) => request<Bar[]>(`/bars/${symbol}?limit=${limit}`),
  watchlist: () => request<WatchlistItem[]>("/watchlist"),
  addWatchlist: (symbol: string) => request<WatchlistItem>("/watchlist", { method: "POST", body: JSON.stringify({ symbol }) }),
  removeWatchlist: (symbol: string) => request<void>(`/watchlist/${symbol}`, { method: "DELETE" }),
  orders: () => request<Order[]>("/orders"),
  /** Read broker history for the signed-in user's active Paper or Live account.
   *
   * Returns:
   *   Orders reported by the active connected broker account.
   */
  connectedOrderHistory: () => request<ConnectedOrder[]>("/orders/connected-history"),
  submitOrder: (payload: object, idempotencyKey: string) => request<{ order: Order; risk_approved: boolean; risk_reasons: string[] }>(
    "/orders",
    { method: "POST", headers: { "Idempotency-Key": idempotencyKey }, body: JSON.stringify(payload) },
  ),
  setKillSwitch: (active: boolean) => request<{ active: boolean }>("/risk/kill-switch", {
    method: "PUT", body: JSON.stringify({ active, acknowledgment: "Confirmed in simulation workspace" }),
  }),
  screener: () => request<ScreenerRow[]>("/screener"),
  discover: () => request<DiscoverResults>("/discover"),
  advisory: (symbol: string) => request<{ analysis: { action: string; reason: string; disclaimer: string } }>(`/advisory/${symbol}`),
  startTradingAgentsResearch: (symbol: string, includePosition = false, quick = false) => request<ResearchJob>("/research/tradingagents", { method: "POST", body: JSON.stringify({ symbol, include_position: includePosition, quick }) }),
  tradingAgentsJobs: (symbol: string, includePosition = false) => request<ResearchJob[]>(`/research/tradingagents?symbol=${encodeURIComponent(symbol)}&include_position=${includePosition}`),
  tradingAgentsJob: (id: string, includePosition = false) => request<ResearchJob>(`/research/tradingagents/${encodeURIComponent(id)}?include_position=${includePosition}`),
  notifications: () => request<Array<{ id: string; type: string; message: string; created_at: string; read: boolean }>>("/notifications"),
  markNotificationRead: (id: string) => request<void>(`/notifications/${encodeURIComponent(id)}/read`, { method: "POST" }),
  markAllNotificationsRead: () => request<{ updated: number }>("/notifications/read-all", { method: "POST" }),
  audit: (limit = 100) => request<Array<{ id: string; event_type: string; resource_id: string | null; detail: string | null; created_at: string }>>(`/audit?limit=${limit}`),
  performance: () => request<{ starting_equity: string; current_equity: string; return_percent: string }>("/performance"),
  bots: () => request<Bot[]>("/bots"),
  botActivity: (id: string) => request<BotActivity[]>(`/bots/${encodeURIComponent(id)}/activity`),
  createBot: (payload: object) => request<Bot>("/bots", { method: "POST", body: JSON.stringify(payload) }),
  editBot: (id: string, payload: object) => request<Bot>(`/bots/${encodeURIComponent(id)}`, { method: "PUT", body: JSON.stringify(payload) }),
  changeBot: (id: string, action: "start" | "stop") => request<Bot>(`/bots/${id}/${action}`, { method: "POST" }),
  deleteBot: (id: string) => request<void>(`/bots/${id}`, { method: "DELETE" }),
  simulations: (offset = 0, limit = 50) => request<SimulationSummary[]>(`/simulations?offset=${offset}&limit=${limit}`),
  runSimulation: (payload: SimulationRequest) => request<SimulationJob | SimulationRun>("/simulations/ema", {
    method: "POST", body: JSON.stringify(payload),
  }),
  explainSimulation: (payload: { strategy_id: string; parameters: Record<string, unknown>; metrics: Record<string, string>; training_metrics?: Record<string, string> }) => request<SimulationExplanation>("/simulations/explain", {
    method: "POST", body: JSON.stringify(payload),
  }),
  simulationReviews: (id: string) => request<Array<{ variation_key: string; review_markdown: string; provider: ResearchProvider; model: string; updated_at: string }>>(`/simulations/${encodeURIComponent(id)}/reviews`),
  saveSimulationReview: (id: string, payload: { variation_key: string; review_markdown: string; provider: string; model: string }) => request<{ variation_key: string; review_markdown: string; provider: string; model: string; updated_at: string }>(`/simulations/${encodeURIComponent(id)}/reviews`, {
    method: "PUT", body: JSON.stringify(payload),
  }),
  simulationJob: (jobId: string) => request<SimulationJob>(`/simulations/jobs/${encodeURIComponent(jobId)}`),
  simulation: (id: string) => request<object>(`/simulations/${id}`),
  deleteSimulation: (id: string) => request<void>(`/simulations/${id}`, { method: "DELETE" }),
};

