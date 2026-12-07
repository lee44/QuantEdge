import type { AssetMarket, AlpacaFields } from '@/lib/api'
import { Card, CardContent, CardHeader } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'

type MarketAssetDetailProps = {
  symbol: string
  name: string
  data?: AssetMarket
  error?: string
  loading: boolean
}

const labels: Record<string, string> = {
  ap: 'Ask price', as: 'Ask size', ax: 'Ask exchange', bp: 'Bid price', bs: 'Bid size', bx: 'Bid exchange',
  c: 'Close / conditions', h: 'High', l: 'Low', n: 'Trade count', o: 'Open', p: 'Price', s: 'Size',
  t: 'Timestamp', v: 'Volume', vw: 'Volume weighted price', x: 'Exchange', z: 'Tape', i: 'Trade ID',
  class: 'Asset class', id: 'Alpaca asset ID',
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
              <dt className='text-xs text-[#7f91a5]'>{labels[key] ?? key.replaceAll('_', ' ')} <span className='opacity-60'>({key})</span></dt>
              <dd className='mt-1 break-words text-sm text-[#dce6ee]'>{displayValue(value)}</dd>
            </div>
          ))}
        </dl>
      ) : <p className='text-sm text-[#7f91a5]'>Alpaca did not return fields for this section.</p>}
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
  const changePercent = change !== undefined && previousClose ? change / previousClose * 100 : undefined
  const closes = (data?.bars ?? []).map((bar) => numberField(bar, 'c')).filter((value): value is number => value !== undefined)
  const min = Math.min(...closes)
  const range = Math.max(...closes) - min || 1
  const points = closes.map((close, index) => `${index / Math.max(closes.length - 1, 1) * 100},${40 - (close - min) / range * 36}`).join(' ')
  const barKeys = Array.from(new Set((data?.bars ?? []).flatMap((bar) => Object.keys(bar))))

  return (
    <div className='space-y-4'>
      <Card className='border-[#1a2937] bg-[#0a1119]'>
        <CardHeader className='flex flex-row flex-wrap items-start justify-between gap-3'>
          <div>
            <div className='text-xs font-semibold uppercase tracking-wider text-[#38d6c7]'>{data?.asset.exchange ? displayValue(data.asset.exchange) : 'Alpaca asset'} · {symbol}</div>
            <h2 className='mt-1 text-2xl font-bold text-[#e6eef5]'>{name}</h2>
            <p className='mt-1 text-xs text-[#7f91a5]'>Alpaca asset profile · IEX market data</p>
          </div>
        </CardHeader>
        <CardContent>
          {loading && !data && <p className='text-sm text-[#7f91a5]'>Loading Alpaca details…</p>}
          {error && <p role='alert' className='text-sm text-[#fb7185]'>{error}</p>}
          {data && <>
            <div className='flex flex-wrap items-end gap-x-5 gap-y-2'>
              <strong className='text-3xl text-[#e6eef5]'>{dollars(last)}</strong>
              <span className={`pb-1 text-sm font-semibold ${change !== undefined && change < 0 ? 'text-[#fb7185]' : 'text-[#38d6c7]'}`}>
                {change === undefined ? 'Change unavailable' : `${change >= 0 ? '+' : ''}${dollars(change)} (${changePercent?.toFixed(2)}%)`}
              </span>
              <span className='pb-1 text-xs text-[#7f91a5]'>Latest IEX trade · {displayValue(trade?.t)}</span>
            </div>
            <div className='mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-4'>
              {[
                ['Bid / Ask', `${dollars(numberField(quote, 'bp'))} / ${dollars(numberField(quote, 'ap'))}`],
                ['Open / High / Low', `${dollars(numberField(today, 'o'))} / ${dollars(numberField(today, 'h'))} / ${dollars(numberField(today, 'l'))}`],
                ['Daily volume', displayValue(today?.v)],
                ['Previous close', dollars(previousClose)],
              ].map(([label, value]) => <div key={label} className='rounded-md border border-[#1a2937] bg-[#080d14] p-3'><div className='text-xs text-[#7f91a5]'>{label}</div><div className='mt-1 break-words text-sm font-semibold text-[#dce6ee]'>{value}</div></div>)}
            </div>
          </>}
        </CardContent>
      </Card>

      {data && <>
        <section className='rounded-lg border border-[#1a2937] bg-[#0a1119] p-4'>
          <div className='mb-3 flex flex-wrap items-baseline justify-between gap-2'><h3 className='font-semibold text-[#dce6ee]'>Recent daily closes</h3><span className='text-xs text-[#7f91a5]'>{data.bars.length} IEX daily bars · oldest to newest</span></div>
          {closes.length > 1 ? <svg className='h-40 w-full overflow-visible' viewBox='0 0 100 42' preserveAspectRatio='none' role='img' aria-label={`${symbol} recent daily close chart`}><polyline className='fill-none stroke-[#38d6c7] [stroke-width:1.5] [vector-effect:non-scaling-stroke]' points={points} /></svg> : <p className='text-sm text-[#7f91a5]'>Not enough daily bars for a chart.</p>}
        </section>
        <FieldSection title='Asset profile and trading eligibility' fields={data.asset} />
        <div className='grid gap-4 xl:grid-cols-2'>
          <FieldSection title='Latest trade' fields={trade} />
          <FieldSection title='Latest quote' fields={quote} />
          <FieldSection title='Current daily bar' fields={today} />
          <FieldSection title='Previous daily bar' fields={previous} />
          <FieldSection title='Latest minute bar' fields={minute} />
          <FieldSection title='Snapshot metadata' fields={Object.fromEntries(Object.entries(snapshot ?? {}).filter(([, value]) => typeof value !== 'object' || value === null))} />
        </div>
        <section className='rounded-lg border border-[#1a2937] bg-[#0a1119] p-4'>
          <h3 className='mb-3 font-semibold text-[#dce6ee]'>Daily bar history</h3>
          {data.bars.length ? <Table><TableHeader><TableRow>{barKeys.map((key) => <TableHead key={key}>{labels[key] ?? key} ({key})</TableHead>)}</TableRow></TableHeader><TableBody>{data.bars.map((bar, index) => <TableRow key={`${displayValue(bar.t)}-${index}`}>{barKeys.map((key) => <TableCell key={key} className='whitespace-nowrap'>{displayValue(bar[key])}</TableCell>)}</TableRow>)}</TableBody></Table> : <p className='text-sm text-[#7f91a5]'>Alpaca returned no recent daily bars.</p>}
        </section>
        <p className='text-xs text-[#7f91a5]'>All fields shown above come from Alpaca. IEX prices and volume reflect IEX activity, not the consolidated US market. An Alpaca asset’s tradable flag does not enable trading in this workspace.</p>
      </>}
    </div>
  )
}
