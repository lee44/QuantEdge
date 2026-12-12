'use client'

import Link from 'next/link'
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ExternalLink, LoaderCircle, RefreshCw, Star, Trash2 } from 'lucide-react'
import { AppShell } from '@/components/app-shell'
import { Button } from '@/components/ui/button'
import { ClickTooltip } from '@/components/ui/click-tooltip'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { PageHeader, PageLayout } from '@/components/page-layout'
import { PageSkeleton } from '@/components/page-skeleton'
import { api, type AlpacaFields } from '@/lib/api'

/** Show the small live quote summary used by one watchlist row.
 *
 * Args:
 *   symbol: Ticker to quote.
 *
 * Returns:
 *   Current price and provider label, or a loading/unavailable state.
 */
function WatchlistQuote({ symbol }: { symbol: string }) {
  const market = useQuery({ queryKey: ['alpaca-market', symbol], queryFn: () => api.assetMarket(symbol), staleTime: Infinity, retry: false })
  const trade = market.data?.snapshot?.latestTrade as AlpacaFields | undefined
  const daily = market.data?.snapshot?.dailyBar as AlpacaFields | undefined
  const last = typeof trade?.p === 'number' ? trade.p : undefined
  const previousClose = typeof (market.data?.snapshot?.prevDailyBar as AlpacaFields | undefined)?.c === 'number' ? (market.data?.snapshot?.prevDailyBar as AlpacaFields).c as number : undefined
  const change = last !== undefined && previousClose !== undefined ? last - previousClose : undefined
  const changePercent = change !== undefined && previousClose ? (change / previousClose) * 100 : undefined
  const open = typeof daily?.o === 'number' ? daily.o : undefined
  const high = typeof daily?.h === 'number' ? daily.h : undefined
  const low = typeof daily?.l === 'number' ? daily.l : undefined
  const volume = typeof daily?.v === 'number' ? daily.v : undefined
  const yearHigh = market.data?.bars.reduce<number | undefined>((highest, bar) => {
    const value = typeof bar.h === 'number' ? bar.h : undefined
    return value === undefined ? highest : highest === undefined ? value : Math.max(highest, value)
  }, undefined)
  const yearLow = market.data?.bars.reduce<number | undefined>((lowest, bar) => {
    const value = typeof bar.l === 'number' ? bar.l : undefined
    return value === undefined ? lowest : lowest === undefined ? value : Math.min(lowest, value)
  }, undefined)
  const price = last === undefined ? null : last.toLocaleString('en-US', { style: 'currency', currency: 'USD' })
  const range = yearHigh !== undefined && yearLow !== undefined && yearHigh > yearLow && last !== undefined
    ? Math.max(0, Math.min(100, ((last - yearLow) / (yearHigh - yearLow)) * 100))
    : undefined
  const dayRange = high !== undefined && low !== undefined && high > low && last !== undefined
    ? Math.max(0, Math.min(100, ((last - low) / (high - low)) * 100))
    : undefined
  return <div className='flex min-w-0 items-center justify-end gap-4 border-l border-[#1d2a38] pl-4 text-right'>
    <div className='flex items-center justify-end gap-4'>
      <span className='flex flex-col'><span className='text-[10px] uppercase text-[#7f91a5]'>Price</span><span className='text-sm font-semibold text-[#e9f0f7]'>{market.isPending ? 'Loading…' : price ?? 'Unavailable'}</span></span>
      {change !== undefined && <span className='flex flex-col'><span className='text-[10px] uppercase text-[#7f91a5]'>Change</span><span className={change >= 0 ? 'text-xs text-[#4ade80]' : 'text-xs text-[#fb7185]'}>{change >= 0 ? '+' : ''}{change.toFixed(2)} ({changePercent?.toFixed(2)}%)</span></span>}
      {open !== undefined && <span className='flex flex-col'><span className='text-[10px] uppercase text-[#7f91a5]'>Open</span><span className='text-xs text-[#a8b7c5]'>{open.toFixed(2)}</span></span>}
      {high !== undefined && <span className='flex flex-col'><span className='text-[10px] uppercase text-[#7f91a5]'>High</span><span className='text-xs text-[#a8b7c5]'>{high.toFixed(2)}</span></span>}
      {low !== undefined && <span className='flex flex-col'><span className='text-[10px] uppercase text-[#7f91a5]'>Low</span><span className='text-xs text-[#a8b7c5]'>{low.toFixed(2)}</span></span>}
      {volume !== undefined && <span className='flex flex-col'><span className='text-[10px] uppercase text-[#7f91a5]'>Volume</span><span className='text-xs text-[#a8b7c5]'>{volume.toLocaleString('en-US')}</span></span>}
    </div>
    <div className='flex shrink-0 items-center gap-3'>
      {dayRange !== undefined && <ClickTooltip asChild aria-label='Today high-low range' content='Today high-low range'><div className='flex flex-col items-center gap-0.5 text-[11px] text-[#7f91a5]'><span>Daily</span><div className='flex items-center gap-2'><span>{low!.toFixed(2)}</span><div className='relative h-1.5 w-16 rounded-full bg-[#263747]'><span className='absolute inset-0 rounded-full bg-gradient-to-r from-[#fb7185] to-[#4ade80]' /><span className='absolute top-1/2 size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border border-white bg-[#080d14]' style={{ left: `${dayRange}%` }} /></div><span>{high!.toFixed(2)}</span></div></div></ClickTooltip>}
      {range !== undefined && <ClickTooltip asChild aria-label='52-week high-low range' content='52-week high-low range'><div className='flex flex-col items-center gap-0.5 text-[11px] text-[#7f91a5]'><span>52 week</span><div className='flex items-center gap-2'><span>{yearLow!.toFixed(2)}</span><div className='relative h-1.5 w-20 rounded-full bg-[#263747]'><span className='absolute inset-0 rounded-full bg-gradient-to-r from-[#fb7185] via-[#fbbf24] to-[#4ade80]' /><span className='absolute top-1/2 size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border border-white bg-[#080d14]' style={{ left: `${range}%` }} /></div><span>{yearHigh!.toFixed(2)}</span></div></div></ClickTooltip>}
    </div>
  </div>
}

