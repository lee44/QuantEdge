'use client'

import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import type { AlpacaFields, AssetForecast } from '@/lib/api'
import { api } from '@/lib/api'
import { Button } from '@/components/ui/button'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'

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

/** Format a daily forecast timestamp without shifting its UTC session date.
 *
 * Args:
 *   stamp: Forecast session timestamp.
 * Returns:
 *   UTC calendar date for the session.
 */
function forecastDate(stamp: string): string {
  return new Date(stamp).toLocaleDateString('en-US', { timeZone: 'UTC', month: 'short', day: 'numeric', year: 'numeric' })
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
  const [forecast, setForecast] = useState<AssetForecast | null>(null)
  const [forecastSteps, setForecastSteps] = useState(5)
  const [forecastLoading, setForecastLoading] = useState(false)
  const [forecastError, setForecastError] = useState<string | null>(null)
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
  const forecastInterval = range === 'today' ? '1h' : '1d'
  const dailyEnd = chartBars(bars).at(-1)?.t
  const forecastMatchesRange = forecast?.symbol === symbol && forecast.interval === forecastInterval
  const forecastMatchesDailyBars = forecastMatchesRange && forecastInterval === '1d' && new Date(forecast.input_end).getTime() === new Date(dailyEnd ?? 0).getTime()
  const forecastBars = forecastMatchesRange && (forecastInterval === '1h' || (forecastMatchesDailyBars && (shortRange || dailyEnd === visible.at(-1)?.t))) ? chartBars(forecast.bars) : []
  /** Request a bounded forecast for the selected Alpaca daily series.
   *
   * Returns:
   *   Resolves after the forecast or its error is displayed.
   */
  async function loadForecast(): Promise<void> {
    setForecastLoading(true)
    setForecastError(null)
    try {
      const result = await api.assetForecast(symbol, forecastSteps, forecastInterval)
      if (forecastInterval === '1d' && new Date(result.input_end).getTime() !== new Date(chartBars(bars).at(-1)?.t ?? 0).getTime()) {
        setForecast(null)
        setForecastError('Alpaca bars changed since this chart loaded. Reload the ticker before forecasting again.')
        return
      }
      setForecast(result)
    } catch (error) {
      setForecast(null)
      setForecastError(error instanceof Error ? error.message : 'Kronos forecast is unavailable')
    } finally {
      setForecastLoading(false)
    }
  }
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
    <div className='flex items-center gap-2'>
      <label id='forecast-steps-label' className='text-xs text-[#a9bac9]'>Forecast {forecastInterval === '1h' ? 'hours' : 'sessions'}</label>
      <Select value={String(forecastSteps)} disabled={forecastLoading} onValueChange={(value) => { setForecastSteps(Number(value)); setForecast(null); setForecastError(null); setSelected(null); setPinned(false) }}>
        <SelectTrigger className='h-8 w-16' aria-labelledby='forecast-steps-label'><SelectValue /></SelectTrigger>
        <SelectContent position='popper' side='bottom' align='start' sideOffset={4} className='max-h-64' viewportClassName='forecast-steps-viewport max-h-64'>{Array.from({ length: 30 }, (_, index) => index + 1).map((count) => <SelectItem key={count} value={String(count)}>{count}</SelectItem>)}</SelectContent>
      </Select>
      <Button type='button' size='sm' variant={forecastMatchesRange ? 'default' : 'outline'} disabled={forecastLoading || (forecastInterval === '1d' && chartBars(bars).length < 2) || (forecastInterval === '1h' && available.length < 2)} onClick={loadForecast}>{forecastLoading ? 'Forecasting…' : forecastMatchesRange ? 'Refresh Kronos' : 'Show Kronos forecast'}</Button>
    </div>
  </div>
  if (visible.length < 2) return <div className='space-y-3'>{controls}<p className='text-sm text-[#7f91a5]'>{intraday.isError && shortRange ? intraday.error.message : intraday.isFetching && shortRange ? 'Loading Alpaca IEX intraday bars…' : `Not enough Alpaca IEX ${shortRange ? 'intraday' : 'daily'} bars for this period.`}</p></div>
  const width = 900
  const left = 62
  const right = 16
  const top = 18
  const bottom = showVolume ? 226 : 278
  const plotWidth = width - left - right
  const lows = [...visible, ...forecastBars].map((bar) => mode === 'line' ? bar.c : bar.l)
  const highs = [...visible, ...forecastBars].map((bar) => mode === 'line' ? bar.c : bar.h)
  const rawMin = Math.min(...lows)
  const rawMax = Math.max(...highs)
  const padding = (rawMax - rawMin || rawMax * 0.01 || 1) * 0.08
  const min = rawMin - padding
  const max = rawMax + padding
  const splitForecast = forecastBars.length > 0
  // Keep enough room for historical context as the forecast grows to 30 points.
  const historyWidth = splitForecast ? plotWidth * (1 - Math.min(forecastBars.length * 0.02, 0.5)) : plotWidth
  const x = (index: number) => splitForecast
    ? index < visible.length
      ? left + index * historyWidth / (visible.length - 1)
      : left + historyWidth + (index - visible.length + 1) * (plotWidth - historyWidth) / (forecastBars.length + 1)
    : left + index * plotWidth / (visible.length + forecastBars.length - 1)
  const y = (value: number) => bottom - (value - min) / (max - min) * (bottom - top)
  const chartSeries = [...visible, ...forecastBars]
  const activeIndex = selected === null ? visible.length - 1 : Math.min(selected, chartSeries.length - 1)
  const active = chartSeries[activeIndex]
  const activeIsForecast = activeIndex >= visible.length
  const prior = chartSeries[activeIndex - 1]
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
      <strong className={activeIsForecast ? 'text-[#fbbf24]' : 'text-[#dce6ee]'}>{activeIsForecast ? 'Kronos forecast · ' : 'Alpaca IEX · '}{date(active.t)}</strong><span>O {price(active.o)}</span><span>H {price(active.h)}</span><span>L {price(active.l)}</span><span>C {price(active.c)}</span><span>Vol {active.v?.toLocaleString('en-US') ?? '—'}</span>
      {delta !== undefined && <span className={delta < 0 ? 'text-[#fb7185]' : 'text-[#38d6c7]'}>{delta >= 0 ? '+' : ''}{price(delta)} ({(delta / prior.c * 100).toFixed(2)}%)</span>}
    </div>
    {forecastError && <p role='alert' className='mb-2 text-sm text-[#fb7185]'>{forecastError}</p>}
    {forecastBars.length > 0 && <p className='mb-2 text-xs text-[#a9bac9]'>Dashed amber line: Kronos-mini model forecast for the next {forecastBars.length} {forecastInterval === '1h' ? 'market hours' : 'trading sessions'}. Based on Alpaca IEX {forecastInterval === '1h' ? 'hourly' : 'daily'} bars through {forecastInterval === '1h' ? date(forecast!.input_end) : forecastDate(forecast!.input_end)}. {forecastInterval === '1h' && 'History points are one minute apart; forecast points are one market hour apart. '}Forecast prices are predictions, not market data or trading signals.</p>}
    <div className='relative'>
      <svg className='w-full rounded-md bg-[#080d14]' viewBox='0 0 900 320' role='img' aria-label={`${symbol} Alpaca IEX ${mode} chart${forecastBars.length ? ' with dashed Kronos forecast' : ''}. Move the pointer to inspect bars and click to keep a selection.`}
        onPointerLeave={() => { if (!pinned) setSelected(null) }}
        onPointerMove={(event) => { if (pinned) return; const svg = event.currentTarget; const matrix = svg.getScreenCTM(); if (!matrix) return; const pointer = svg.createSVGPoint(); pointer.x = event.clientX; pointer.y = event.clientY; const position = pointer.matrixTransform(matrix.inverse()).x; let nearest = 0; for (let index = 1; index < chartSeries.length; index += 1) { if (Math.abs(x(index) - position) < Math.abs(x(nearest) - position)) nearest = index } setSelected(nearest) }}
        onClick={() => setPinned(!pinned)}>
        {[0, 1, 2, 3, 4].map((step) => { const value = min + (max - min) * step / 4; const row = y(value); return <g key={step}><line x1={left} x2={width - right} y1={row} y2={row} stroke='#243544' strokeDasharray='4 5'/><text x={left - 8} y={row + 3} textAnchor='end' fill='#8da0b2' fontSize='9'>{price(value)}</text></g> })}
        {mode === 'line' ? <polyline points={points} fill='none' stroke='#38d6c7' strokeWidth='2.5' vectorEffect='non-scaling-stroke'/> : visible.map((bar, index) => { const color = bar.c >= bar.o ? '#38d6c7' : '#fb7185'; const center = x(index); const candleWidth = Math.max(3, Math.min(18, historyWidth / visible.length * 0.6)); return <g key={bar.t}><line x1={center} x2={center} y1={y(bar.h)} y2={y(bar.l)} stroke={color} strokeWidth='2'/><rect x={center - candleWidth / 2} y={Math.min(y(bar.o), y(bar.c))} width={candleWidth} height={Math.max(2, Math.abs(y(bar.o) - y(bar.c)))} fill={color}/></g> })}
        {forecastBars.length > 0 && <g pointerEvents='none'><rect x={x(visible.length - 1)} y={top} width={width - right - x(visible.length - 1)} height={bottom - top} fill='#fbbf24' opacity='0.07'/><line x1={x(visible.length - 1)} x2={x(visible.length - 1)} y1={top} y2={bottom} stroke='#fbbf24' strokeDasharray='3 4'/><text x={x(visible.length - 1) + 8} y={top + 12} fill='#fbbf24' fontSize='10'>{forecastInterval === '1h' ? 'Hourly' : 'Daily'} forecast</text><polyline points={[visible.at(-1)!, ...forecastBars].map((bar, index) => `${x(visible.length - 1 + index)},${y(bar.c)}`).join(' ')} fill='none' stroke='#fbbf24' strokeWidth='2.5' strokeDasharray='7 5' vectorEffect='non-scaling-stroke'/>{forecastBars.map((bar, index) => <circle key={bar.t} cx={x(visible.length + index)} cy={y(bar.c)} r='3' fill='#fbbf24'/>)}</g>}
        {showVolume && visible.map((bar, index) => <rect key={`volume-${bar.t}`} x={x(index) - Math.max(2, historyWidth / visible.length * 0.3)} y={300 - (bar.v ?? 0) / maxVolume * 60} width={Math.max(4, historyWidth / visible.length * 0.6)} height={(bar.v ?? 0) / maxVolume * 60} fill={bar.c >= bar.o ? '#246f68' : '#874354'}/>)}
        <line x1={x(activeIndex)} x2={x(activeIndex)} y1={top} y2={showVolume ? 300 : bottom} stroke='#a9bac9' strokeDasharray='4 4' pointerEvents='none'/>
        <circle cx={x(activeIndex)} cy={y(active.c)} r='5' fill='#e6eef5' stroke={activeIsForecast ? '#fbbf24' : '#38d6c7'} strokeWidth='2' pointerEvents='none'/>
        <text x={left} y='317' fill='#8da0b2' fontSize='9'>{date(visible[0].t)}</text><text x={width - right} y='317' textAnchor='end' fill='#8da0b2' fontSize='9'>{forecastBars.length ? forecastInterval === '1h' ? date(forecastBars.at(-1)!.t) : forecastDate(forecastBars.at(-1)!.t) : date(visible.at(-1)!.t)}</text>
      </svg>
    </div>
    {forecastMatchesRange && forecast && <section className='mt-4 rounded-lg border border-[#59491c] bg-[#17160f] p-3' aria-label='Kronos forecast details'>
      <div className='mb-3 flex flex-wrap items-baseline justify-between gap-2'>
        <h4 className='text-sm font-semibold text-[#fbbf24]'>Kronos forecast</h4>
        <p className='text-xs text-[#a9bac9]'>Model: {forecast.model} · Input: Alpaca IEX {forecastInterval === '1h' ? 'hourly' : 'daily'} bars through {forecastInterval === '1h' ? date(forecast.input_end) : forecastDate(forecast.input_end)} · Generated {new Date(forecast.generated_at).toLocaleString('en-US')}</p>
      </div>
      {range === '7d' && <p className='mb-2 text-xs text-[#a9bac9]'>This 7D forecast uses daily bars and is listed below.</p>}
      <div className='overflow-x-auto'>
        <Table>
          <TableHeader><TableRow><TableHead>Session</TableHead><TableHead className='text-right'>Open</TableHead><TableHead className='text-right'>High</TableHead><TableHead className='text-right'>Low</TableHead><TableHead className='text-right'>Close</TableHead><TableHead className='text-right'>Volume</TableHead></TableRow></TableHeader>
          <TableBody>{chartBars(forecast.bars).map((bar) => <TableRow key={bar.t}><TableCell className='whitespace-nowrap'>{forecastInterval === '1h' ? date(bar.t) : forecastDate(bar.t)}</TableCell><TableCell className='text-right'>{price(bar.o)}</TableCell><TableCell className='text-right'>{price(bar.h)}</TableCell><TableCell className='text-right'>{price(bar.l)}</TableCell><TableCell className='text-right font-semibold text-[#fbbf24]'>{price(bar.c)}</TableCell><TableCell className='text-right'>{bar.v?.toLocaleString('en-US') ?? '—'}</TableCell></TableRow>)}</TableBody>
        </Table>
      </div>
      <p className='mt-2 text-xs text-[#a9bac9]'>All values in this panel are model predictions, not observed prices or trading signals.</p>
    </section>}
  </div>
}
