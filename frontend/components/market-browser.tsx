'use client'

import { useMutation, useQueries, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, RefreshCw, Search, Star, TrendingUp } from 'lucide-react'
import { api } from '@/lib/api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Card, CardContent, CardHeader } from '@/components/ui/card'
import { SectionHeading, emptyStateClass } from '@/components/page-layout'

type MarketBrowserProps = {
  query: string
  onQueryChange: (query: string) => void
  onSelectSymbol: (symbol: string) => void
}

const price = (value?: string) => (value ? Number(value).toLocaleString('en-US', { style: 'currency', currency: 'USD' }) : '—')

export function MarketBrowser({ query, onQueryChange, onSelectSymbol }: MarketBrowserProps) {
  const client = useQueryClient()
  const watchlist = useQuery({ queryKey: ['watchlist'], queryFn: api.watchlist })
  const add = useMutation({ mutationFn: api.addWatchlist, onSuccess: () => void client.invalidateQueries({ queryKey: ['watchlist'] }) })
  const remove = useMutation({ mutationFn: api.removeWatchlist, onSuccess: () => void client.invalidateQueries({ queryKey: ['watchlist'] }) })
  const assets = useQuery({ queryKey: ['assets'], queryFn: api.assets, staleTime: 60_000 })
  const normalizedQuery = query.trim().toUpperCase()
  const symbols = (assets.data?.symbols ?? []).filter((symbol) => symbol.includes(normalizedQuery))
  const quotes = useQueries({
    queries: symbols.map((symbol) => ({
      queryKey: ['quote', symbol],
      queryFn: () => api.quote(symbol),
      staleTime: 5_000,
      refetchInterval: 15_000,
    })),
  })
  const histories = useQueries({
    queries: symbols.map((symbol) => ({
      queryKey: ['bars', symbol, 30],
      queryFn: () => api.bars(symbol, 30),
      staleTime: 60_000,
    })),
  })
  const isRefreshing = quotes.some((quote) => quote.isFetching)

  const refresh = () => {
    for (const quote of quotes) void quote.refetch()
  }

  return (
    <Card className='scroll-mt-20' id='markets' aria-labelledby='markets-title'>
      <CardHeader>
        <SectionHeading
          eyebrow='MARKET DATA'
          title='Markets'
          titleId='markets-title'
          action={
            <Button variant='secondary' size='sm' onClick={refresh} disabled={!quotes.length || isRefreshing}>
              <RefreshCw className={isRefreshing ? 'animate-spin' : ''} /> Refresh quotes
            </Button>
          }
        />
      </CardHeader>
      <CardContent>
        <div className='mb-4 flex items-center gap-2.5 rounded-md border border-[#1d2a38] bg-[#080d14] px-3'>
          <Search className='size-4 text-[#7f91a5]' />
          <Input
            className='min-w-0 flex-1 border-0 bg-transparent px-0 focus-visible:ring-0'
            aria-label='Filter market symbols'
            placeholder='Filter ticker symbols'
            value={query}
            onChange={(event) => onQueryChange(event.target.value.toUpperCase())}
          />
          <span className='hidden text-xs text-[#7f91a5] sm:inline'>
            {symbols.length} {symbols.length === 1 ? 'symbol' : 'symbols'}
          </span>
        </div>
        {assets.isError && <div className='my-2 rounded-md border border-[#fb718566] bg-[#32151d] p-3 text-[#fecdd3]'>Unable to load the symbol catalog.</div>}
        {assets.isLoading && <div className='text-xs text-[#7f91a5]'>Loading available markets…</div>}
        {!assets.isLoading && !symbols.length && (
          <div className={emptyStateClass}>
            <Search />
            <strong className='text-[#a8b7c5]'>No matching symbols</strong>
            <span className='text-xs'>Try a ticker such as AAPL or SPY.</span>
          </div>
        )}
        <div className='grid grid-cols-2 gap-2.5 lg:grid-cols-3 2xl:grid-cols-5'>
          {symbols.map((symbol, index) => {
            const quote = quotes[index]
            const history = histories[index].data ?? []
            const closes = history.map((bar) => Number(bar.close))
            const minimum = Math.min(...closes)
            const maximum = Math.max(...closes)
            const range = maximum - minimum || 1
            const points = closes.map((close, pointIndex) => `${(pointIndex / Math.max(closes.length - 1, 1)) * 100},${38 - ((close - minimum) / range) * 34}`).join(' ')
            return (
              <article className='min-w-0 rounded-lg border border-[#1a2937] bg-[#0a1119] p-3 md:p-3.5' key={symbol}>
                <div className='flex items-center gap-2'>
                  <span className='grid size-[30px] shrink-0 place-items-center rounded-md bg-[#15302c] text-[#38d6c7]'>
                    <TrendingUp className='size-4' />
                  </span>
                  <div>
                    <strong className='block'>{symbol}</strong>
                    <small className='mt-0.5 block text-xs text-[#7f91a5]'>{quote.data?.source ?? 'SIMULATED'}</small>
                  </div>
                  <Button
                    variant='ghost'
                    size='icon'
                    className='ml-auto'
                    aria-label={`${watchlist.data?.some((item) => item.symbol === symbol) ? 'Remove' : 'Add'} ${symbol} watchlist`}
                    onClick={() => (watchlist.data?.some((item) => item.symbol === symbol) ? remove.mutate(symbol) : add.mutate(symbol))}
                  >
                    <Star fill={watchlist.data?.some((item) => item.symbol === symbol) ? 'currentColor' : 'none'} />
                  </Button>
                </div>
                {quote.isError ? (
                  <span className='my-5 block text-xs text-[#fb7185]'>Quote unavailable</span>
                ) : (
                  <strong className='my-4 block text-base md:text-[19px]'>{price(quote.data?.last)}</strong>
                )}
                <div className='my-2 grid h-[43px] place-items-center text-xs text-[#7f91a5]' aria-label={`${symbol} 30-day price history`}>
                  {points && (
                    <svg className='h-full w-full overflow-visible' viewBox='0 0 100 42' preserveAspectRatio='none' role='img'>
                      <polyline
                        className='fill-none stroke-[#38d6c7] [stroke-width:1.5] [vector-effect:non-scaling-stroke] [filter:drop-shadow(0_0_4px_#38d6c755)]'
                        points={points}
                      />
                    </svg>
                  )}
                  {!points && <span>Loading history…</span>}
                </div>
                <div className='grid gap-1.5 text-xs text-[#7f91a5] sm:flex sm:justify-between'>
                  <span>
                    Bid <b className='block text-[#b8c5d1]'>{price(quote.data?.bid)}</b>
                  </span>
                  <span>
                    Ask <b className='block text-[#b8c5d1]'>{price(quote.data?.ask)}</b>
                  </span>
                </div>
                <Button className='mt-3 w-full border-t border-[#1d2a38] pt-3 text-[#38d6c7]' variant='ghost' size='sm' onClick={() => onSelectSymbol(symbol)}>
                  Trade {symbol}
                  <ArrowRight />
                </Button>
              </article>
            )
          })}
        </div>
        <p className='mt-3 text-xs text-[#7f91a5]'>Quotes and 30-day OHLCV histories are deterministic simulation data. Quotes refresh every 15 seconds.</p>
      </CardContent>
    </Card>
  )
}
