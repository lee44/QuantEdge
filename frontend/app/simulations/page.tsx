'use client'

import { useEffect, useState } from 'react'
import { ArrowLeft, BarChart3, ChevronDown, ChevronRight, ChevronUp, FlaskConical, Info, Play, Plus, Trash2 } from 'lucide-react'
import { AppShell } from '@/components/app-shell'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { PageHeader, PageLayout, SectionHeading, emptyStateClass, fieldLabelClass } from '@/components/page-layout'
import { Card, CardContent, CardHeader } from '@/components/ui/card'
import { api } from '@/lib/api'

const strategies = [
  ['sma-crossover', 'SMA crossover', 'Compares fast and slow simple moving averages to follow broad trends.'],
  ['rsi-reversion', 'RSI mean reversion', 'Looks for oversold and overbought conditions that may revert.'],
  ['macd-trend', 'MACD trend', 'Measures momentum using fast, slow, and signal moving averages.'],
  ['bollinger-reversion', 'Bollinger Bands', 'Uses volatility bands to identify unusually high or low prices.'],
  ['momentum', 'Momentum', 'Follows assets with strong recent price movement.'],
  ['breakout', 'Price breakout', 'Looks for breaks above recent highs or below recent lows.'],
  ['volume-confirmed', 'Volume confirmation', 'Requires stronger-than-usual volume to confirm a move.'],
  ['atr-volatility', 'ATR volatility sizing', 'Uses volatility to scale position size and manage risk.'],
  ['pairs-spread', 'Pairs/statistical arbitrage', 'Trades the spread between historically related assets.'],
  ['ml-extension', 'Machine-learning extension', 'A guarded slot for out-of-sample model predictions.'],
] as const

type Strategy = (typeof strategies)[number]
type SimulationRun = {
  id: string
  name: string
  results: Array<{
    fast_period: number
    slow_period: number
    metrics: Record<string, string>
    trades: Array<{ side: string; quantity: string; price: string; timestamp: string; reason: string }>
  }>
}

