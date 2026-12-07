'use client'

import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import type { AlpacaFields } from '@/lib/api'
import { api } from '@/lib/api'
import { Button } from '@/components/ui/button'

type Bar = { t: string; o: number; h: number; l: number; c: number; v?: number }
type Range = 'today' | '7d' | '1M' | '3M' | '6M' | 'YTD' | '1Y'
type ShortRange = 'today' | '7d'
const periods: { value: Range; label: string }[] = [
  { value: 'today', label: 'Today' }, { value: '7d', label: '7D' },
  { value: '1M', label: '1M' }, { value: '3M', label: '3M' }, { value: '6M', label: '6M' },
  { value: 'YTD', label: 'YTD' }, { value: '1Y', label: '1Y' },
]

/** Read usable Alpaca daily bars in chronological order.
 *
 * Args:
 *   fields: Raw Alpaca daily bars.
 * Returns:
 *   Bars with numeric OHLC values.
 */
function chartBars(fields: AlpacaFields[]): Bar[] {
  return fields.flatMap((field) => {
    const { t, o, h, l, c, v } = field
    return typeof t === 'string' && [o, h, l, c].every((value) => typeof value === 'number' && Number.isFinite(value))
      ? [{ t, o: o as number, h: h as number, l: l as number, c: c as number, v: typeof v === 'number' ? v : undefined }]
      : []
  })
}

/** Format a provider price for chart labels.
 *
 * Args:
 *   value: Price to format.
 * Returns:
 *   US dollar text.
 */
function price(value: number): string {
  return value.toLocaleString('en-US', { style: 'currency', currency: 'USD' })
}

/** Find the inclusive UTC start of a chart period.
 *
 * Args:
 *   range: Selected calendar period.
 *   now: Current date.
 * Returns:
 *   Period start date in UTC.
 */
function periodStart(range: Range, now: Date): Date {
  const start = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate()))
  if (range === 'today' || range === '7d') return start
  if (range === 'YTD') return new Date(Date.UTC(now.getUTCFullYear(), 0, 1))
  const day = start.getUTCDate()
  start.setUTCDate(1)
  if (range === '1Y') start.setUTCFullYear(start.getUTCFullYear() - 1)
  else start.setUTCMonth(start.getUTCMonth() - ({ '1M': 1, '3M': 3, '6M': 6 } as const)[range])
  const lastDay = new Date(Date.UTC(start.getUTCFullYear(), start.getUTCMonth() + 1, 0)).getUTCDate()
  start.setUTCDate(Math.min(day, lastDay))
  return start
}

/** Display a daily IEX chart with range, mode, pointer, and keyboard controls.
 *
 * Args:
 *   symbol: Selected ticker.
 *   bars: Alpaca daily bars.
 * Returns:
 *   Interactive chart and controls.
 */