/** Render the user's persisted market watchlist.
 *
 * Returns:
 *   The watchlist page with add, remove, and Markets navigation actions.
 */
export default function WatchlistPage() {
  const queryClient = useQueryClient()
  const [symbol, setSymbol] = useState('')
  const watchlist = useQuery({ queryKey: ['watchlist'], queryFn: api.watchlist })
  const suggestions = useQuery({
    queryKey: ['watchlist-assets', symbol.trim()],
    queryFn: () => api.searchAssets(symbol.trim()),
    enabled: symbol.trim().length > 0,
    staleTime: 60_000,
  })
  const add = useMutation({
    mutationFn: (value: string) => api.addWatchlist(value),
    onSuccess: () => {
      setSymbol('')
      void queryClient.invalidateQueries({ queryKey: ['watchlist'] })
    },
  })
  const remove = useMutation({
    mutationFn: (value: string) => api.removeWatchlist(value),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['watchlist'] }),
  })

  /** Add a normalized ticker after validating the compact ticker format.
   *
   * Returns:
   *   Nothing; submits the ticker mutation when valid.
   */
  const submit = () => {
    const normalized = symbol.trim().toUpperCase()
    if (/^[A-Z0-9][A-Z0-9.\-]{0,19}$/.test(normalized)) add.mutate(normalized)
  }

  return <AppShell>
    {watchlist.isPending ? <PageSkeleton variant='table' /> : <PageLayout>
      <PageHeader eyebrow='MARKET MONITORING' title='Watchlist' description='Keep the symbols you are tracking close at hand.' actions={<div className='relative w-full max-w-sm'>
        <form className='flex gap-2' onSubmit={(event) => { event.preventDefault(); submit() }}>
          <ClickTooltip asChild aria-label='Refresh watchlist prices' content='Refresh prices'><Button type='button' size='icon' variant='outline' className='h-10 w-10 shrink-0' aria-label='Refresh watchlist prices' onClick={() => void queryClient.invalidateQueries({ queryKey: ['alpaca-market'] })}><RefreshCw className='size-4' /></Button></ClickTooltip>
          <div className='relative min-w-0 flex-1'>
            <Input aria-label='Ticker symbol' placeholder='Add a ticker, e.g. AAPL' value={symbol} onChange={(event) => setSymbol(event.target.value.toUpperCase())} maxLength={20} />
            {symbol.trim() && suggestions.data?.assets.length ? <div className='absolute left-0 top-11 z-20 w-full overflow-hidden rounded-md border border-[#1d2a38] bg-[#0a1119] p-1 shadow-xl'>
              {suggestions.data.assets.slice(0, 6).map((asset) => <button key={asset.symbol} type='button' className='flex w-full gap-3 rounded px-3 py-2 text-left text-sm hover:bg-[#15302c]' onClick={() => add.mutate(asset.symbol)}>
                <strong className='min-w-16 text-[#38d6c7]'>{asset.symbol}</strong><span className='truncate text-[#a8b7c5]'>{asset.name}</span>
              </button>)}
            </div> : null}
          </div>
          <Button type='submit' disabled={add.isPending || !symbol.trim()}>{add.isPending ? <LoaderCircle className='size-4 animate-spin' /> : <Star className='size-4' />}Add</Button>
        </form>
      </div>} />
      <Card>
        <CardContent className='space-y-5'>
          {add.isError && <p className='text-sm text-[#fecdd3]' role='alert'>{add.error.message}</p>}
          {watchlist.isError && <p className='text-sm text-[#fecdd3]' role='alert'>{watchlist.error.message}</p>}
          {watchlist.data?.length ? <div className='grid gap-2'>
            {watchlist.data.map((item) => <div key={item.symbol} className='group flex items-center justify-between gap-3 rounded-lg border border-[#1d2a38] bg-[#0a1119] p-3'>
              <div className='flex min-w-0 items-center gap-3'><Star className='size-4 shrink-0 fill-[#38d6c7] text-[#38d6c7]' /><strong className='text-lg'>{item.symbol}</strong><WatchlistQuote symbol={item.symbol} /></div>
              <div className='flex shrink-0 gap-2'>
                <Link className='inline-flex h-9 items-center justify-center gap-2 rounded-md bg-[#16302d] px-3 text-sm font-medium text-[#dffffc] transition-colors hover:bg-[#1d403a]' href={`/markets?symbol=${encodeURIComponent(item.symbol)}`}>View Markets <ExternalLink className='size-3.5' /></Link>
                <Button size='icon' variant='ghost' className='opacity-0 transition-opacity group-hover:opacity-100 group-focus-within:opacity-100' aria-label={`Remove ${item.symbol} from watchlist`} onClick={() => remove.mutate(item.symbol)} disabled={remove.isPending}><Trash2 className='size-4 text-[#fb7185]' /></Button>
              </div>
            </div>)}
          </div> : <div className='flex min-h-[180px] flex-col items-center justify-center gap-2 text-center text-[#7f91a5]'><Star className='size-8' /><strong className='text-[#a8b7c5]'>Your watchlist is empty</strong><span className='text-sm'>Add a ticker above to start tracking it.</span></div>}
        </CardContent>
      </Card>
    </PageLayout>}
  </AppShell>
}
