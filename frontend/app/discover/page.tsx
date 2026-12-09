'use client'

import Link from 'next/link'
import { useQuery } from '@tanstack/react-query'
import { ArrowUpRight, Newspaper, TrendingUp } from 'lucide-react'
import { AppShell } from '@/components/app-shell'
import { PageSkeleton } from '@/components/page-skeleton'
import { PageHeader, PageLayout } from '@/components/page-layout'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { api, type DiscoverNewsRow, type DiscoverPriceRow } from '@/lib/api'

/** Format a provider timestamp in the viewer's local time zone.
 *
 * Args:
 *   value: ISO timestamp returned by Alpaca through the API.
 *
 * Returns:
 *   A readable timestamp or an unavailable label.
 */
function timestamp(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? 'Time unavailable' : date.toLocaleString()
}

/** Validate an external article URL before rendering it as a link.
 *
 * Args:
 *   value: Article URL supplied by the news provider.
 *
 * Returns:
 *   An HTTP or HTTPS URL, or null for other schemes and malformed values.
 */
function articleUrl(value: string): string | null {
  try {
    const url = new URL(value)
    return url.protocol === 'https:' || url.protocol === 'http:' ? url.href : null
  } catch {
    return null
  }
}

/** Show price candidates with the measurements that explain their ranking.
 *
 * Args:
 *   rows: Alpaca price candidates for one discovery view.
 *   empty: Message shown when no symbols qualify.
 *
 * Returns:
 *   A list of price candidate cards or an empty state.
 */
function PriceRows({ rows, empty }: { rows: DiscoverPriceRow[]; empty: string }) {
  if (!rows.length) return <p className='py-8 text-center text-sm text-[#7f91a5]'>{empty}</p>
  return <div className='divide-y divide-[#1d2a38]'>
    {rows.map((row) => <div key={row.symbol} className='flex flex-wrap items-center justify-between gap-3 py-4 first:pt-0 last:pb-0'>
      <div className='min-w-0'>
        <Link className='inline-flex items-center gap-1 font-semibold text-[#dffffc] hover:text-[#38d6c7] hover:underline' href={`/markets?symbol=${encodeURIComponent(row.symbol)}`}>
          {row.symbol}<ArrowUpRight className='size-4' />
        </Link>
        <p className='mt-1 text-sm text-[#aebbc8]'>{row.reason}</p>
        <p className='mt-1 text-xs text-[#7f91a5]'>Alpaca · {timestamp(row.as_of)}</p>
      </div>
      <div className='text-right tabular-nums'>
        <p className='font-semibold text-[#4ade80]'>+{row.change_percent.toFixed(2)}%</p>
        <p className='text-sm text-[#c7d3de]'>${row.price.toFixed(2)}</p>
        <p className='text-xs text-[#7f91a5]'>Vol {row.volume === null ? 'unavailable' : row.volume.toLocaleString()}</p>
      </div>
    </div>)}
  </div>
}

/** Show stocks receiving recent provider news coverage.
 *
 * Args:
 *   rows: News candidates with attributed article links.
 *
 * Returns:
 *   A news candidate list or an empty state.
 */