function SymbolInput({ value, symbols, multiple, onChange }: { value: string; symbols: string[]; multiple: boolean; onChange: (value: string) => void }) {
  const [focused, setFocused] = useState(false)
  const currentToken =
    value
      .split(/[\s,]+/)
      .pop()
      ?.toUpperCase() ?? ''
  const selected = new Set(
    value
      .split(/[\s,]+/)
      .filter(Boolean)
      .map((item) => item.toUpperCase()),
  )
  const suggestions = symbols.filter((symbol) => symbol.startsWith(currentToken) && !selected.has(symbol))

  function choose(symbol: string) {
    const match = value.match(/([\s,]*)[^\s,]*$/)
    const prefix = match ? value.slice(0, value.length - match[0].length) + (match[1] ?? '') : ''
    onChange(`${prefix}${symbol} `)
  }

  return (
    <div className='relative'>
      <Input
        className='mt-2'
        value={value}
        onFocus={() => setFocused(true)}
        onBlur={() => window.setTimeout(() => setFocused(false), 120)}
        onChange={(event) => onChange(multiple ? event.target.value.toUpperCase() : event.target.value.toUpperCase().replace(/[\s,]+/g, ''))}
        aria-autocomplete='list'
        aria-expanded={focused && suggestions.length > 0}
      />
      {focused && suggestions.length > 0 && (
        <div className='absolute left-0 right-0 z-50 mt-1 max-h-72 overflow-y-auto rounded-md border border-[#294052] bg-[#101c28] p-1 shadow-xl'>
          {suggestions.map((symbol) => (
            <button
              key={symbol}
              type='button'
              className='flex w-full items-center rounded px-3 py-2 text-left text-sm text-[#dbe7ef] transition-colors hover:bg-[#1b3442] hover:text-white focus:bg-[#1b3442] focus:outline-none'
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => choose(symbol)}
            >
              {symbol}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

function PeriodPairs({ fastPeriods, slowPeriods, onChange }: { fastPeriods: string[]; slowPeriods: string[]; onChange: (fast: string[], slow: string[]) => void }) {
  const pairCount = Math.max(fastPeriods.length, slowPeriods.length)

  return (
    <div className={fieldLabelClass}>
      <div className='grid grid-cols-[1fr_1fr_2.5rem] gap-2'>
        <span className='flex items-center gap-1.5'>
          Short-term EMA{' '}
          <button
            type='button'
            className='text-[#7f91a5] transition-colors hover:text-[#38d6c7] focus:outline-none focus:ring-1 focus:ring-[#38d6c7]'
            title='Faster signals that react more quickly to recent price changes.'
            aria-label='About short-term EMA periods'
          >
            <Info className='size-3.5' />
          </button>
        </span>
        <span className='flex items-center gap-1.5'>
          Long-term EMA{' '}
          <button
            type='button'
            className='text-[#7f91a5] transition-colors hover:text-[#38d6c7] focus:outline-none focus:ring-1 focus:ring-[#38d6c7]'
            title='Slower trend baseline used for comparison.'
            aria-label='About long-term EMA periods'
          >
            <Info className='size-3.5' />
          </button>
        </span>
        <span />
      </div>
      <div className='mt-2 space-y-2'>
        {Array.from({ length: pairCount }, (_, index) => (
          <div key={`period-pair-${index}`} className='grid grid-cols-[1fr_1fr_2.5rem] gap-2'>
            <Input
              type='number'
              min='1'
              aria-label={`Short-term EMA period ${index + 1}`}
              value={fastPeriods[index] ?? ''}
              onChange={(event) =>
                onChange(
                  fastPeriods.map((item, itemIndex) => (itemIndex === index ? event.target.value : item)),
                  slowPeriods,
                )
              }
            />
            <Input
              type='number'
              min='1'
              aria-label={`Long-term EMA period ${index + 1}`}
              value={slowPeriods[index] ?? ''}
              onChange={(event) =>
                onChange(
                  fastPeriods,
                  slowPeriods.map((item, itemIndex) => (itemIndex === index ? event.target.value : item)),
                )
              }
            />
            <Button
              type='button'
              variant='ghost'
              size='icon'
              aria-label={`Delete period pair ${index + 1}`}
              disabled={pairCount === 1}
              onClick={() =>
                onChange(
                  fastPeriods.filter((_, itemIndex) => itemIndex !== index),
                  slowPeriods.filter((_, itemIndex) => itemIndex !== index),
                )
              }
            >
              <Trash2 />
            </Button>
          </div>
        ))}
      </div>
      <Button type='button' variant='ghost' size='sm' className='mt-2 px-0 text-[#38d6c7]' onClick={() => onChange([...fastPeriods, ''], [...slowPeriods, ''])}>
        <Plus /> Add period
      </Button>
    </div>
  )
}

export default function SimulationsPage() {
  const [open, setOpen] = useState(false)
  const [step, setStep] = useState<1 | 2>(1)
  const [draftStrategy, setDraftStrategy] = useState<Strategy | null>(null)
  const [strategy, setStrategy] = useState<Strategy | null>(null)
  const [symbols, setSymbols] = useState('AAPL')
  const [availableSymbols, setAvailableSymbols] = useState<string[]>([])
  const [simulationName, setSimulationName] = useState('')
  const [startDate, setStartDate] = useState('2026-06-08')
  const [endDate, setEndDate] = useState('2026-07-07')
  const [fastPeriods, setFastPeriods] = useState(['3', '5', '8'])
  const [slowPeriods, setSlowPeriods] = useState(['15', '20', '30'])
  const [message, setMessage] = useState('')
  const [simulation, setSimulation] = useState<SimulationRun | null>(null)
  const [expandedResults, setExpandedResults] = useState<Set<string>>(new Set())
  const [running, setRunning] = useState(false)
  const [error, setError] = useState('')
  const [restoring, setRestoring] = useState(true)
  const dateRangeWarning = !startDate || !endDate || new Date(`${endDate}T00:00:00`).getTime() - new Date(`${startDate}T00:00:00`).getTime() > 30 * 24 * 60 * 60 * 1000
  const allowsMultipleSymbols = draftStrategy?.[0] === 'pairs-spread'

  useEffect(() => {
    let active = true
    async function restoreLatestSimulation() {
      try {
        const saved = await api.simulations()
        if (active && saved.length) {
          const latest = await api.simulation(saved[0].id)
          if (active) setSimulation(latest as SimulationRun)
        }
      } catch {
        // Saved results are optional; the page remains usable for a new run.
      } finally {
        if (active) setRestoring(false)
      }
    }
    void restoreLatestSimulation()
    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    let active = true
    void api
      .assets()
      .then((result) => {
        if (active) setAvailableSymbols(result.symbols)
      })
      .catch(() => {
        // Suggestions are optional; manual symbol entry remains available.
      })
    return () => {
      active = false
    }
  }, [])

  function startNewSimulation() {
    setDraftStrategy(strategy)
    setStep(strategy ? 2 : 1)
    setMessage('')
    setError('')
    setOpen(true)
  }

  function choose(item: Strategy) {
    setDraftStrategy(item)
    setStep(2)
  }

  function toggleResult(resultKey: string) {
    setExpandedResults((current) => {
      const next = new Set(current)
      if (next.has(resultKey)) next.delete(resultKey)
      else next.add(resultKey)
      return next
    })
  }

  async function runSimulation() {
    if (!draftStrategy) return
    setRunning(true)
    setError('')
    try {
      const result = await api.runSimulation({
        ...(simulationName.trim() ? { name: simulationName.trim() } : {}),
        symbols: symbols.split(/[\s,]+/).filter(Boolean).slice(0, allowsMultipleSymbols ? 10 : 1),
        fast_periods: fastPeriods.map(Number),
        slow_periods: slowPeriods.map(Number),
        ...(startDate ? { start_date: startDate } : {}),
        ...(endDate ? { end_date: endDate } : {}),
      })
      setStrategy(draftStrategy)
      setSimulation(result)
      setSimulationName(result.name)
      setMessage(`Completed ${result.results.length} held-out configurations for ${symbols}.`)
      setOpen(false)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to run simulation')
    } finally {
      setRunning(false)
    }
  }

  return (
    <AppShell>
      <PageLayout>
        <PageHeader
          eyebrow='RESEARCH LAB · SIMULATION ONLY'
          title='Simulation studio'
          description='Design experiments, compare performance, and validate strategies.'
          actions={
            <Button onClick={startNewSimulation}>
              <FlaskConical /> New simulation
            </Button>
          }
        />

        {!simulation && strategy && (
          <Card className='mb-[13px]'>
            <CardContent className='flex items-center justify-between gap-4'>
              <div>
                <span className='text-xs font-extrabold tracking-[1.8px] text-[#38d6c7]'>SELECTED STRATEGY</span>
                <h2 className='my-1 text-[15px] font-semibold'>{strategy[1]}</h2>
                <p className='text-xs text-[#7f91a5]'>{strategy[2]}</p>
              </div>
              <Button variant='secondary' onClick={startNewSimulation}>
                Change strategy
              </Button>
            </CardContent>
          </Card>
        )}

        <div className={simulation ? '' : 'grid gap-[13px] lg:grid-cols-2'}>
          {!simulation && (
            <Card>
              <CardHeader>
                <SectionHeading eyebrow='EXPERIMENT DESIGN' title={strategy ? `Configure ${strategy[1]}` : 'Choose a strategy to begin'} action={<BarChart3 />} />
              </CardHeader>
              <CardContent>
                {strategy ? (
                  <>
                    <label className={fieldLabelClass}>
                      Symbols
                      <SymbolInput value={symbols} symbols={availableSymbols} multiple={allowsMultipleSymbols} onChange={setSymbols} />
                    </label>
                    <div className='grid gap-4 sm:grid-cols-2'>
                      <label className={fieldLabelClass}>
                        Start date
                        <Input type='date' className='mt-2' value={startDate} onChange={(event) => setStartDate(event.target.value)} />
                      </label>
                      <label className={fieldLabelClass}>
                        End date
                        <Input type='date' className='mt-2' value={endDate} onChange={(event) => setEndDate(event.target.value)} />
                      </label>
                    </div>
                    <PeriodPairs
                      fastPeriods={fastPeriods}
                      slowPeriods={slowPeriods}
                      onChange={(fast, slow) => {
                        setFastPeriods(fast)
                        setSlowPeriods(slow)
                      }}
                    />
                    {dateRangeWarning && (
                      <div className='rounded-md border border-[#d7a84b66] bg-[#2a2112] p-3 text-xs leading-5 text-[#f2d28c]'>
                        Large or unbounded date ranges can take a while because the full historical range will be processed.
                      </div>
                    )}
                    <Button className='w-full' disabled={running} onClick={runSimulation}>
                      <Play /> {running ? 'Running simulation…' : 'Run simulation'}
                    </Button>
                    {message && <div className='my-2 rounded-md border border-[#38d6c744] bg-[#102421] p-3 text-xs text-[#b9fff7]'>{message}</div>}
                    {error && <div className='my-2 rounded-md border border-[#f07f7f66] bg-[#2a1518] p-3 text-xs text-[#ffb5b5]'>{error}</div>}
                  </>
                ) : (
                  <div className={emptyStateClass}>
                    <FlaskConical />
                    <strong className='text-[#a8b7c5]'>Start by choosing a strategy</strong>
                    <span className='text-xs'>Select the technique you want to test and configure its parameters.</span>
                    <Button size='sm' onClick={startNewSimulation}>
                      Choose strategy <ChevronRight />
                    </Button>
                  </div>
                )}
              </CardContent>
            </Card>
          )}
          <Card>
            <CardHeader>
              <SectionHeading eyebrow='PERFORMANCE COMPARISON' title={simulation ? simulation.name : 'No experiments yet'} />
            </CardHeader>
            <CardContent>
              {restoring ? (
                <div className='text-xs text-[#7f91a5]'>Restoring the latest simulation…</div>
              ) : simulation ? (
                <div className='space-y-3'>
                  {simulation.results.map((item) => {
                    const resultKey = `${item.fast_period}-${item.slow_period}`
                    const expanded = expandedResults.has(resultKey)
                    return (
                      <div
                        key={resultKey}
                        role='button'
                        tabIndex={0}
                        aria-expanded={expanded}
                        onClick={() => toggleResult(resultKey)}
                        onKeyDown={(event) => {
                          if (event.key === 'Enter' || event.key === ' ') {
                            event.preventDefault()
                            toggleResult(resultKey)
                          }
                        }}
                        className='cursor-pointer rounded-md border border-[#1d2a38] bg-[#0b131d] p-3 text-xs transition-colors hover:border-[#38d6c766] focus:outline-none focus:ring-1 focus:ring-[#38d6c7]'
                      >
                        <div className='flex items-center justify-between gap-3'>
                          <span>
                            <strong className='text-white'>
                              {item.fast_period}/{item.slow_period}
                            </strong>
                            <span className='ml-2 text-[#7f91a5]'>short / long EMA</span>
                          </span>
                          <div className='flex items-center gap-2'>
                            <span className='text-[#38d6c7]'>Sharpe {Number(item.metrics.sharpe_ratio).toFixed(2)}</span>
                            <Button
                              type='button'
                              variant='ghost'
                              size='icon'
                              className='size-7'
                              aria-label={`${expanded ? 'Collapse' : 'Expand'} ${item.fast_period}/${item.slow_period} performance details`}
                              aria-expanded={expanded}
                              onClick={(event) => {
                                event.stopPropagation()
                                toggleResult(resultKey)
                              }}
                            >
                              {expanded ? <ChevronUp /> : <ChevronDown />}
                            </Button>
                          </div>
                        </div>
                        {expanded && (
                          <>
                            <div className='mt-3 grid grid-cols-2 gap-2 text-[#b9c8d5] sm:grid-cols-3'>
                              <span>
                                Total return <strong className='ml-1 text-white'>{(Number(item.metrics.total_return) * 100).toFixed(2)}%</strong>
                              </span>
                              <span>
                                Annualized <strong className='ml-1 text-white'>{(Number(item.metrics.annualized_return) * 100).toFixed(2)}%</strong>
                              </span>
                              <span>
                                Max drawdown <strong className='ml-1 text-white'>{(Number(item.metrics.max_drawdown) * 100).toFixed(2)}%</strong>
                              </span>
                              <span>
                                Win rate <strong className='ml-1 text-white'>{(Number(item.metrics.win_rate) * 100).toFixed(2)}%</strong>
                              </span>
                              <span>
                                Trades <strong className='ml-1 text-white'>{item.metrics.trade_count}</strong>
                              </span>
                            </div>
                            <div className='mt-3 border-t border-[#1d2a38] pt-3'>
                              <div className='mb-2 font-semibold text-[#b9c8d5]'>Buy / sell activity</div>
                              {item.trades.length ? (
                                <div className='space-y-1'>
                                  {item.trades.map((trade, index) => (
                                    <div key={`${trade.timestamp}-${index}`} className='flex flex-wrap gap-x-3 gap-y-1 text-[#7f91a5]'>
                                      <strong className={trade.side === 'BUY' ? 'text-[#38d6c7]' : 'text-[#f2a6a6]'}>{trade.side}</strong>
                                      <span>
                                        {trade.quantity} @ {trade.price}
                                      </span>
                                      <span>{trade.timestamp}</span>
                                      <span>{trade.reason}</span>
                                    </div>
                                  ))}
                                </div>
                              ) : (
                                <span className='text-[#7f91a5]'>No trades were generated.</span>
                              )}
                            </div>
                          </>
                        )}
                      </div>
                    )
                  })}
                </div>
              ) : (
                <div className={emptyStateClass}>
                  <strong className='text-[#a8b7c5]'>Results will appear here</strong>
                  <span className='text-xs'>Compare returns, drawdown, Sharpe ratio, win rate, and equity curves.</span>
                </div>
              )}
            </CardContent>
          </Card>
        </div>

        <Dialog open={open} onOpenChange={setOpen}>
          <DialogContent className='max-w-[620px]'>
            <DialogHeader>
              <span className='text-xs font-extrabold tracking-[1.8px] text-[#38d6c7]'>NEW SIMULATION</span>
              <DialogTitle>{step === 1 ? 'Choose a strategy' : 'Configure the experiment'}</DialogTitle>
              <DialogDescription>
                {step === 1 ? 'Select the technique to evaluate against historical data.' : `Set the historical sweep for ${draftStrategy?.[1] ?? 'this strategy'}.`}
              </DialogDescription>
            </DialogHeader>
            {step === 1 ? (
              <div className='grid grid-cols-1 gap-2 sm:grid-cols-2'>
                {strategies.map((item) => (
                  <Button key={item[0]} variant='secondary' className='h-auto justify-between whitespace-normal p-4 text-left' onClick={() => choose(item)}>
                    <span>
                      <strong className='block text-sm text-white'>{item[1]}</strong>
                      <small className='mt-1 block font-normal leading-5 text-[#b9d7d3]'>{item[2]}</small>
                    </span>
                    <ChevronRight className='shrink-0 text-[#38d6c7]' />
                  </Button>
                ))}
              </div>
            ) : (
              <div className='space-y-4'>
                <div className='rounded-md border border-[#1d2a38] bg-[#0b131d] p-3'>
                  <span className='text-xs font-extrabold tracking-[1.4px] text-[#38d6c7]'>STRATEGY</span>
                  <strong className='mt-1 block text-sm'>{draftStrategy?.[1]}</strong>
                  <span className='mt-1 block text-xs text-[#7f91a5]'>{draftStrategy?.[2]}</span>
                </div>
                <div className='rounded-md border border-[#1d2a38] bg-[#0b131d] p-3 text-xs leading-5 text-[#9bb0c0]'>
                  The simulation tests every short-term and long-term period combination. Smaller periods are more responsive; larger periods provide a steadier trend
                  reference.
                </div>
                <label className={fieldLabelClass}>
                  Simulation name
                  <Input
                    className='mt-2 mb-1'
                    placeholder='Optional — a random name will be generated'
                    value={simulationName}
                    onChange={(event) => setSimulationName(event.target.value)}
                  />
                </label>
                <label className={fieldLabelClass}>
                  Symbols
                  <SymbolInput value={symbols} symbols={availableSymbols} multiple={allowsMultipleSymbols} onChange={setSymbols} />
                </label>
                <div className='grid gap-4 sm:grid-cols-2'>
                  <label className={fieldLabelClass}>
                    Start date
                    <Input type='date' className='mt-2' value={startDate} onChange={(event) => setStartDate(event.target.value)} />
                  </label>
                  <label className={fieldLabelClass}>
                    End date
                    <Input type='date' className='mt-2' value={endDate} onChange={(event) => setEndDate(event.target.value)} />
                  </label>
                </div>
                <PeriodPairs
                  fastPeriods={fastPeriods}
                  slowPeriods={slowPeriods}
                  onChange={(fast, slow) => {
                    setFastPeriods(fast)
                    setSlowPeriods(slow)
                  }}
                />
                {dateRangeWarning && (
                  <div className='rounded-md border border-[#d7a84b66] bg-[#2a2112] p-3 text-xs leading-5 text-[#f2d28c]'>
                    Large or unbounded date ranges can take a while because the full historical range will be processed.
                  </div>
                )}
                <div className='flex justify-between gap-2 pt-2'>
                  <Button variant='ghost' onClick={() => setStep(1)}>
                    <ArrowLeft /> Back
                  </Button>
                  <Button disabled={running} onClick={runSimulation}>
                    <Play /> {running ? 'Running simulation…' : 'Run simulation'}
                  </Button>
                </div>
                {error && <div className='rounded-md border border-[#f07f7f66] bg-[#2a1518] p-3 text-xs text-[#ffb5b5]'>{error}</div>}
              </div>
            )}
            <p className='mt-5 text-xs leading-5 text-[#647587]'>Strategies generate research proposals only and cannot submit live or paper orders.</p>
          </DialogContent>
        </Dialog>
      </PageLayout>
    </AppShell>
  )
}
