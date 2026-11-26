"use client";

import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, RefreshCw, Search, Star, TrendingUp } from "lucide-react";
import { api } from "@/lib/api";

type MarketBrowserProps = {
  query: string;
  onQueryChange: (query: string) => void;
  onSelectSymbol: (symbol: string) => void;
};

const price = (value?: string) => value
  ? Number(value).toLocaleString("en-US", { style: "currency", currency: "USD" })
  : "—";

export function MarketBrowser({ query, onQueryChange, onSelectSymbol }: MarketBrowserProps) {
  const client = useQueryClient();
  const watchlist = useQuery({ queryKey: ["watchlist"], queryFn: api.watchlist });
  const add = useMutation({ mutationFn: api.addWatchlist, onSuccess: () => void client.invalidateQueries({ queryKey: ["watchlist"] }) });
  const remove = useMutation({ mutationFn: api.removeWatchlist, onSuccess: () => void client.invalidateQueries({ queryKey: ["watchlist"] }) });
  const assets = useQuery({ queryKey: ["assets"], queryFn: api.assets, staleTime: 60_000 });
  const normalizedQuery = query.trim().toUpperCase();
  const symbols = (assets.data?.symbols ?? []).filter((symbol) => symbol.includes(normalizedQuery));
  const quotes = useQueries({
    queries: symbols.map((symbol) => ({
      queryKey: ["quote", symbol],
      queryFn: () => api.quote(symbol),
      staleTime: 5_000,
      refetchInterval: 15_000,
    })),
  });
  const histories = useQueries({
    queries: symbols.map((symbol) => ({
      queryKey: ["bars", symbol, 30],
      queryFn: () => api.bars(symbol, 30),
      staleTime: 60_000,
    })),
  });
  const isRefreshing = quotes.some((quote) => quote.isFetching);

  const refresh = () => {
    for (const quote of quotes) void quote.refetch();
  };

  return (
    <section className="panel market-browser" id="markets" aria-labelledby="markets-title">
      <div className="panel-heading market-heading">
        <div><span className="eyebrow">MARKET DATA</span><h2 id="markets-title">Markets</h2></div>
        <button className="secondary refresh-quotes" onClick={refresh} disabled={!quotes.length || isRefreshing}>
          <RefreshCw className={isRefreshing ? "spinning" : ""} /> Refresh quotes
        </button>
      </div>
      <div className="market-search">
        <Search />
        <input
          aria-label="Filter market symbols"
          placeholder="Filter ticker symbols"
          value={query}
          onChange={(event) => onQueryChange(event.target.value.toUpperCase())}
        />
        <span>{symbols.length} {symbols.length === 1 ? "symbol" : "symbols"}</span>
      </div>
      {assets.isError && <div className="error">Unable to load the symbol catalog.</div>}
      {assets.isLoading && <div className="market-loading">Loading available markets…</div>}
      {!assets.isLoading && !symbols.length && (
        <div className="empty compact"><Search /><strong>No matching symbols</strong><span>Try a ticker such as AAPL or SPY.</span></div>
      )}
      <div className="market-grid">
        {symbols.map((symbol, index) => {
          const quote = quotes[index];
          const history = histories[index].data ?? [];
          const closes = history.map((bar) => Number(bar.close));
          const minimum = Math.min(...closes);
          const maximum = Math.max(...closes);
          const range = maximum - minimum || 1;
          const points = closes.map((close, pointIndex) => `${(pointIndex / Math.max(closes.length - 1, 1)) * 100},${38 - ((close - minimum) / range) * 34}`).join(" ");
          return (
            <article className="market-card" key={symbol}>
              <div className="market-symbol"><span><TrendingUp /></span><div><strong>{symbol}</strong><small>{quote.data?.source ?? "SIMULATED"}</small></div><button className="watch-button" aria-label={`${watchlist.data?.some((item) => item.symbol === symbol) ? "Remove" : "Add"} ${symbol} watchlist`} onClick={() => watchlist.data?.some((item) => item.symbol === symbol) ? remove.mutate(symbol) : add.mutate(symbol)}><Star fill={watchlist.data?.some((item) => item.symbol === symbol) ? "currentColor" : "none"} /></button></div>
              {quote.isError ? <span className="quote-error">Quote unavailable</span> : <strong className="market-price">{price(quote.data?.last)}</strong>}
              <div className="market-sparkline" aria-label={`${symbol} 30-day price history`}>
                {points && <svg viewBox="0 0 100 42" preserveAspectRatio="none" role="img"><polyline points={points} /></svg>}
                {!points && <span>Loading history…</span>}
              </div>
              <div className="market-spread"><span>Bid <b>{price(quote.data?.bid)}</b></span><span>Ask <b>{price(quote.data?.ask)}</b></span></div>
              <button onClick={() => onSelectSymbol(symbol)}>Trade {symbol}<ArrowRight /></button>
            </article>
          );
        })}
      </div>
      <p className="market-disclaimer">Quotes and 30-day OHLCV histories are deterministic simulation data. Quotes refresh every 15 seconds.</p>
    </section>
  );
}