export function MarketChart({ symbol, bars }: { symbol: string; bars: AlpacaFields[] }) {
  const [range, setRange] = useState<Range>('today')
  const [mode, setMode] = useState<'line' | 'candles'>('line')
  const [showVolume, setShowVolume] = useState(false)
  const [selected, setSelected] = useState<number | null>(null)
  const [pinned, setPinned] = useState(false)
  useEffect(() => { setSelected(null); setPinned(false) }, [symbol, range])
  const shortRange = range === 'today' || range === '7d' ? range as ShortRange : null
  const intraday = useQuery({
    queryKey: ['alpaca-intraday', symbol, shortRange],
    queryFn: () => api.assetIntraday(symbol, shortRange!),
    enabled: shortRange !== null,
    staleTime: 15_000,
    refetchInterval: 30_000,
    retry: false,
  })
  const available = chartBars(shortRange ? intraday.data?.bars ?? [] : bars)
  const start = periodStart(range, new Date())
  const visible = shortRange ? available : available.filter((bar) => new Date(bar.t) >= start)
  const controls = <div className='flex flex-wrap items-center gap-2' aria-label='Chart controls'>
    <div className='flex flex-wrap gap-1' role='group' aria-label='Date period'>
      {periods.map((period) => <Button key={period.value} type='button' size='sm' variant={range === period.value ? 'default' : 'outline'} onClick={() => setRange(period.value)} aria-pressed={range === period.value}>{period.label}</Button>)}
    </div>
    <span className='h-6 w-px shrink-0 bg-[#344554]' aria-hidden='true' />
    <div className='flex flex-wrap gap-1' role='group' aria-label='Graph display'>
      <Button type='button' size='sm' variant={mode === 'line' ? 'default' : 'outline'} onClick={() => setMode('line')} aria-pressed={mode === 'line'}>Line</Button>
      <Button type='button' size='sm' variant={mode === 'candles' ? 'default' : 'outline'} onClick={() => setMode('candles')} aria-pressed={mode === 'candles'}>Candles</Button>
      <Button type='button' size='sm' variant={showVolume ? 'default' : 'outline'} onClick={() => setShowVolume(!showVolume)} aria-pressed={showVolume}>Volume</Button>
    </div>
  </div>
  if (visible.length < 2) return <div className='space-y-3'>{controls}<p className='text-sm text-[#7f91a5]'>{intraday.isError && shortRange ? intraday.error.message : intraday.isFetching && shortRange ? 'Loading Alpaca IEX intraday bars…' : `Not enough Alpaca IEX ${shortRange ? 'intraday' : 'daily'} bars for this period.`}</p></div>
  const width = 900
  const left = 62
  const right = 16
  const top = 18
  const bottom = showVolume ? 226 : 278
  const plotWidth = width - left - right
  const lows = visible.map((bar) => mode === 'line' ? bar.c : bar.l)
  const highs = visible.map((bar) => mode === 'line' ? bar.c : bar.h)
  const rawMin = Math.min(...lows)
  const rawMax = Math.max(...highs)
  const padding = (rawMax - rawMin || rawMax * 0.01 || 1) * 0.08
  const min = rawMin - padding
  const max = rawMax + padding
  const x = (index: number) => left + index * plotWidth / (visible.length - 1)
  const y = (value: number) => bottom - (value - min) / (max - min) * (bottom - top)
  const activeIndex = selected === null ? visible.length - 1 : Math.min(selected, visible.length - 1)
  const active = visible[activeIndex]
  const prior = visible[activeIndex - 1]
  const delta = prior ? active.c - prior.c : undefined
  const maxVolume = Math.max(...visible.map((bar) => bar.v ?? 0), 1)
  const points = visible.map((bar, index) => `${x(index)},${y(bar.c)}`).join(' ')
  const date = (stamp: string) => new Date(stamp).toLocaleString('en-US', { timeZone: shortRange ? 'America/New_York' : 'UTC', month: 'short', day: 'numeric', year: 'numeric', ...(shortRange ? { hour: 'numeric', minute: '2-digit', timeZoneName: 'short' as const } : {}) })
  return <div>
    <div className='mb-4 flex flex-wrap items-center justify-between gap-3'>
      <div><h3 className='font-semibold text-[#dce6ee]'>{shortRange ? 'Intraday price history' : 'Daily price history'}</h3><p className='text-xs text-[#7f91a5]'>{visible.length} Alpaca IEX {shortRange ? 'intraday' : 'daily'} bars · {date(visible[0].t)} – {date(visible[visible.length - 1].t)}</p></div>
      {controls}
    </div>
    <div className='mb-2 flex flex-wrap items-baseline gap-x-4 gap-y-1 text-sm' aria-live='polite'>
      <strong className='text-[#dce6ee]'>{date(active.t)}</strong><span>O {price(active.o)}</span><span>H {price(active.h)}</span><span>L {price(active.l)}</span><span>C {price(active.c)}</span><span>Vol {active.v?.toLocaleString('en-US') ?? '—'}</span>
      {delta !== undefined && <span className={delta < 0 ? 'text-[#fb7185]' : 'text-[#38d6c7]'}>{delta >= 0 ? '+' : ''}{price(delta)} ({(delta / prior.c * 100).toFixed(2)}%)</span>}
    </div>
    <div className='relative'>
      <svg className='w-full rounded-md bg-[#080d14]' viewBox='0 0 900 320' role='img' aria-label={`${symbol} daily IEX ${mode} chart. Move the pointer to inspect bars and click to keep a selection.`}
        onPointerLeave={() => { if (!pinned) setSelected(null) }}
        onPointerMove={(event) => { if (pinned) return; const svg = event.currentTarget; const matrix = svg.getScreenCTM(); if (!matrix) return; const pointer = svg.createSVGPoint(); pointer.x = event.clientX; pointer.y = event.clientY; const position = pointer.matrixTransform(matrix.inverse()).x; setSelected(Math.max(0, Math.min(visible.length - 1, Math.round((position - left) / plotWidth * (visible.length - 1))))) }}
        onClick={() => setPinned(!pinned)}>
        {[0, 1, 2, 3, 4].map((step) => { const value = min + (max - min) * step / 4; const row = y(value); return <g key={step}><line x1={left} x2={width - right} y1={row} y2={row} stroke='#243544' strokeDasharray='4 5'/><text x={left - 8} y={row + 3} textAnchor='end' fill='#8da0b2' fontSize='9'>{price(value)}</text></g> })}
        {mode === 'line' ? <polyline points={points} fill='none' stroke='#38d6c7' strokeWidth='2.5' vectorEffect='non-scaling-stroke'/> : visible.map((bar, index) => { const color = bar.c >= bar.o ? '#38d6c7' : '#fb7185'; const center = x(index); const candleWidth = Math.max(3, Math.min(18, plotWidth / visible.length * 0.6)); return <g key={bar.t}><line x1={center} x2={center} y1={y(bar.h)} y2={y(bar.l)} stroke={color} strokeWidth='2'/><rect x={center - candleWidth / 2} y={Math.min(y(bar.o), y(bar.c))} width={candleWidth} height={Math.max(2, Math.abs(y(bar.o) - y(bar.c)))} fill={color}/></g> })}
        {showVolume && visible.map((bar, index) => <rect key={`volume-${bar.t}`} x={x(index) - Math.max(2, plotWidth / visible.length * 0.3)} y={300 - (bar.v ?? 0) / maxVolume * 60} width={Math.max(4, plotWidth / visible.length * 0.6)} height={(bar.v ?? 0) / maxVolume * 60} fill={bar.c >= bar.o ? '#246f68' : '#874354'}/>)}
        <line x1={x(activeIndex)} x2={x(activeIndex)} y1={top} y2={showVolume ? 300 : bottom} stroke='#a9bac9' strokeDasharray='4 4' pointerEvents='none'/>
        <circle cx={x(activeIndex)} cy={y(active.c)} r='5' fill='#e6eef5' stroke='#38d6c7' strokeWidth='2' pointerEvents='none'/>
        <text x={left} y='317' fill='#8da0b2' fontSize='9'>{date(visible[0].t)}</text><text x={width - right} y='317' textAnchor='end' fill='#8da0b2' fontSize='9'>{date(visible[visible.length - 1].t)}</text>
      </svg>
    </div>
  </div>
}
