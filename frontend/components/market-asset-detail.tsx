'use client'

import type { AssetMarket, AlpacaFields } from '@/lib/api'
import { Card, CardContent, CardHeader } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { MarketChart } from '@/components/market-chart'

type MarketAssetDetailProps = {
  symbol: string
  name: string
  data?: AssetMarket
  error?: string
  loading: boolean
}

const labels: Record<string, string> = {
  ap: 'Ask price',
  as: 'Ask size',
  ax: 'Ask exchange',
  bp: 'Bid price',
  bs: 'Bid size',
  bx: 'Bid exchange',
  c: 'Close / conditions',
  h: 'High',
  l: 'Low',
  n: 'Trade count',
  o: 'Open',
  p: 'Price',
  s: 'Size',
  t: 'Timestamp',
  v: 'Volume',
  vw: 'Volume weighted price',
  x: 'Exchange',
  z: 'Tape',
  i: 'Trade ID',
  class: 'Asset class',
  id: 'Alpaca asset ID',
}

/**
 * Convert an Alpaca field into readable text without dropping false or zero values.
 *
 * @param value Raw Alpaca field.
 * @returns Display text for the field.
 */
function displayValue(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—'
  if (typeof value === 'boolean') return value ? 'Yes' : 'No'
  if (Array.isArray(value)) return value.length ? value.map(displayValue).join(', ') : 'None'
  if (typeof value === 'number') return value.toLocaleString('en-US')
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

/** Format ISO timestamps as readable UTC date and time, to whole seconds.
 *
 * @param value Raw field value.
 * @returns Readable UTC timestamp, or the regular field display when invalid.
 */
function displayTimestamp(value: unknown): string {
  if (typeof value !== 'string') return displayValue(value)
  const date = new Date(value)
  if (!Number.isFinite(date.getTime())) return displayValue(value)
  return `${date.toLocaleString('en-US', {
    timeZone: 'UTC', year: 'numeric', month: 'short', day: 'numeric',
    hour: 'numeric', minute: '2-digit', second: '2-digit', hour12: true,
  })} UTC`
}

/** Identify Alpaca timestamp fields by key so timestamp aliases share one display.
 *
 * @param key Raw Alpaca field key.
 * @returns Whether the field contains a timestamp.
 */
function isTimestampField(key: string): boolean {
  return key.trim().toLowerCase() === 't' || key.trim().toLowerCase().includes('timestamp')
}

/** Read the timestamp value from an Alpaca response object.
 *
 * @param fields Alpaca response fields.
 * @returns Timestamp value when present.
 */
function timestampField(fields: AlpacaFields | undefined): unknown {
  if (!fields) return undefined
  const entry = Object.entries(fields).find(([key]) => isTimestampField(key))
  return entry?.[1]
}

/**
 * Read a numeric field from an Alpaca response.
 *
 * @param fields Alpaca response object, if present.
 * @param key Field name.
 * @returns Numeric value or undefined when unavailable.
 */
function numberField(fields: AlpacaFields | undefined, key: string): number | undefined {
  const value = fields?.[key]
  return typeof value === 'number' && Number.isFinite(value) ? value : undefined
}

/**
 * Format an Alpaca price in US dollars.
 *
 * @param value Price, if available.
 * @returns Currency text or an unavailable marker.
 */
function dollars(value: number | undefined): string {
  return value === undefined ? '—' : value.toLocaleString('en-US', { style: 'currency', currency: 'USD' })
}

/**
 * Show every key in one Alpaca response object.
 *
 * @param title Section heading.
 * @param fields Raw response fields.
 * @returns A labeled field grid.
 */
function FieldSection({ title, fields }: { title: string; fields?: AlpacaFields }) {
  return (
    <section className='rounded-lg border border-[#1a2937] bg-[#0a1119] p-4'>
      <h3 className='mb-3 text-sm font-semibold text-[#dce6ee]'>{title}</h3>
      {fields && Object.keys(fields).length ? (
        <dl className='grid gap-x-6 gap-y-3 sm:grid-cols-2 xl:grid-cols-3'>
          {Object.entries(fields).map(([key, value]) => (
            <div key={key} className='min-w-0 border-t border-[#17222e] pt-2'>
              <dt className='text-xs text-[#7f91a5]'>
                {labels[key] ?? key.replaceAll('_', ' ')} <span className='opacity-60'>({key})</span>
              </dt>
              <dd className='mt-1 break-words text-sm text-[#dce6ee]'>{isTimestampField(key) ? displayTimestamp(value) : displayValue(value)}</dd>
            </div>
          ))}
        </dl>
      ) : (
        <p className='text-sm text-[#7f91a5]'>Alpaca did not return fields for this section.</p>
      )}
    </section>
  )
}

/**
 * Render the selected Alpaca asset, snapshot, and recent bar history.
 *
 * @param props Selected ticker and its Alpaca response state.
 * @returns Detailed Markets view for one ticker.
 */
export function MarketAssetDetail({ symbol, name, data, error, loading }: MarketAssetDetailProps) {
  const snapshot = data?.snapshot
  const trade = snapshot?.latestTrade as AlpacaFields | undefined
  const quote = snapshot?.latestQuote as AlpacaFields | undefined
  const today = snapshot?.dailyBar as AlpacaFields | undefined
  const previous = snapshot?.prevDailyBar as AlpacaFields | undefined
  const minute = snapshot?.minuteBar as AlpacaFields | undefined
  const last = numberField(trade, 'p')
  const previousClose = numberField(previous, 'c')
  const change = last !== undefined && previousClose ? last - previousClose : undefined
  const changePercent = change !== undefined && previousClose ? (change / previousClose) * 100 : undefined
  const barKeys = Array.from(new Set((data?.bars ?? []).flatMap((bar) => Object.keys(bar))))

  return (
    <div className='space-y-4'>
      <Card className='border-[#1a2937] bg-[#0a1119]'>
        <CardHeader className='flex flex-row flex-wrap items-start justify-between gap-3'>
          <div>
            <div className='text-xs font-semibold uppercase tracking-wider text-[#38d6c7]'>
              {data?.asset.exchange ? displayValue(data.asset.exchange) : 'Alpaca asset'} · {symbol}
            </div>
            <h2 className='mt-1 text-2xl font-bold text-[#e6eef5]'>{name}</h2>
          </div>
        </CardHeader>
        <CardContent>
          {loading && !data && (
            <div role='status' aria-label='Loading Alpaca details' className='space-y-3'>
              <span className='sr-only'>Loading Alpaca details…</span>
              <Skeleton className='h-5 w-40' />
              <Skeleton className='h-48' />
            </div>
          )}
          {error && (
            <p role='alert' className='text-sm text-[#fb7185]'>
              {error}
            </p>
          )}
          {data && (
            <>
              <div className='flex flex-wrap items-end gap-x-5 gap-y-2'>
                <strong className='text-3xl text-[#e6eef5]'>{dollars(last)}</strong>
                <span className={`pb-1 text-sm font-semibold ${change !== undefined && change < 0 ? 'text-[#fb7185]' : 'text-[#38d6c7]'}`}>
                  {change === undefined ? 'Change unavailable' : `${change >= 0 ? '+' : ''}${dollars(change)} (${changePercent?.toFixed(2)}%)`}
                </span>
              <span className='pb-1 text-xs text-[#7f91a5]'>Latest IEX trade · {displayTimestamp(timestampField(trade))}</span>
              </div>
              <div className='mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-4'>
                {[
                  ['Bid / Ask', `${dollars(numberField(quote, 'bp'))} / ${dollars(numberField(quote, 'ap'))}`],
                  ['Open / High / Low', `${dollars(numberField(today, 'o'))} / ${dollars(numberField(today, 'h'))} / ${dollars(numberField(today, 'l'))}`],
                  ['Daily volume', displayValue(today?.v)],
                  ['Previous close', dollars(previousClose)],
                ].map(([label, value]) => (
                  <div key={label} className='rounded-md border border-[#1a2937] bg-[#080d14] p-3'>
                    <div className='text-xs text-[#7f91a5]'>{label}</div>
                    <div className='mt-1 break-words text-sm font-semibold text-[#dce6ee]'>{value}</div>
                  </div>
                ))}
              </div>
            </>
          )}
        </CardContent>
      </Card>

      {data && (
        <>
          <section className='rounded-lg border border-[#1a2937] bg-[#0a1119] p-4'>
            <MarketChart key={symbol} symbol={symbol} bars={data.bars} />
          </section>
          <FieldSection title='Asset profile and trading eligibility' fields={data.asset} />
          <div className='grid gap-4 xl:grid-cols-2'>
            <FieldSection title='Latest trade' fields={trade} />
            <FieldSection title='Latest quote' fields={quote} />
            <FieldSection title='Current daily bar' fields={today} />
            <FieldSection title='Previous daily bar' fields={previous} />
            <FieldSection title='Latest minute bar' fields={minute} />
            <FieldSection
              title='Snapshot metadata'
              fields={Object.fromEntries(Object.entries(snapshot ?? {}).filter(([, value]) => typeof value !== 'object' || value === null))}
            />
          </div>
          <details className='group rounded-lg border border-[#1a2937] bg-[#0a1119] p-4'>
            <summary className='cursor-pointer font-semibold text-[#dce6ee] focus-visible:rounded-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#38d6c7]'>
              Daily Bar History
            </summary>
            <div className='mt-3'>
              {data.bars.length ? (
                <Table>
                  <TableHeader>
                    <TableRow>
                      {barKeys.map((key) => (
                        <TableHead key={key}>
                          {labels[key] ?? key} ({key})
                        </TableHead>
                      ))}
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {data.bars.map((bar, index) => (
                      <TableRow key={`${displayValue(bar.t)}-${index}`}>
                        {barKeys.map((key) => (
                        <TableCell key={key} className='whitespace-nowrap'>
                            {key === 't' ? displayTimestamp(bar[key]) : displayValue(bar[key])}
                          </TableCell>
                        ))}
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              ) : (
                <p className='text-sm text-[#7f91a5]'>Alpaca returned no recent daily bars.</p>
              )}
            </div>
          </details>
          <p className='text-xs text-[#7f91a5]'>
            Market fields and prices come from Alpaca; the company overview is separately sourced. IEX prices and volume reflect IEX activity, not the consolidated US market.
            An Alpaca asset’s tradable flag does not enable trading in this workspace.
          </p>
        </>
      )}
    </div>
  )
}