function NewsRows({ rows }: { rows: DiscoverNewsRow[] }) {
  if (!rows.length) return <p className='py-8 text-center text-sm text-[#7f91a5]'>No stocks with recent news coverage met the current criteria.</p>
  return <div className='divide-y divide-[#1d2a38]'>
    {rows.map((row) => <div key={row.symbol} className='py-4 first:pt-0 last:pb-0'>
      <div className='flex flex-wrap items-start justify-between gap-2'>
        <div>
          <Link className='inline-flex items-center gap-1 font-semibold text-[#dffffc] hover:text-[#38d6c7] hover:underline' href={`/markets?symbol=${encodeURIComponent(row.symbol)}`}>
            {row.symbol}<ArrowUpRight className='size-4' />
          </Link>
          <p className='mt-1 text-sm text-[#aebbc8]'>{row.reason}</p>
        </div>
        <span className='text-xs text-[#7f91a5]'>{row.article_count} {row.article_count === 1 ? 'article' : 'articles'} · {timestamp(row.as_of)}</span>
      </div>
      <ul className='mt-3 space-y-2'>
        {row.articles.map((article, index) => {
          const url = articleUrl(article.url)
          return <li key={`${article.url}-${index}`} className='text-sm'>
            {url ? <a className='text-[#c9f5ee] hover:underline' href={url} target='_blank' rel='noopener noreferrer'>{article.headline}</a> : <span className='text-[#c7d3de]'>{article.headline}</span>}
            <span className='ml-2 text-xs text-[#7f91a5]'>{article.source} · {timestamp(article.published_at)}</span>
          </li>
        })}
      </ul>
    </div>)}
  </div>
}

/** Render Alpaca sourced stock discovery without placing credentials in the browser.
 *
 * Returns:
 *   The Discover workspace with price and news views.
 */
export default function DiscoverPage() {
  const discover = useQuery({ queryKey: ['discover'], queryFn: api.discover, staleTime: 60_000, refetchInterval: 300_000 })
  const data = discover.data
  return <AppShell>
    <PageLayout>
      <PageHeader eyebrow='MARKET INTELLIGENCE' title='Discover' description='Find stocks rising in price or receiving fresh news coverage.' actions={<Button variant='outline' size='sm' onClick={() => void discover.refetch()} disabled={discover.isFetching}>{discover.isFetching ? 'Refreshing…' : 'Refresh'}</Button>} />
      <div className='mb-5 text-xs text-[#7f91a5]'>Source: Alpaca market data and news{data ? ` · Updated ${timestamp(data.as_of)}` : ''}. Discovery is informational and does not place orders.</div>
      {discover.isPending && <PageSkeleton variant='discover' />}
      {discover.isError && <Card><CardContent className='space-y-3'><p className='text-sm text-[#fecdd3]' role='alert'>{discover.error.message}</p><Button variant='outline' size='sm' onClick={() => void discover.refetch()}>Try again</Button></CardContent></Card>}
      {data && <div className='grid gap-5 xl:grid-cols-2'>
        <Card>
          <CardHeader><div><CardTitle className='flex items-center gap-2'><TrendingUp className='size-4 text-[#38d6c7]' /> Rising today</CardTitle><CardDescription className='mt-1'>Price gain from the previous close. Volume helps put the move in context.</CardDescription></div></CardHeader>
          <CardContent>{data.errors.rising_today ? <p className='text-sm text-[#fecdd3]' role='alert'>{data.errors.rising_today}</p> : <PriceRows rows={data.rising_today} empty='No rising stocks met the current criteria.' />}</CardContent>
        </Card>
        <Card>
          <CardHeader><div><CardTitle className='flex items-center gap-2'><TrendingUp className='size-4 text-[#38d6c7]' /> Upward trend</CardTitle><CardDescription className='mt-1'>A sustained price rise across recent trading sessions.</CardDescription></div></CardHeader>
          <CardContent>{data.errors.upward_trend ? <p className='text-sm text-[#fecdd3]' role='alert'>{data.errors.upward_trend}</p> : <PriceRows rows={data.upward_trend} empty='No stocks met the upward trend criteria.' />}</CardContent>
        </Card>
        <Card className='xl:col-span-2'>
          <CardHeader><div><CardTitle className='flex items-center gap-2'><Newspaper className='size-4 text-[#38d6c7]' /> In the news</CardTitle><CardDescription className='mt-1'>Recent article frequency measures attention, not positive sentiment.</CardDescription></div></CardHeader>
          <CardContent>{data.errors.in_news ? <p className='text-sm text-[#fecdd3]' role='alert'>{data.errors.in_news}</p> : <NewsRows rows={data.in_news} />}</CardContent>
        </Card>
      </div>}
    </PageLayout>
  </AppShell>
}
