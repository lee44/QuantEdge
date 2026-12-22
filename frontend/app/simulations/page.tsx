'use client'

import { useEffect, useRef, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import {
  ArrowLeft,
  ChevronsLeft,
  ChevronsRight,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Expand,
  FlaskConical,
  Info,
  LoaderCircle,
  Minimize2,
  Play,
  Plus,
  Trash2,
} from 'lucide-react'
import { AppShell } from '@/components/app-shell'
import { PageSkeleton } from '@/components/page-skeleton'
import { Button } from '@/components/ui/button'
import { ClickTooltip } from '@/components/ui/click-tooltip'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { PageHeader, PageLayout, SectionHeading, emptyStateClass, fieldLabelClass } from '@/components/page-layout'
import { Card, CardContent, CardHeader } from '@/components/ui/card'
import { api } from '@/lib/api'

const strategies = [
  ['ema-trend', 'EMA crossover', 'Compares a fast and slow exponential moving average.'],
  ['sma-crossover', 'SMA crossover', 'Compares fast and slow simple moving averages to follow broad trends.'],
  ['rsi-reversion', 'RSI mean reversion', 'Looks for oversold and overbought conditions that may revert.'],
  ['macd-trend', 'MACD trend', 'Measures momentum using fast, slow, and signal moving averages.'],
  ['bollinger-reversion', 'Bollinger Bands', 'Uses volatility bands to identify unusually high or low prices.'],
  ['momentum', 'Momentum', 'Follows assets with strong recent price movement.'],
  ['breakout', 'Price breakout', 'Looks for breaks above recent highs or below recent lows.'],
  ['volume-confirmed', 'Volume confirmation', 'Requires stronger-than-usual volume to confirm a move.'],
  ['atr-volatility', 'ATR volatility sizing', 'Uses volatility to scale position size and manage risk.'],
  ['pairs-spread', 'Pairs/statistical arbitrage', 'Trades the spread between historically related assets.'],
  ['ml-extension', 'Machine-learning extension', 'A guarded slot for out-of-sample model predictions. Configure this later.', false],
] as const

type Strategy = (typeof strategies)[number]
type SimulationSummary = {
  id: string
  name: string
  strategy_id: string
  created_at: string
  started_at?: string | null
  finished_at?: string | null
  dataset_path: string
  configuration_count: number
  start_date?: string | null
  end_date?: string | null
  status?: 'QUEUED' | 'RUNNING' | 'SUCCEEDED' | 'FAILED' | 'running' | 'failed'
  progress?: { percent: number; stage?: string | null; message?: string | null } | null
  error?: string | null
  job_id?: string | null
}

type SimulationRun = {
  id: string
  name: string
  strategy_id: string
  started_at?: string | null
  finished_at?: string | null
  start_date?: string | null
  end_date?: string | null
  results: Array<{
    fast_period?: number
    slow_period?: number
    parameters?: Record<string, unknown>
    metrics: Record<string, string>
    training_metrics?: Record<string, string>
    benchmark_metrics?: Record<string, string>
    benchmark_curve?: Array<{ timestamp: string; price: string }>
    risk_metrics?: Record<string, string>
    comparison?: Record<string, string>
    trades: Array<{ side: string; quantity: string; price: string; timestamp: string; reason: string }>
    activity_trades?: Array<{ side: string; quantity: string; price: string; timestamp: string; reason: string }>
  }>
  costs?: { commission: string; slippage_bps: string; assumptions?: string | null }
  validation?: { method: string; test_fraction: number; train_fraction?: number; test_window?: number; step_size?: number }
}
type SimulationVariation = SimulationRun['results'][number]

const strategyLabels: Record<string, string> = Object.fromEntries(strategies.map(([id, label]) => [id, label]))

function requestSymbolsValid(value: string, multiple: boolean) {
  const count = value.split(/[\s,]+/).filter(Boolean).length
  return count > 0 && (multiple || count === 1)
}

const numericParameterDefaults: Record<string, Record<string, string>> = {
  'rsi-reversion': { period: '14', oversold: '30', overbought: '70' },
  'macd-trend': { fast_period: '12', slow_period: '26', signal_period: '9' },
  'bollinger-reversion': { period: '20', standard_deviations: '2' },
  momentum: { lookback_period: '20' },
  breakout: { lookback_period: '20' },
  'volume-confirmed': { lookback_period: '20', volume_multiplier: '1.5' },
  'atr-volatility': { atr_period: '14', risk_multiplier: '1' },
  'pairs-spread': { lookback_period: '20', entry_zscore: '2', exit_zscore: '0.5' },
}

function InfoLabel({ label, description }: { label: string; description: string }) {
  return (
    <ClickTooltip
      aria-label={`${label}: ${description}`}
      content={description}
      clickOnly
      triggerClassName='border-b border-dotted border-[#7f91a5] transition-colors hover:border-[#38d6c7] hover:text-[#38d6c7]'
    >
      {label}
    </ClickTooltip>
  )
}

function InputLabel({ label, description }: { label: string; description: string }) {
  return (
    <span className='flex items-center gap-1.5'>
      {label}
      <ClickTooltip
        aria-label={`About ${label}`}
        content={description}
        clickOnly
        triggerClassName='text-[#7f91a5] transition-colors hover:text-[#38d6c7]'
      >
        <Info className='size-3.5' />
      </ClickTooltip>
    </span>
  )
}

/** Format a server-provided simulation metric for compact result cards.
 *
 * Args:
 *   key: Metric name returned by the simulation API.
 *   value: Metric value, normally serialized as a decimal string.
 *
 * Returns:
 *   A rounded display value with a percent sign for rate-based metrics.
 */
function formatSimulationMetric(key: string, value: string | number): string {
  const normalizedKey = key.toLowerCase()
  const isPercentage = /(^|_)(annualized_)?return$/.test(normalizedKey) ||
    normalizedKey.includes('annualized_return') ||
    normalizedKey.includes('drawdown') ||
    normalizedKey.includes('volatility') ||
    normalizedKey.includes('win_rate') ||
    normalizedKey.includes('downside_deviation') ||
    normalizedKey.includes('value_at_risk')
  const isCount = ['count', 'periods_per_year'].some((term) => normalizedKey.includes(term))
  const rawValue = String(value)
  const scientific = rawValue.match(/^([+-]?\d+(?:\.\d+)?)[eE]([+-]?\d+)$/)
  if (scientific) {
    const exponent = Number(scientific[2]) + (isPercentage ? 2 : 0)
    const roundedMantissa = Number(scientific[1]).toFixed(2)
    if (Number(roundedMantissa) === 0) return isPercentage ? '0.00%' : '0.00'
    return `${roundedMantissa}e${exponent >= 0 ? '+' : ''}${exponent}${isPercentage ? '%' : ''}`
  }

  const numericValue = Number(value)
  if (!Number.isFinite(numericValue)) return rawValue
  if (isCount) return Math.round(numericValue).toLocaleString('en-US')
  if (isPercentage) return `${(numericValue * 100).toFixed(2)}%`
  return numericValue.toFixed(2)
}

/** Return the inclusive number of calendar days in a requested simulation range. */
function simulationDuration(startDate?: string | null, endDate?: string | null) {
  if (!startDate || !endDate) return 'Duration unavailable'
  const start = new Date(`${startDate}T00:00:00Z`).getTime()
  const end = new Date(`${endDate}T00:00:00Z`).getTime()
  if (!Number.isFinite(start) || !Number.isFinite(end) || end < start) return 'Duration unavailable'
  const days = Math.floor((end - start) / (24 * 60 * 60 * 1000)) + 1
  return `${days} ${days === 1 ? 'day' : 'days'}`
}

/** Return elapsed wall-clock time for a completed simulation job. */
function simulationRuntime(startedAt?: string | null, finishedAt?: string | null, currentTime = Date.now(), inProgress = false) {
  if (!startedAt) return inProgress ? 'Starting…' : 'Runtime unavailable'
  const elapsedMilliseconds = (finishedAt ? new Date(finishedAt).getTime() : currentTime) - new Date(startedAt).getTime()
  if (!Number.isFinite(elapsedMilliseconds) || elapsedMilliseconds < 0) return 'Runtime unavailable'
  const totalSeconds = Math.floor(elapsedMilliseconds / 1000)
  if (totalSeconds < 1) return inProgress ? '0 s' : `${elapsedMilliseconds} ms`
  if (totalSeconds < 60) return `${totalSeconds} s`
  const minutes = Math.floor(totalSeconds / 60)
  const seconds = Math.round(totalSeconds % 60)
  return `${minutes}m ${seconds}s`
}

function formatTradeAxisTimestamp(timestamp: string, startTimestamp: string, endTimestamp: string) {
  const value = new Date(timestamp)
  const start = new Date(startTimestamp).getTime()
  const end = new Date(endTimestamp).getTime()
  if (Number.isNaN(value.getTime()) || Number.isNaN(start) || Number.isNaN(end)) return timestamp

  const span = Math.abs(end - start)
  if (span < 24 * 60 * 60 * 1000) {
    return new Intl.DateTimeFormat(undefined, { hour: '2-digit', minute: '2-digit', hour12: false, timeZone: 'UTC' }).format(value)
  }
  if (span < 180 * 24 * 60 * 60 * 1000) {
    return new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', timeZone: 'UTC' }).format(value)
  }
  if (span < 2 * 365 * 24 * 60 * 60 * 1000) {
    return new Intl.DateTimeFormat(undefined, { month: 'short', year: 'numeric', timeZone: 'UTC' }).format(value)
  }
  return new Intl.DateTimeFormat(undefined, { year: 'numeric', timeZone: 'UTC' }).format(value)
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
          <ClickTooltip aria-label='About short-term EMA periods' content='Faster signals that react more quickly to recent price changes.' triggerClassName='text-[#7f91a5] transition-colors hover:text-[#38d6c7]'>
            <Info className='size-3.5' />
          </ClickTooltip>
        </span>
        <span className='flex items-center gap-1.5'>
          Long-term EMA{' '}
          <ClickTooltip aria-label='About long-term EMA periods' content='Slower trend baseline used for comparison.' triggerClassName='text-[#7f91a5] transition-colors hover:text-[#38d6c7]'>
            <Info className='size-3.5' />
          </ClickTooltip>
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

/** Render the parameter controls for the selected strategy.
 *
 * Args:
 *   strategyId: Identifier for the selected strategy.
 *   fastPeriods: EMA or SMA short-period values.
 *   slowPeriods: EMA or SMA long-period values.
 *   onPeriodsChange: Callback for paired moving-average values.
 *   values: String values for the selected strategy's scalar parameters.
 *   onValueChange: Callback for a scalar parameter update.
 *
 * Returns:
 *   The strategy-specific parameter controls.
 */
function StrategyParameters({
  strategyId,
  fastPeriods,
  slowPeriods,
  onPeriodsChange,
  values,
  onValueChange,
}: {
  strategyId: string
  fastPeriods: string[]
  slowPeriods: string[]
  onPeriodsChange: (fast: string[], slow: string[]) => void
  values: Record<string, string>
  onValueChange: (key: string, value: string) => void
}) {
  if (strategyId === 'ema-trend' || strategyId === 'sma-crossover') {
    return <PeriodPairs fastPeriods={fastPeriods} slowPeriods={slowPeriods} onChange={onPeriodsChange} />
  }

  const fields = Object.keys(numericParameterDefaults[strategyId] ?? {})
  return (
    <div className={fieldLabelClass}>
      <span>{strategyLabels[strategyId] ?? 'Strategy'} parameters</span>
      <div className='mt-2 grid gap-3 sm:grid-cols-3'>
        {fields.map((key) => (
          <label key={key} className='text-xs font-semibold text-[#b9d7d3]'>
            <InputLabel label={key.replaceAll('_', ' ')} description={`Controls the ${key.replaceAll('_', ' ')} value used by this strategy.`} />
            <Input type='number' min='0' step='any' className='mt-1' value={values[key] ?? ''} onChange={(event) => onValueChange(key, event.target.value)} />
          </label>
        ))}
      </div>
    </div>
  )
}

/** Render simulation history and the new simulation and results dialogs.
 *
 * Returns:
 *   The simulations page.
 */
export default function SimulationsPage() {
  const [open, setOpen] = useState(false)
  const [step, setStep] = useState<1 | 2>(1)
  const [draftStrategy, setDraftStrategy] = useState<Strategy | null>(null)
  const [timeframe, setTimeframe] = useState<'intraday' | 'daily'>('intraday')
  const [strategy, setStrategy] = useState<Strategy | null>(null)
  const [symbols, setSymbols] = useState('NVDA')
  const [availableSymbols, setAvailableSymbols] = useState<string[]>([])
  const [simulationName, setSimulationName] = useState('')
  const [dataSource, setDataSource] = useState<'parquet' | 'alpaca'>('parquet')
  const [marketDataArchiveAvailable, setMarketDataArchiveAvailable] = useState<boolean | null>(null)
  const [startDate, setStartDate] = useState('2026-06-08')
  const [endDate, setEndDate] = useState('2026-07-07')
  const [initialCash, setInitialCash] = useState('100000')
  const [quantity, setQuantity] = useState('1')
  const [commission, setCommission] = useState('0')
  const [slippageBps, setSlippageBps] = useState('0')
  const [benchmarkSymbol, setBenchmarkSymbol] = useState('VOO')
  const [validationMethod, setValidationMethod] = useState<'holdout' | 'walk_forward'>('holdout')
  const [testFraction, setTestFraction] = useState('0.3')
  const [walkForwardTrainFraction, setWalkForwardTrainFraction] = useState('0.5')
  const [walkForwardTestWindow, setWalkForwardTestWindow] = useState('20')
  const [walkForwardStepSize, setWalkForwardStepSize] = useState('20')
  const [optimize, setOptimize] = useState(false)
  const [optimizationObjective, setOptimizationObjective] = useState<'sharpe_ratio' | 'total_return' | 'profit_factor'>('sharpe_ratio')
  const [optimizationMinTrades, setOptimizationMinTrades] = useState('1')
  const [optimizationMaxDrawdown, setOptimizationMaxDrawdown] = useState('')
  const [fastPeriods, setFastPeriods] = useState(['3', '5', '8', '10', '15'])
  const [slowPeriods, setSlowPeriods] = useState(['20', '30', '50', '75', '100'])
  const [strategyParameters, setStrategyParameters] = useState<Record<string, string>>({ ...numericParameterDefaults['rsi-reversion'] })
  const [simulation, setSimulation] = useState<SimulationRun | null>(null)
  const [simulationLoading, setSimulationLoading] = useState(false)
  const [simulationHistory, setSimulationHistory] = useState<SimulationSummary[]>([])
  const [expandedResults, setExpandedResults] = useState<Set<string>>(new Set())
  const [variationExplanations, setVariationExplanations] = useState<Record<string, { explanation?: string; provider?: string; model?: string; loading?: boolean; error?: string }>>({})
  const [resultsDialogOpen, setResultsDialogOpen] = useState(false)
  const [resultsDialogFullscreen, setResultsDialogFullscreen] = useState(false)
  const [deleteRequest, setDeleteRequest] = useState<{ id: string; name: string } | null>(null)
  const [chartDayOffsets, setChartDayOffsets] = useState<Record<string, number>>({})
  const [tradePages, setTradePages] = useState<Record<string, number>>({})
  const [running, setRunning] = useState(false)
  const [error, setError] = useState('')
  const [restoring, setRestoring] = useState(true)
  const [historyLoading, setHistoryLoading] = useState(false)
  const [hasMoreHistory, setHasMoreHistory] = useState(false)
  const [historyOffset, setHistoryOffset] = useState(0)
  const [historyError, setHistoryError] = useState('')
  const [pollingJobId, setPollingJobId] = useState<string | null>(null)
  const [currentTime, setCurrentTime] = useState(() => Date.now())

  useEffect(() => {
    api.credentials()
      .then((status) => setMarketDataArchiveAvailable(status.market_data_archive_available))
      .catch(() => setMarketDataArchiveAvailable(null))
  }, [])

  useEffect(() => {
    if (!simulation?.id) return
    api.simulationReviews(simulation.id).then((reviews) => {
      setVariationExplanations((current) => ({
        ...current,
        ...Object.fromEntries(reviews.map((review) => [review.variation_key, { explanation: review.review_markdown, provider: review.provider, model: review.model }])),
      }))
    }).catch(() => undefined)
  }, [simulation?.id])

  const hoverFrame = useRef<number | null>(null)
  const dateRangeWarning = !startDate || !endDate || new Date(`${endDate}T00:00:00`).getTime() - new Date(`${startDate}T00:00:00`).getTime() > 30 * 24 * 60 * 60 * 1000
  const periodsValid = draftStrategy?.[0] !== 'ema-trend' && draftStrategy?.[0] !== 'sma-crossover' || fastPeriods.every((fast) => slowPeriods.every((slow) => Number(slow) > Number(fast)))
  const allowsMultipleSymbols = draftStrategy?.[0] === 'pairs-spread'
  const strategyImplemented = draftStrategy?.[0] !== 'ml-extension'

  useEffect(() => {
    if (!simulationHistory.some((item) => item.status === 'QUEUED' || item.status === 'RUNNING' || item.status === 'running')) return
    const timer = window.setInterval(() => setCurrentTime(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [simulationHistory])

  useEffect(() => {
    let active = true
    async function restoreSimulationHistory() {
      try {
        const saved = await api.simulations()
        if (active) {
          const normalized = saved.map((item) => (item.status === 'QUEUED' || item.status === 'RUNNING' ? { ...item, job_id: item.job_id ?? item.id } : item))
          setSimulationHistory(normalized)
          setHistoryOffset(saved.length)
          setHasMoreHistory(saved.length === 50)
          const activeJob = normalized.find((item) => item.job_id && (item.status === 'QUEUED' || item.status === 'RUNNING'))
          if (activeJob?.job_id) setPollingJobId(activeJob.job_id)
        }
      } catch {
        // Saved results are optional; the page remains usable for a new run.
      } finally {
        if (active) setRestoring(false)
      }
    }
    void restoreSimulationHistory()
    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    if (!pollingJobId) return
    let active = true
    let timer: number | undefined
    const poll = async () => {
      try {
        const job = await api.simulationJob(pollingJobId)
        if (!active) return
        setSimulationHistory((current) =>
          current.map((item) =>
            item.job_id === pollingJobId
              ? {
                  ...item,
                  status: job.status,
                  progress: job.progress,
                  error: job.error,
                  started_at: job.started_at,
                  finished_at: job.finished_at,
                  ...(job.simulation_id ? { id: job.simulation_id } : {}),
                }
              : item,
          ),
        )
        if (job.status === 'SUCCEEDED' && job.result) {
          setSimulation(job.result as SimulationRun)
          setSimulationHistory((current) =>
            current.map((item) =>
              item.job_id === pollingJobId
                ? {
                    ...item,
                    id: job.result?.id ?? item.id,
                    status: 'SUCCEEDED',
                    progress: { percent: 100, stage: 'Complete' },
                    started_at: job.started_at ?? job.result?.started_at ?? item.started_at,
                    finished_at: job.finished_at ?? job.result?.finished_at ?? item.finished_at,
                  }
                : item,
            ),
          )
          setPollingJobId(null)
          return
        }
        if (job.status === 'FAILED') {
          setError(job.error ?? 'The simulation failed. Review the configuration and try again.')
          setPollingJobId(null)
          return
        }
        timer = window.setTimeout(() => void poll(), 1500)
      } catch (cause) {
        if (!active) return
        setError(cause instanceof Error ? cause.message : 'Unable to read simulation progress')
        timer = window.setTimeout(() => void poll(), 3000)
      }
    }
    void poll()
    return () => {
      active = false
      if (timer) window.clearTimeout(timer)
    }
  }, [pollingJobId])

  async function loadMoreHistory() {
    if (historyLoading) return
    setHistoryLoading(true)
    setHistoryError('')
    try {
      const saved = await api.simulations(historyOffset)
      setSimulationHistory((current) => {
        const existing = new Set(current.map((item) => item.id))
        return [...current, ...saved.filter((item) => !existing.has(item.id))]
      })
      setHistoryOffset((current) => current + saved.length)
      setHasMoreHistory(saved.length === 50)
    } catch (cause) {
      setHistoryError(cause instanceof Error ? cause.message : 'Unable to load more simulations')
    } finally {
      setHistoryLoading(false)
    }
  }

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
    setError('')
    setOpen(true)
  }

  /** Select a strategy and reset its scalar parameter defaults.
   *
   * Args:
   *   item: Strategy selected in the catalog.
   *
   * Returns:
   *   Nothing; updates the configuration dialog state.
   */
  function choose(item: Strategy) {
    setDraftStrategy(item)
    setStrategyParameters({ ...(numericParameterDefaults[item[0]] ?? {}) })
    setOptimize(false)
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

  async function explainVariation(resultKey: string, item: SimulationVariation) {
    /** Generate and persist the latest AI review for one variation.

     * Args:
     *   resultKey: Stable variation key used to replace its saved review.
     *   item: Simulation variation sent to the explanation service.
     *
     * Returns:
     *   A promise that resolves after the generated review is saved.
     */
    setVariationExplanations((current) => ({ ...current, [resultKey]: { loading: true } }))
    try {
      const result = await api.explainSimulation({
        strategy_id: simulation?.strategy_id ?? 'simulation',
        parameters: item.parameters ?? {},
        metrics: item.metrics,
        training_metrics: item.training_metrics,
      })
      if (simulation?.id) {
        await api.saveSimulationReview(simulation.id, {
          variation_key: resultKey,
          review_markdown: result.explanation,
          provider: result.provider,
          model: result.model,
        })
      }
      setVariationExplanations((current) => ({ ...current, [resultKey]: { explanation: result.explanation, provider: result.provider, model: result.model } }))
    } catch (requestError) {
      setVariationExplanations((current) => ({ ...current, [resultKey]: { error: requestError instanceof Error ? requestError.message : 'Unable to explain this variation' } }))
    }
  }

  /** Load a saved simulation and open its results dialog while variations are fetched.
   *
   * Args:
   *   simulationId: Identifier of the saved simulation to load.
   *
   * Returns:
   *   A promise that resolves after the simulation load finishes.
   */
  async function selectSimulation(simulationId: string) {
    setError('')
    setSimulation(null)
    setSimulationLoading(true)
    setExpandedResults(new Set())
    setResultsDialogOpen(true)
    try {
      setSimulation((await api.simulation(simulationId)) as SimulationRun)
    } catch (cause) {
      setResultsDialogOpen(false)
      setError(cause instanceof Error ? cause.message : 'Unable to load simulation')
    } finally {
      setSimulationLoading(false)
    }
  }

  async function deleteSimulation(simulationId: string) {
    try {
      await api.deleteSimulation(simulationId)
      setSimulationHistory((current) => current.filter((item) => item.id !== simulationId))
      if (simulation?.id === simulationId) {
        setSimulation(null)
        setResultsDialogOpen(false)
      }
      setDeleteRequest(null)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to delete simulation')
    }
  }

  /** Submit the current strategy configuration and add its pending history row.
   *
   * Returns:
   *   Nothing; the request updates history and results asynchronously.
   */
  async function runSimulation() {
    if (!draftStrategy) return
    const pendingId = `pending-${Date.now()}`
    const requestStrategy = draftStrategy
    const requestName = simulationName.trim() || 'New simulation'
    const requestSymbols = symbols
      .split(/[\s,]+/)
      .filter(Boolean)
      .slice(0, allowsMultipleSymbols ? 10 : 1)
    const parameters =
      requestStrategy[0] === 'ema-trend'
        ? { fast_periods: fastPeriods.map(Number), slow_periods: slowPeriods.map(Number) }
        : requestStrategy[0] === 'sma-crossover'
          ? { fast_period: fastPeriods.map(Number), slow_period: slowPeriods.map(Number) }
          : Object.fromEntries(Object.entries(strategyParameters).map(([key, value]) => [key, Number(value)]))
    const pendingRun: SimulationSummary = {
      id: pendingId,
      name: requestName,
      strategy_id: requestStrategy[0],
      created_at: new Date().toISOString(),
      dataset_path: '',
      configuration_count: requestStrategy[0] === 'ema-trend' || requestStrategy[0] === 'sma-crossover' ? fastPeriods.length * slowPeriods.length : 1,
      start_date: startDate || null,
      end_date: endDate || null,
      status: 'QUEUED',
      progress: { percent: 0, stage: 'Queued' },
    }

    setSimulationHistory((current) => [pendingRun, ...current])
    setOpen(false)
    setError('')
    setRunning(true)

    try {
      const result = await api.runSimulation({
        strategy_id: requestStrategy[0],
        data_source: dataSource,
        timeframe,
        ...(simulationName.trim() ? { name: simulationName.trim() } : {}),
        symbols: requestSymbols,
        parameters,
        initial_cash: initialCash,
        quantity,
        commission,
        slippage_bps: slippageBps,
        validation_mode: validationMethod,
        liquidate_at_end: true,
        benchmark_symbol: benchmarkSymbol.trim() || null,
        costs: { commission, slippage_bps: slippageBps, assumptions: 'Commission is charged per order; slippage is applied in basis points.' },
        validation:
          validationMethod === 'walk_forward'
            ? {
                method: validationMethod,
                test_fraction: Number(testFraction),
                train_fraction: Number(walkForwardTrainFraction),
                test_window: Number(walkForwardTestWindow),
                step_size: Number(walkForwardStepSize),
              }
            : { method: validationMethod, test_fraction: Number(testFraction) },
        optimize,
        optimization_objective: optimizationObjective,
        optimization_min_trades: Number(optimizationMinTrades),
        optimization_max_drawdown: optimizationMaxDrawdown ? `-${Number(optimizationMaxDrawdown.replace('-', '')) / 100}` : null,
        ...(startDate ? { start_date: startDate } : {}),
        ...(endDate ? { end_date: endDate } : {}),
      })
      if ('job_id' in result) {
        setSimulationHistory((current) =>
          current.map((item) => (item.id === pendingId ? { ...item, job_id: result.job_id, status: result.status, progress: result.progress } : item)),
        )
        setPollingJobId(result.job_id)
      } else {
        setStrategy(requestStrategy)
        setSimulation(result as SimulationRun)
        setSimulationHistory((current) => [
          {
            id: result.id,
            name: result.name,
            strategy_id: result.strategy_id,
            created_at: new Date().toISOString(),
            dataset_path: '',
            configuration_count: result.results.length,
            status: 'SUCCEEDED',
            start_date: startDate || null,
            end_date: endDate || null,
          },
          ...current.filter((item) => item.id !== pendingId && item.id !== result.id),
        ])
        setSimulationName((result as SimulationRun).name)
      }
    } catch (cause) {
      setSimulationHistory((current) => current.map((item) => (item.id === pendingId ? { ...item, status: 'failed' } : item)))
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
          title='Simulation Studio'
          description='Design experiments, compare performance, and validate strategies.'
          actions={
            <Button onClick={startNewSimulation}>
              <FlaskConical /> New simulation
            </Button>
          }
        />

        <div>
          <Card>
            <CardHeader>
              <SectionHeading eyebrow='SIMULATION HISTORY' title='All experiments' />
            </CardHeader>
            <CardContent>
              {error && (
                <div role='alert' className='mb-3 rounded-md border border-[#f07f7f66] bg-[#2a1518] p-3 text-xs text-[#ffb5b5]'>
                  {error}
                </div>
              )}
              {restoring ? (
                <PageSkeleton variant='simulations' />
              ) : simulationHistory.length ? (
                <div className='space-y-2'>
                  {simulationHistory.map((item) => {
                    const isRunning = item.status === 'running' || item.status === 'QUEUED' || item.status === 'RUNNING'
                    const isFailed = item.status === 'failed' || item.status === 'FAILED'
                    const isSucceeded = !isRunning && !isFailed
                    return (
                      <div
                        key={item.id}
                        className='group grid gap-3 rounded-lg border border-[#1d2a38] bg-[#0b131d] p-3.5 text-xs transition-colors hover:border-[#38d6c788] hover:bg-[#102421] sm:grid-cols-[minmax(0,1fr)_auto] sm:items-start'
                      >
                        <div className='min-w-0'>
                          <div className='flex min-w-0 items-center gap-2'>
                            <strong className='truncate text-sm text-white'>{item.name}</strong>
                            <span className={`shrink-0 rounded-full border px-2 py-0.5 text-[10px] font-medium uppercase tracking-wide ${isRunning ? 'border-[#f2d28c66] bg-[#2a2415] text-[#f2d28c]' : isFailed ? 'border-[#f07f7f66] bg-[#2a1518] text-[#ffb5b5]' : 'border-[#38d6c766] bg-[#102a28] text-[#7ff3e7]'}`}>
                              {isRunning ? 'In progress' : isFailed ? 'Failed' : 'Complete'}
                            </span>
                            <ClickTooltip asChild aria-label={`Delete ${item.name}`} content='Delete simulation'><Button
                              type='button'
                              variant='ghost'
                              size='icon'
                              className='size-7 shrink-0 text-[#f2a6a6] opacity-0 transition-opacity group-hover:opacity-100 focus-visible:opacity-100 hover:text-[#ffb5b5]'
                              aria-label={`Delete ${item.name}`}
                              onClick={() => setDeleteRequest({ id: item.id, name: item.name })}
                            >
                              <Trash2 />
                            </Button></ClickTooltip>
                          </div>
                          <div className='mt-2 text-[#7f91a5]'>
                            {!isRunning && (isFailed ? (
                              <span className='text-[#ffb5b5]'>Simulation failed{item.error ? `: ${item.error}` : '. Review the configuration and try again.'}</span>
                            ) : (
                              <div className='flex flex-wrap gap-2'>
                                <span className='rounded-md border border-[#294052] bg-[#101c28] px-2 py-1'>{item.configuration_count} configurations</span>
                                <span className='rounded-md border border-[#294052] bg-[#101c28] px-2 py-1'>
                                  {item.start_date || item.end_date ? `${item.start_date ?? 'Beginning'} – ${item.end_date ?? 'Latest'}` : 'Date range unavailable'} · {simulationDuration(item.start_date, item.end_date)} market data
                                </span>
                              </div>
                            ))}
                            <div className='mt-2 flex items-center gap-2 text-xs'>
                              <span className='text-[#607489]'>Strategy</span>
                              <span className='text-[#d7e2ec]'>·</span>
                              <span className='font-medium text-[#7ff3e7]'>
                                {strategyLabels[item.strategy_id] ?? item.strategy_id}
                              </span>
                            </div>
                          </div>
                        </div>
                        {isRunning && (
                          <div className='text-[#f2d28c] sm:col-span-2 sm:row-start-2'>
                            <span className='block'>{item.progress?.stage ?? 'Simulation in progress'}</span>
                            <span className='mt-2 flex w-full items-center gap-3'>
                              <span
                                className='block h-1.5 min-w-0 flex-1 overflow-hidden rounded-full bg-[#1d2a38]'
                                aria-label={`Simulation progress ${Math.round(item.progress?.percent ?? 0)} percent`}
                              >
                                <span
                                  className='block h-full rounded-full bg-[#38d6c7] transition-[width]'
                                  style={{ width: `${Math.min(100, Math.max(0, item.progress?.percent ?? 0))}%` }}
                                />
                              </span>
                              <span className='shrink-0 tabular-nums text-[#dffffc]'>{Math.round(item.progress?.percent ?? 0)}% · {simulationRuntime(item.started_at, item.finished_at, currentTime, true)}</span>
                            </span>
                          </div>
                        )}
                        <div className='flex items-center justify-between gap-3 sm:col-start-2 sm:row-start-1 sm:flex-col sm:items-end'>
                          <div className='flex flex-wrap items-start justify-end gap-3 text-xs text-[#7f91a5]'>
                            <div className='text-right'>
                              <div className='text-xs uppercase tracking-wide text-[#607489]'>Created</div>
                              <div className='text-white'>{new Date(item.created_at).toLocaleString()}</div>
                            </div>
                            {!isRunning && (
                              <>
                                <div className='text-right'>
                                  <div className='text-xs uppercase tracking-wide text-[#607489]'>Completed</div>
                                  <div className='text-white'>{item.finished_at ? new Date(item.finished_at).toLocaleString() : 'Unavailable'}</div>
                                </div>
                                <div className='text-right'>
                                  <div className='text-xs uppercase tracking-wide text-[#607489]'>Duration</div>
                                  <div className='tabular-nums text-[#dffffc]'>
                                    {simulationRuntime(item.started_at, item.finished_at)}
                                  </div>
                                </div>
                              </>
                            )}
                          </div>
                          <div className='flex shrink-0 items-center gap-1'>
                          {!isRunning && (
                            !isFailed && (
                              <Button type='button' variant='secondary' size='sm' onClick={() => void selectSimulation(item.id)}>
                                View results
                              </Button>
                            )
                          )}
                          </div>
                        </div>
                      </div>
                    )
                  })}
                  {hasMoreHistory && (
                    <Button type='button' variant='secondary' disabled={historyLoading} onClick={() => void loadMoreHistory()}>
                      {historyLoading ? 'Loading…' : 'Load older simulations'}
                    </Button>
                  )}
                  {historyError && (
                    <p role='alert' className='text-xs text-[#ffb5b5]'>
                      {historyError}
                    </p>
                  )}
                </div>
              ) : (
                <div className='text-xs text-[#7f91a5]'>No simulations yet. Run an experiment to create your history.</div>
              )}
            </CardContent>
          </Card>
          <Dialog open={resultsDialogOpen} onOpenChange={setResultsDialogOpen}>
            <DialogContent
              className={
                resultsDialogFullscreen
                  ? 'h-[calc(100vh-1rem)] max-h-[calc(100vh-1rem)] w-[calc(100vw-1rem)] max-w-none rounded-lg'
                  : 'h-[90vh] max-h-[90vh] w-[96vw] max-w-[1500px]'
              }
            >
              <DialogHeader className='pr-20'>
                <div className='absolute right-12 top-4 flex gap-1'>
                  <ClickTooltip asChild clickOnly aria-label={resultsDialogFullscreen ? 'Exit full screen' : 'Full screen'} content={resultsDialogFullscreen ? 'Exit full screen' : 'Full screen'}><Button
                    type='button'
                    variant='ghost'
                    size='icon'
                    className='size-7'
                    aria-label={resultsDialogFullscreen ? 'Exit full screen' : 'Full screen'}
                    onClick={() => setResultsDialogFullscreen((value) => !value)}
                  >
                    {resultsDialogFullscreen ? <Minimize2 /> : <Expand />}
                  </Button></ClickTooltip>
                </div>
                <DialogTitle>{simulation ? simulation.name : 'Loading simulation results'}</DialogTitle>
                <DialogDescription>
                  {simulation ? (strategyLabels[simulation.strategy_id] ?? simulation.strategy_id) : 'Loading all strategy variations…'}{simulation ? ` · Runtime ${simulationRuntime(simulation.started_at, simulation.finished_at)} · ${simulationDuration(simulation.start_date, simulation.end_date)} of market data · Performance comparison and generated buy / sell activity.` : ''}
                </DialogDescription>
              </DialogHeader>
              {simulationLoading ? (
                <div role='status' aria-label='Loading simulation variations' className='space-y-3 overflow-auto pr-1'>
                  <span className='sr-only'>Loading simulation variations…</span>
                  {Array.from({ length: 4 }, (_, index) => (
                    <div key={index} className='rounded-lg border border-[#1d2a38] p-4'>
                      <div className='flex items-center justify-between gap-4'>
                        <div className='space-y-2'>
                          <Skeleton className='h-5 w-48 max-w-full' />
                          <Skeleton className='h-3 w-72 max-w-full' />
                        </div>
                        <Skeleton className='h-8 w-24 rounded-md' />
                      </div>
                      <div className='mt-4 grid gap-3 sm:grid-cols-4'>
                        {Array.from({ length: 4 }, (_, metricIndex) => <Skeleton key={metricIndex} className='h-12 rounded-md' />)}
                      </div>
                    </div>
                  ))}
                </div>
              ) : simulation ? (
                <div className='w-full min-w-0 space-y-3'>
                  {simulation.results.map((item) => {
                    const resultKey = `${item.fast_period}-${item.slow_period}`
                    const expanded = expandedResults.has(resultKey)
                    const validTrades = (item.activity_trades ?? item.trades)
                      .map((trade, index) => ({ trade, index, timestamp: new Date(trade.timestamp).getTime(), price: Number(trade.price) }))
                      .filter(({ timestamp, price }) => Number.isFinite(timestamp) && Number.isFinite(price))
                      .sort((left, right) => left.timestamp - right.timestamp)
                    const validBenchmark = (item.benchmark_curve ?? [])
                      .map((point) => ({ timestamp: new Date(point.timestamp).getTime(), price: Number(point.price) }))
                      .filter(({ timestamp, price }) => Number.isFinite(timestamp) && Number.isFinite(price))
                      .sort((left, right) => left.timestamp - right.timestamp)
                    const tradePrices = validTrades.map(({ price }) => price)
                    const minTradePrice = Math.min(...tradePrices)
                    const maxTradePrice = Math.max(...tradePrices)
                    const tradePriceRange = Math.max(maxTradePrice - minTradePrice, 1)
                    const dayMilliseconds = 24 * 60 * 60 * 1000
                    const requestedStart = simulation.start_date ? new Date(`${simulation.start_date}T00:00:00Z`).getTime() : undefined
                    const requestedEnd = simulation.end_date ? new Date(`${simulation.end_date}T00:00:00Z`).getTime() : undefined
                    const firstTradeDay = Math.floor((requestedStart ?? validTrades[0]?.timestamp ?? 0) / dayMilliseconds) * dayMilliseconds
                    const lastTradeDay = Math.floor((requestedEnd ?? validTrades[validTrades.length - 1]?.timestamp ?? 0) / dayMilliseconds) * dayMilliseconds
                    const chartDays: number[] = []
                    for (let day = firstTradeDay; day <= lastTradeDay; day += dayMilliseconds) {
                      const weekday = new Date(day).getUTCDay()
                      if (weekday !== 0 && weekday !== 6) chartDays.push(day)
                    }
                    const chartWindowDays = 1
                    const maxChartDayOffset = Math.max(0, chartDays.length - chartWindowDays)
                    const chartDayOffset = Math.min(chartDayOffsets[resultKey] ?? maxChartDayOffset, maxChartDayOffset)
                    const chartWindowStart = chartDays[chartDayOffset] ?? firstTradeDay
                    const chartWindowEnd = chartWindowStart + chartWindowDays * dayMilliseconds
                    const chartTrades = validTrades.filter(({ timestamp }) => timestamp >= chartWindowStart && timestamp < chartWindowEnd)
                    const chartBenchmark = validBenchmark.filter(({ timestamp }) => timestamp >= chartWindowStart && timestamp < chartWindowEnd)
                    const tableTrades = validTrades
                    const tradesPerPage = 10
                    const tradePageCount = Math.max(1, Math.ceil(tableTrades.length / tradesPerPage))
                    const tradePage = Math.min(tradePages[resultKey] ?? 0, tradePageCount - 1)
                    const firstVisiblePage = Math.max(0, Math.min(tradePage - 2, tradePageCount - 5))
                    const pageNumbers = Array.from({ length: Math.min(5, tradePageCount) }, (_, index) => firstVisiblePage + index)
                    const visibleTrades = tableTrades.slice(tradePage * tradesPerPage, (tradePage + 1) * tradesPerPage)
                    const firstTradePrice = chartTrades[0]?.price ?? 0
                    const firstBenchmarkPrice = chartBenchmark[0]?.price ?? 0
                    const indexedTradePrices = chartTrades.map(({ price }) => (firstTradePrice ? (price / firstTradePrice) * 100 : 100))
                    const indexedBenchmarkPrices = chartBenchmark.map(({ price }) => (firstBenchmarkPrice ? (price / firstBenchmarkPrice) * 100 : 100))
                    const chartPrices = [...indexedTradePrices, ...indexedBenchmarkPrices]
                    const chartMinPrice = chartPrices.length ? Math.min(...chartPrices) : 99
                    const chartMaxPrice = chartPrices.length ? Math.max(...chartPrices) : 101
                    const chartPriceRange = Math.max(chartMaxPrice - chartMinPrice, 0.2)
                    const chartY = (price: number) => 310 - ((price - chartMinPrice) / chartPriceRange) * 260
                    const plotLeft = 48
                    const plotRight = 1192
                    const plotWidth = plotRight - plotLeft
                    return (
                      <div key={resultKey} className='w-full min-w-0 rounded-md border border-[#1d2a38] bg-[#0b131d] p-3 text-xs'>
                        <div className='flex items-center justify-between gap-3'>
                          <span>
                            <strong className='text-white'>
                              {item.fast_period ?? String(item.parameters?.fast_period ?? item.parameters?.period ?? 'configuration')}/
                              {item.slow_period ?? String(item.parameters?.slow_period ?? '')}
                            </strong>
                            <span className='ml-2 text-[#7f91a5]'>short / long {simulation.strategy_id === 'sma-crossover' ? 'SMA' : 'EMA'}</span>
                          </span>
                          <div className='flex items-center gap-2'>
                            {item.training_metrics ? (
                              <span className='flex items-center gap-1 text-[#7f91a5]'>
                                <InfoLabel label='Train Sharpe' description='Risk-adjusted performance on the historical training partition used to explore strategy parameters.' />
                                {formatSimulationMetric('sharpe_ratio', item.training_metrics.sharpe_ratio)}
                              </span>
                            ) : null}
                            <span className='flex items-center gap-1 border-l border-[#294052] pl-2 text-[#38d6c7]'>
                              <InfoLabel label='Test Sharpe' description='Risk-adjusted performance on later held-out data, used to assess how the strategy generalizes.' />
                              {formatSimulationMetric('sharpe_ratio', item.metrics.sharpe_ratio)}
                            </span>
                            <Button
                              type='button'
                              variant='secondary'
                              size='sm'
                              className='ml-2 h-7 px-2 text-[11px]'
                              disabled={variationExplanations[resultKey]?.loading}
                              onClick={() => explainVariation(resultKey, item)}
                            >
                              {variationExplanations[resultKey]?.loading ? 'Explaining…' : 'Explain with AI'}
                            </Button>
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
                            {variationExplanations[resultKey]?.error && <p className='mb-3 text-[11px] text-[#ffb5b5]'>{variationExplanations[resultKey]?.error}</p>}
                            {variationExplanations[resultKey]?.loading && (
                              <div className='mt-3 mb-3 rounded-md border border-[#294052] bg-[#101c28] p-3 text-sm text-[#b9c8d5]'>
                                <div className='flex items-center gap-2 font-semibold text-white'>
                                  <LoaderCircle className='size-4 animate-spin text-[#38d6c7]' />
                                  AI Strategy Review
                                </div>
                                <p className='mt-2 text-[11px] text-[#7f91a5]'>Analyzing this variation’s parameters and train/test performance…</p>
                              </div>
                            )}
                            {variationExplanations[resultKey]?.explanation && (
                              <details open className='research-markdown mt-3 mb-3 rounded-md border border-[#294052] bg-[#101c28] p-3 text-sm text-[#b9c8d5]'>
                                <summary className='flex list-none cursor-pointer items-center justify-between text-sm font-semibold text-white'>
                                  AI Strategy Review
                                  <span className='flex items-center gap-2'>
                                    <button type='button' className='inline-flex size-7 items-center justify-center rounded text-[#7f91a5] hover:bg-[#162733] hover:text-white' aria-label='Expand or collapse AI Strategy Review' onClick={(event) => { event.preventDefault(); const details = event.currentTarget.closest('details'); if (details) details.open = !details.open }}>
                                      <ChevronDown className='size-4' />
                                    </button>
                                  </span>
                                </summary>
                                <ReactMarkdown
                                  remarkPlugins={[remarkGfm]}
                                  components={{
                                    p: ({ children }) => {
                                      const text = String(children)
                                      const verdict = text.match(/Final verdict\s*:\s*(Good candidate|Needs caution|Not convincing)/i)?.[1]?.toLowerCase()
                                      const color = verdict === 'good candidate' ? 'text-[#75e6a5]' : verdict === 'needs caution' ? 'text-[#f2d28c]' : verdict === 'not convincing' ? 'text-[#ff9f9f]' : undefined
                                      return <p className={color ? `font-semibold ${color}` : undefined}>{children}</p>
                                    },
                                  }}
                                >
                                  {variationExplanations[resultKey]?.explanation}
                                </ReactMarkdown>
                              </details>
                            )}
                            <details className='mt-3 mb-3 rounded-md border border-[#294052] bg-[#101c28] p-3 text-[11px] text-[#b9c8d5]'>
                              <summary className='flex list-none cursor-pointer items-center justify-between text-sm font-semibold text-white'>
                                <InfoLabel label='Train vs held-out test' description='The held-out partition is untouched during selection; compare it with training to spot overfitting.' />
                                <button type='button' className='inline-flex size-7 items-center justify-center rounded text-[#7f91a5] hover:bg-[#162733] hover:text-white' aria-label='Expand or collapse train versus held-out test' onClick={(event) => { event.preventDefault(); const details = event.currentTarget.closest('details'); if (details) details.open = !details.open }}>
                                  <ChevronDown className='size-4' />
                                </button>
                              </summary>
                              <div className='grid gap-2 sm:grid-cols-3'>
                                <span>
                                  <InfoLabel label='Train Sharpe' description='Risk-adjusted performance on the historical training partition used to explore strategy parameters.' />{' '}
                                  <strong className='text-white'>{item.training_metrics?.sharpe_ratio ? formatSimulationMetric('sharpe_ratio', item.training_metrics.sharpe_ratio) : '—'}</strong>
                                </span>
                                <span className='border-l border-[#294052] pl-2'>
                                  <InfoLabel label='Test Sharpe' description='Risk-adjusted performance on later held-out data, used to assess how the strategy generalizes.' />{' '}
                                  <strong className='text-white'>{item.metrics.sharpe_ratio ? formatSimulationMetric('sharpe_ratio', item.metrics.sharpe_ratio) : '—'}</strong>
                                </span>
                                <span className='border-l border-[#294052] pl-2'>
                                  Test return{' '}
                                  <strong className='text-white'>{item.metrics.total_return ? `${(Number(item.metrics.total_return) * 100).toFixed(2)}%` : '—'}</strong>
                                </span>
                              </div>
                            </details>
                            <details className='mt-3 rounded-md border border-[#294052] bg-[#101c28] p-3'>
                              <summary className='flex list-none cursor-pointer items-center justify-between text-sm font-semibold text-white'>
                                Statistics
                                <button type='button' className='inline-flex size-7 items-center justify-center rounded text-[#7f91a5] hover:bg-[#162733] hover:text-white' aria-label='Expand or collapse statistics' onClick={(event) => { event.preventDefault(); const details = event.currentTarget.closest('details'); if (details) details.open = !details.open }}>
                                  <ChevronDown className='size-4' />
                                </button>
                              </summary>
                              <div className='grid grid-cols-2 gap-2 text-[#b9c8d5] sm:grid-cols-3'>
                              <span>
                                <InfoLabel label='Total return' description='The net percentage gain or loss from the starting equity to the ending equity over this held-out test period, after the configured trading costs.' />{' '}
                                <strong className='ml-1 rounded bg-[#162733] px-1.5 py-0.5 text-white'>{formatSimulationMetric('total_return', item.metrics.total_return)}</strong>
                              </span>
                              <span>
                                <InfoLabel label='Annualized' description='The held-out return converted to an equivalent yearly rate so results over different time spans can be compared. It is an estimate, not a guarantee of future performance.' />{' '}
                                <strong className='ml-1 rounded bg-[#162733] px-1.5 py-0.5 text-white'>{formatSimulationMetric('annualized_return', item.metrics.annualized_return)}</strong>
                              </span>
                              <span>
                                <InfoLabel label='Max drawdown' description='The largest percentage decline from an equity peak to a later trough during the held-out test period. It describes historical downside, not a loss limit.' />{' '}
                                <strong className='ml-1 rounded bg-[#162733] px-1.5 py-0.5 text-white'>{formatSimulationMetric('max_drawdown', item.metrics.max_drawdown)}</strong>
                              </span>
                              <span>
                                <InfoLabel label='Win rate' description='The percentage of completed round trips with positive net P&L. It does not show how large winning or losing trades were.' />{' '}
                                <strong className='ml-1 rounded bg-[#162733] px-1.5 py-0.5 text-white'>{formatSimulationMetric('win_rate', item.metrics.win_rate)}</strong>
                              </span>
                              <span>
                                <InfoLabel label='Trades' description='The total number of completed round trips generated by this configuration. The activity table lists individual buy and sell execution rows, so it may contain more rows than this count.' />{' '}
                                <strong className='ml-1 rounded bg-[#162733] px-1.5 py-0.5 text-white'>{formatSimulationMetric('trade_count', item.metrics.trade_count)}</strong>
                              </span>
                              {Object.entries(item.risk_metrics ?? {}).map(([key, value]) => (
                                <span key={`risk-${key}`}>
                                  <InfoLabel label={key.replaceAll('_', ' ')} description='A server-calculated risk statistic for this configuration, based on the held-out simulation results and the configured risk assumptions.' />{' '}
                                  <strong className='ml-1 rounded bg-[#162733] px-1.5 py-0.5 text-white'>{formatSimulationMetric(key, value)}</strong>
                                </span>
                              ))}
                              {Object.entries(item.comparison ?? item.benchmark_metrics ?? {}).map(([key, value]) => (
                                <span key={`comparison-${key}`}>
                                  <InfoLabel label={`Benchmark ${key.replaceAll('_', ' ')}`} description='The corresponding performance statistic for the selected benchmark over the same held-out window, provided for comparison with this strategy.' />{' '}
                                  <strong className='ml-1 rounded bg-[#162733] px-1.5 py-0.5 text-white'>{formatSimulationMetric(key, value)}</strong>
                                </span>
                              ))}
                              </div>
                            </details>
                            <details className='mt-3 rounded-md border border-[#294052] bg-[#101c28] p-3'>
                              <summary className='flex list-none cursor-pointer items-center justify-between text-sm font-semibold text-[#b9c8d5]'>
                                <InfoLabel label='Buy / sell activity' description='Individual simulated execution rows generated by this configuration. A completed round trip can produce multiple rows, so this activity count may differ from the Trades statistic above.' />
                                <button type='button' className='inline-flex size-7 items-center justify-center rounded text-[#7f91a5] hover:bg-[#162733] hover:text-white' aria-label='Expand or collapse buy and sell activity' onClick={(event) => { event.preventDefault(); const details = event.currentTarget.closest('details'); if (details) details.open = !details.open }}>
                                  <ChevronDown className='size-4' />
                                </button>
                              </summary>
                              {item.trades.length ? (
                                <div className='space-y-4'>
                                  <div className='w-full min-w-0 rounded-md border border-[#1d2a38] bg-[#081019] p-3'>
                                    <div className='mb-3 flex items-center justify-between text-[11px] text-[#7f91a5]'>
                                      <span className='flex items-center gap-1'>
                                        <span>Indexed price movement (start = 100)</span>
                                        <ClickTooltip
                                          clickOnly
                                          aria-label='About indexed benchmark comparison'
                                          content='The benchmark is a comparison baseline, not an equivalent asset. Each line is rebased to 100 so assets with different prices can be compared by relative movement. Use the metrics above to compare strategy performance; hover a trade for its actual execution price.'
                                          triggerClassName='size-4 items-center justify-center rounded-full text-[#7f91a5] transition-colors hover:bg-[#162733] hover:text-[#38d6c7]'
                                        >
                                          <Info className='size-3' />
                                        </ClickTooltip>
                                      </span>
                                      <span className='flex gap-3'>
                                        <span className='text-[#38d6c7]'>■ Buy</span>
                                        <span className='text-[#f2a6a6]'>■ Sell</span>
                                        {chartBenchmark.length ? <span className='text-[#f2c14e]'>━ Benchmark (indexed)</span> : null}
                                      </span>
                                    </div>
                                    {maxChartDayOffset > 0 && (
                                      <div className='mb-3 flex items-center justify-between gap-2 text-[11px] text-[#7f91a5]'>
                                        <ClickTooltip asChild clickOnly aria-label='Previous day' content='Previous day'><Button
                                          type='button'
                                          size='icon'
                                          variant='ghost'
                                          className='size-7'
                                          aria-label='Previous day'
                                          disabled={chartDayOffset === 0}
                                          onClick={() => {
                                            setChartDayOffsets((current) => ({ ...current, [resultKey]: chartDayOffset - 1 }))
                                            setTradePages((current) => ({ ...current, [resultKey]: 0 }))
                                            // Closing the tooltip keeps the chart controls from obscuring the updated date.
                                          }}
                                        >
                                          <ArrowLeft />
                                        </Button></ClickTooltip>
                                        <span className='text-[#b9c8d5]'>{new Date(chartWindowStart).toISOString().slice(0, 10)}</span>
                                        <ClickTooltip asChild clickOnly aria-label='Next day' content='Next day'><Button
                                          type='button'
                                          size='icon'
                                          variant='ghost'
                                          className='size-7'
                                          aria-label='Next day'
                                          disabled={chartDayOffset >= maxChartDayOffset}
                                          onClick={() => {
                                            setChartDayOffsets((current) => ({ ...current, [resultKey]: chartDayOffset + 1 }))
                                            setTradePages((current) => ({ ...current, [resultKey]: 0 }))
                                            // Closing the tooltip keeps the chart controls from obscuring the updated date.
                                          }}
                                        >
                                          <ArrowLeft className='rotate-180' />
                                        </Button></ClickTooltip>
                                      </div>
                                    )}
                                    <div className='relative h-[400px] w-full min-w-0 pt-2'>
                                      <div
                                        data-chart-tooltip
                                        hidden
                                        className='pointer-events-none absolute z-10 -translate-x-1/2 -translate-y-full rounded border border-[#294052] bg-[#162733] px-2 py-1 text-[10px] shadow-lg'
                                      >
                                        <div data-chart-trade />
                                        <div data-chart-timestamp className='text-[#9bb0c0]' />
                                      </div>
                                      <svg
                                        viewBox='0 0 1200 360'
                                        preserveAspectRatio='none'
                                        className='absolute inset-0 block h-full w-full overflow-visible'
                                        role='img'
                                        aria-label='Execution price chart'
                                        onMouseMove={(event) => {
                                          if (hoverFrame.current !== null) return
                                          const svg = event.currentTarget
                                          const clientX = event.clientX
                                          const clientY = event.clientY
                                          hoverFrame.current = window.requestAnimationFrame(() => {
                                            hoverFrame.current = null
                                            const transform = svg.getScreenCTM()
                                            if (!transform) return
                                            const point = svg.createSVGPoint()
                                            point.x = clientX
                                            point.y = clientY
                                            const svgPoint = point.matrixTransform(transform.inverse())
                                            const x = svgPoint.x
                                            const y = svgPoint.y
                                            let nearestIndex = -1
                                            if (chartTrades.length) {
                                              const chartIndex = chartTrades.length === 1
                                                ? 0
                                                : Math.min(chartTrades.length - 1, Math.max(0, Math.round(((x - plotLeft) / plotWidth) * (chartTrades.length - 1))))
                                              const nearestTrade = chartTrades[chartIndex]
                                              const pointX = chartTrades.length === 1 ? (plotLeft + plotRight) / 2 : plotLeft + (chartIndex / (chartTrades.length - 1)) * plotWidth
                                              const pointY = chartY(indexedTradePrices[chartIndex])
                                              if (Math.hypot(x - pointX, y - pointY) <= 64) nearestIndex = nearestTrade.index
                                            }
                                            const tooltip = svg.parentElement?.querySelector<HTMLElement>('[data-chart-tooltip]')
                                            if (!tooltip) return
                                            if (nearestIndex < 0) {
                                              tooltip.hidden = true
                                              return
                                            }
                                            const trade = validTrades[nearestIndex].trade
                                            const tradeLabel = tooltip.querySelector<HTMLElement>('[data-chart-trade]')
                                            const timestampLabel = tooltip.querySelector<HTMLElement>('[data-chart-timestamp]')
                                            if (tradeLabel) {
                                              tradeLabel.textContent = `${trade.side} ${trade.quantity} @ ${trade.price}`
                                              tradeLabel.className = trade.side === 'BUY' ? 'text-[#38d6c7]' : 'text-[#f2a6a6]'
                                            }
                                            if (timestampLabel) timestampLabel.textContent = trade.timestamp
                                            tooltip.style.left = `${Math.min(Math.max((x / 1200) * 100, 12), 88)}%`
                                            tooltip.style.top = `${((y / 360) * 100 / 100) * 192}px`
                                            tooltip.hidden = false
                                          })
                                        }}
                                        onMouseLeave={(event) => {
                                          if (hoverFrame.current !== null) window.cancelAnimationFrame(hoverFrame.current)
                                          hoverFrame.current = null
                                          const tooltip = event.currentTarget.parentElement?.querySelector<HTMLElement>('[data-chart-tooltip]')
                                          if (tooltip) tooltip.hidden = true
                                        }}
                                      >
                                        {[0, 1, 2, 3, 4].map((tick) => {
                                          const y = 310 - tick * 65
                                          const price = chartMinPrice + (chartPriceRange * tick) / 4
                                          return (
                                            <g key={tick}>
                                              <line
                                                x1='0'
                                                y1={y}
                                                x2='1200'
                                                y2={y}
                                                stroke={tick === 0 ? '#294052' : '#1d2a38'}
                                                strokeDasharray={tick === 0 ? undefined : '4 4'}
                                              />
                                              <text x='6' y={y - 4} fill='#7f91a5' fontSize='9'>
                                                {price.toFixed(1)}
                                              </text>
                                            </g>
                                          )
                                        })}
                                        {chartTrades.length ? (
                                          <polyline
                                            fill='none'
                                            stroke='#38d6c7'
                                            strokeWidth='3'
                                            strokeLinecap='round'
                                            strokeLinejoin='round'
                                            points={chartTrades
                                              .map(
                                                ({ trade }, index) =>
                                                  `${chartTrades.length === 1 ? (plotLeft + plotRight) / 2 : plotLeft + (index / (chartTrades.length - 1)) * plotWidth},${chartY(indexedTradePrices[index])}`,
                                              )
                                              .join(' ')}
                                          />
                                        ) : (
                                          <text x='300' y='90' textAnchor='middle' fill='#647587' fontSize='11'>
                                            No trades in this window
                                          </text>
                                        )}
                                        {chartBenchmark.length > 1 && (
                                          <polyline
                                            fill='none'
                                            stroke='#f2c14e'
                                            strokeWidth='2'
                                            strokeDasharray='6 4'
                                            points={chartBenchmark
                                              .map((_, index) => `${plotLeft + (index / (chartBenchmark.length - 1)) * plotWidth},${chartY(indexedBenchmarkPrices[index])}`)
                                              .join(' ')}
                                          />
                                        )}
                                        {chartTrades.map(({ trade, index }, chartIndex) => {
                                          const x = chartTrades.length === 1 ? (plotLeft + plotRight) / 2 : plotLeft + (chartIndex / (chartTrades.length - 1)) * plotWidth
                                          const y = chartY(indexedTradePrices[chartIndex])
                                          return (
                                            <g key={`${trade.timestamp}-${index}`}>
                                              <circle
                                                cx={x}
                                                cy={y}
                                                r={3}
                                                fill={trade.side === 'BUY' ? '#6fae9f' : '#c98787'}
                                                stroke='#0b131d'
                                                strokeWidth='1'
                                              />
                                            </g>
                                          )
                                        })}
                                      </svg>
                                    </div>
                                  </div>
                                  <div className='w-full min-w-0 overflow-x-auto rounded-md border border-[#1d2a38]'>
                                    <table className='w-full min-w-[620px] text-left text-[11px]'>
                                      <thead className='border-b border-[#1d2a38] bg-[#101c28] text-[#7f91a5]'>
                                        <tr>
                                          <th colSpan={5} className='px-3 py-2 text-left font-medium text-[#b9c8d5]'>
                                            All trades in simulation ({tableTrades.length})
                                          </th>
                                        </tr>
                                        <tr>
                                          <th className='px-3 py-2 font-medium'>Side</th>
                                          <th className='px-3 py-2 font-medium'>Quantity</th>
                                          <th className='px-3 py-2 font-medium'>Price</th>
                                          <th className='px-3 py-2 font-medium'>Timestamp</th>
                                          <th className='px-3 py-2 font-medium'>Reason</th>
                                        </tr>
                                      </thead>
                                      <tbody>
                                        {!tableTrades.length && (
                                          <tr>
                                            <td colSpan={5} className='px-3 py-4 text-center text-[#647587]'>
                                              No trades in the selected window.
                                            </td>
                                          </tr>
                                        )}
                                        {visibleTrades.map(({ trade, index }) => (
                                          <tr key={`${trade.timestamp}-${index}`} className='border-b border-[#1d2a38] last:border-0'>
                                            <td className={`px-3 py-2 font-semibold ${trade.side === 'BUY' ? 'text-[#38d6c7]' : 'text-[#f2a6a6]'}`}>{trade.side}</td>
                                            <td className='px-3 py-2 text-[#b9c8d5]'>{trade.quantity}</td>
                                            <td className='px-3 py-2 text-[#b9c8d5]'>{trade.price}</td>
                                            <td className='px-3 py-2 text-[#7f91a5]'>{trade.timestamp}</td>
                                            <td className='px-3 py-2 text-[#7f91a5]'>{trade.reason}</td>
                                          </tr>
                                        ))}
                                      </tbody>
                                    </table>
                                  </div>
                                  {tableTrades.length > tradesPerPage && (
                                    <div className='grid grid-cols-1 items-center gap-2 text-[11px] text-[#7f91a5] sm:grid-cols-[1fr_auto_1fr]'>
                                      <nav
                                        aria-label={`Trade pages for ${item.fast_period}/${item.slow_period}`}
                                        className='flex min-w-0 max-w-full flex-wrap items-center justify-self-center gap-1 sm:col-start-2'
                                      >
                                        <Button
                                          type='button'
                                          size='icon'
                                          variant='outline'
                                          className='size-7'
                                          aria-label='First trade page'
                                          disabled={tradePage === 0}
                                          onClick={() => setTradePages((current) => ({ ...current, [resultKey]: 0 }))}
                                        >
                                          <ChevronsLeft />
                                        </Button>
                                        <Button
                                          type='button'
                                          size='icon'
                                          variant='outline'
                                          className='size-7'
                                          aria-label='Previous trade page'
                                          disabled={tradePage === 0}
                                          onClick={() => setTradePages((current) => ({ ...current, [resultKey]: tradePage - 1 }))}
                                        >
                                          <ChevronLeft />
                                        </Button>
                                        {pageNumbers.map((pageNumber) => (
                                          <Button
                                            key={pageNumber}
                                            type='button'
                                            size='icon'
                                            variant={pageNumber === tradePage ? 'default' : 'outline'}
                                            className='h-7 min-w-7 px-1'
                                            aria-label={`Trade page ${pageNumber + 1}`}
                                            aria-current={pageNumber === tradePage ? 'page' : undefined}
                                            onClick={() => setTradePages((current) => ({ ...current, [resultKey]: pageNumber }))}
                                          >
                                            {pageNumber + 1}
                                          </Button>
                                        ))}
                                        <Button
                                          type='button'
                                          size='icon'
                                          variant='outline'
                                          className='size-7'
                                          aria-label='Next trade page'
                                          disabled={tradePage >= tradePageCount - 1}
                                          onClick={() => setTradePages((current) => ({ ...current, [resultKey]: tradePage + 1 }))}
                                        >
                                          <ChevronRight />
                                        </Button>
                                        <Button
                                          type='button'
                                          size='icon'
                                          variant='outline'
                                          className='size-7'
                                          aria-label='Last trade page'
                                          disabled={tradePage >= tradePageCount - 1}
                                          onClick={() => setTradePages((current) => ({ ...current, [resultKey]: tradePageCount - 1 }))}
                                        >
                                          <ChevronsRight />
                                        </Button>
                                      </nav>
                                      <span className='max-w-full text-right tabular-nums sm:col-start-3'>
                                        Showing {tradePage * tradesPerPage + 1}–{Math.min((tradePage + 1) * tradesPerPage, tableTrades.length)} of {tableTrades.length} trades
                                      </span>
                                    </div>
                                  )}
                                </div>
                              ) : (
                                <span className='text-[#7f91a5]'>No trades were generated.</span>
                              )}
                            </details>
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
            </DialogContent>
          </Dialog>
        </div>

        <Dialog open={deleteRequest !== null} onOpenChange={(isOpen) => { if (!isOpen) setDeleteRequest(null) }}>
          <DialogContent className='max-w-md'>
            <DialogHeader>
              <DialogTitle>Delete simulation?</DialogTitle>
              <DialogDescription>Delete “{deleteRequest?.name}”? This cannot be undone.</DialogDescription>
            </DialogHeader>
            <div className='flex justify-end gap-2'>
              <Button type='button' variant='ghost' onClick={() => setDeleteRequest(null)}>Cancel</Button>
              <Button type='button' variant='secondary' className='text-[#f2a6a6]' onClick={() => deleteRequest && void deleteSimulation(deleteRequest.id)}>Delete</Button>
            </div>
          </DialogContent>
        </Dialog>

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
                  <Button
                    key={item[0]}
                    variant='secondary'
                    disabled={item[0] === 'ml-extension'}
                    className='h-auto justify-between whitespace-normal p-4 text-left'
                    onClick={() => choose(item)}
                  >
                    <span>
                      <strong className='block text-sm text-white'>{item[1]}</strong>
                      <small className='mt-1 block font-normal leading-5 text-[#b9d7d3]'>{item[2]}</small>
                      {item[3] === false && <small className='mt-2 block font-semibold text-[#d7a84b]'>Not available yet</small>}
                    </span>
                    <ChevronRight className='shrink-0 text-[#38d6c7]' />
                  </Button>
                ))}
              </div>
            ) : (
              <div className='space-y-4'>
                <div className='rounded-md border border-[#1d2a38] bg-[#0b131d] p-3'>
                  <span className='text-xs font-extrabold tracking-[1.4px] text-[#38d6c7]'>STRATEGY</span>
                  <div className='mt-1 flex items-center gap-1.5'>
                    <strong className='text-sm'>{draftStrategy?.[1]}</strong>
                    <ClickTooltip
                      clickOnly
                      aria-label={`About ${draftStrategy?.[1]}`}
                      content={`${draftStrategy?.[2]} The simulation tests every short-term and long-term period combination. Smaller periods are more responsive; larger periods provide a steadier trend reference.`}
                      triggerClassName='text-[#7f91a5] transition-colors hover:text-[#38d6c7]'
                    >
                      <Info className='size-3.5' />
                    </ClickTooltip>
                  </div>
                </div>
                {dateRangeWarning && (
                  <div className='rounded-md border border-[#d7a84b66] bg-[#2a2112] p-3 text-xs leading-5 text-[#f2d28c]'>
                    Large or unbounded date ranges can take a while because the full historical range will be processed.
                  </div>
                )}
                <label className={fieldLabelClass}>
                  <InputLabel label='Simulation type' description='Choose whether strategy periods are measured in source bars or aggregated trading days.' />
                  <select
                    className='mt-2 flex h-10 w-full rounded-md border border-[#294052] bg-[#101c28] px-3 text-sm text-white'
                    value={timeframe}
                    onChange={(event) => setTimeframe(event.target.value as 'intraday' | 'daily')}
                  >
                    <option value='intraday'>Intraday Simulation</option>
                    <option value='daily'>Day Simulation</option>
                  </select>
                  <span className='mt-1 block text-xs font-normal text-[#7f91a5]'>
                    {timeframe === 'daily'
                      ? 'Aggregates the source data into one OHLCV bar per trading day; periods count days.'
                      : 'Uses the source bars as provided; periods count bars.'}
                  </span>
                </label>
                <label className={fieldLabelClass}>
                  <InputLabel label='Historical data source' description='Choose the mounted parquet archive or fetch historical IEX bars from Alpaca using your saved market-data credentials.' />
                  <Select value={dataSource} onValueChange={(value) => setDataSource(value as 'parquet' | 'alpaca')}>
                    <SelectTrigger className='mt-2 w-full' aria-label='Historical data source'>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent position='popper' side='bottom' align='start' sideOffset={4} className='w-[var(--radix-select-trigger-width)]'>
                      <SelectItem value='parquet'>Downloaded parquet file</SelectItem>
                      <SelectItem value='alpaca'>Alpaca historical API</SelectItem>
                    </SelectContent>
                  </Select>
                  <span className='mt-1 block text-xs font-normal text-[#7f91a5]'>{dataSource === 'parquet' ? 'Requires the parquet archive to be downloaded and mounted into the backend container.' : 'Requires Alpaca market-data credentials saved in Settings; uses IEX historical bars.'}</span>
                  {dataSource === 'parquet' && marketDataArchiveAvailable === false && (
                    <p className='mt-2 rounded-md border border-[#69542a] bg-[#211a0d] p-2 text-xs font-normal text-[#f1d38b]' role='status'>
                      The historical archive is not downloaded yet. Go to <a className='font-semibold underline underline-offset-2' href='/settings'>Settings → Market data</a> and select “Download parquet archive” before running this simulation.
                    </p>
                  )}
                </label>
                <label className={fieldLabelClass}>
                  <InputLabel label='Simulation name' description='Optional name used to identify this saved simulation in history.' />
                  <Input
                    className='mt-2 mb-1'
                    placeholder='Optional — a random name will be generated'
                    value={simulationName}
                    onChange={(event) => setSimulationName(event.target.value)}
                  />
                </label>
                <label className={fieldLabelClass}>
                  <InputLabel
                    label='Symbols'
                    description={
                      allowsMultipleSymbols ? 'Assets used by the strategy. Pairs-spread requires exactly two symbols.' : 'Asset traded by the strategy during the simulation.'
                    }
                  />
                  <SymbolInput value={symbols} symbols={availableSymbols} multiple={allowsMultipleSymbols} onChange={setSymbols} />
                </label>
                <div className='grid gap-4 sm:grid-cols-2'>
                  <label className={fieldLabelClass}>
                    <InputLabel label='Start date' description='First date included in the historical simulation window.' />
                    <Input type='date' className='mt-2' value={startDate} onChange={(event) => setStartDate(event.target.value)} />
                  </label>
                  <label className={fieldLabelClass}>
                    <InputLabel label='End date' description='Last date included in the historical simulation window.' />
                    <Input type='date' className='mt-2' value={endDate} onChange={(event) => setEndDate(event.target.value)} />
                  </label>
                </div>
                <div className='rounded-md border border-[#294052] bg-[#0b131d] p-3'>
                  <div className='mb-3 flex items-center justify-between'>
                    <span className='text-xs font-bold uppercase tracking-[1.2px] text-[#38d6c7]'>Capital, costs & validation</span>
                    <InfoLabel label='Assumptions' description='These are simulation assumptions only. They do not submit orders or change broker risk controls.' />
                  </div>
                  <div className='grid gap-3 sm:grid-cols-2'>
                    <label className={fieldLabelClass}>
                      <InputLabel label='Initial cash' description='Starting simulated cash balance used for the backtest.' />
                      <span className='relative mt-2 block'>
                        <span className='pointer-events-none absolute inset-y-0 left-3 flex items-center text-sm text-[#7f91a5]'>$</span>
                        <Input type='number' min='1' step='any' className='pl-7' value={initialCash} onChange={(event) => setInitialCash(event.target.value)} />
                      </span>
                    </label>
                    <label className={fieldLabelClass}>
                      <InputLabel label='Quantity per signal' description='Number of shares or units traded whenever the strategy emits a signal.' />
                      <Input type='number' min='0.0001' step='any' className='mt-2' value={quantity} onChange={(event) => setQuantity(event.target.value)} />
                    </label>
                    <label className={fieldLabelClass}>
                      <InputLabel label='Commission per order' description='Fixed dollar amount charged once for each filled order; this is not a percentage.' />
                      <span className='relative mt-2 block'>
                        <span className='pointer-events-none absolute inset-y-0 left-3 flex items-center text-sm text-[#7f91a5]'>$</span>
                        <Input type='number' min='0' step='any' className='pl-7' value={commission} onChange={(event) => setCommission(event.target.value)} />
                      </span>
                    </label>
                    <label className={fieldLabelClass}>
                      <InputLabel
                        label='Slippage (basis points)'
                        description='Slippage is the difference between the expected price and the actual execution price. 0 bps means no slippage; 100 bps equals 1% price impact. For a buy, slippage makes the simulated price higher; for a sell, it makes the price lower. Example: a $100 buy with 100 bps of slippage executes at approximately $101.'
                      />
                      <Input type='number' min='0' step='0.1' className='mt-2' value={slippageBps} onChange={(event) => setSlippageBps(event.target.value)} />
                    </label>
                    <label className={fieldLabelClass}>
                      <InputLabel label='Benchmark symbol' description='Separate buy-and-hold asset used to compare performance; it is not traded by the strategy.' />
                      <Input className='mt-2' value={benchmarkSymbol} onChange={(event) => setBenchmarkSymbol(event.target.value.toUpperCase())} />
                    </label>
                    <label className={fieldLabelClass}>
                      <InputLabel label='Validation method' description='Choose a single train and held-out test split, or repeated walk-forward evaluation.' />
                      <select
                        className='mt-2 flex h-10 w-full rounded-md border border-[#294052] bg-[#101c28] px-3 text-sm text-white'
                        value={validationMethod}
                        onChange={(event) => setValidationMethod(event.target.value as 'holdout' | 'walk_forward')}
                      >
                        <option value='holdout'>Train / held-out test</option>
                        <option value='walk_forward'>Walk-forward validation</option>
                      </select>
                    </label>
                  </div>
                  <p className='mt-3 text-xs leading-5 text-[#7f91a5]'>
                    Results include costs, benchmark comparison, drawdown and risk metrics when the server can calculate them. A strong training result is not evidence of
                    out-of-sample performance.
                  </p>
                  <div className='mt-4 rounded-md border border-[#38d6c766] bg-[#10252a] p-3'>
                    <label className='flex items-start gap-2 text-sm text-[#dbe7ef]'>
                      <input type='checkbox' checked={optimize} onChange={(event) => setOptimize(event.target.checked)} className='mt-1 accent-[#38d6c7]' />
                      <span>
                        <strong>Automatically optimize parameters</strong>
                        <span className='mt-1 block text-xs leading-5 text-[#9bb2c1]'>
                          The server tests a bounded strategy-specific search space and ranks candidates on held-out or walk-forward results. It does not submit orders.
                        </span>
                      </span>
                    </label>
                    {optimize && (
                      <div className='mt-3 grid gap-3 sm:grid-cols-3'>
                        <label className={fieldLabelClass}>
                          <InputLabel label='Objective' description='Metric used to rank validated candidate configurations.' />
                          <select
                            className='mt-2 flex h-10 w-full rounded-md border border-[#294052] bg-[#101c28] px-3 text-sm text-white'
                            value={optimizationObjective}
                            onChange={(event) => setOptimizationObjective(event.target.value as typeof optimizationObjective)}
                          >
                            <option value='sharpe_ratio'>Sharpe ratio</option>
                            <option value='total_return'>Total return</option>
                            <option value='profit_factor'>Profit factor</option>
                          </select>
                        </label>
                        <label className={fieldLabelClass}>
                          <InputLabel label='Minimum trades' description='Reject candidates with fewer completed trades than this threshold.' />
                          <Input
                            type='number'
                            min='0'
                            step='1'
                            className='mt-2'
                            value={optimizationMinTrades}
                            onChange={(event) => setOptimizationMinTrades(event.target.value)}
                          />
                        </label>
                        <label className={fieldLabelClass}>
                          <InputLabel label='Max drawdown %' description='Optional maximum loss from peak equity. Leave blank for no additional drawdown filter.' />
                          <Input
                            type='number'
                            min='0'
                            max='100'
                            step='0.1'
                            className='mt-2'
                            placeholder='No limit'
                            value={optimizationMaxDrawdown}
                            onChange={(event) => setOptimizationMaxDrawdown(event.target.value)}
                          />
                        </label>
                      </div>
                    )}
                  </div>
                  <div className='mt-3 grid gap-3 sm:grid-cols-3'>
                    <label className={fieldLabelClass}>
                      <InputLabel label='Held-out fraction' description='Fraction of the historical bars reserved for evaluating the selected strategy configuration.' />
                      <Input type='number' min='0.05' max='0.9' step='0.05' className='mt-2' value={testFraction} onChange={(event) => setTestFraction(event.target.value)} />
                    </label>
                    {validationMethod === 'walk_forward' && (
                      <>
                        <label className={fieldLabelClass}>
                          <InputLabel label='Train fraction' description='Fraction of each walk-forward window used to fit or select strategy parameters.' />
                          <Input
                            type='number'
                            min='0.1'
                            max='0.9'
                            step='0.05'
                            className='mt-2'
                            value={walkForwardTrainFraction}
                            onChange={(event) => setWalkForwardTrainFraction(event.target.value)}
                          />
                        </label>
                        <label className={fieldLabelClass}>
                          <InputLabel label='Test window / step' description='Number of bars evaluated in each walk-forward test window and the step to the next window.' />
                          <Input
                            type='number'
                            min='1'
                            step='1'
                            className='mt-2'
                            value={walkForwardTestWindow}
                            onChange={(event) => {
                              setWalkForwardTestWindow(event.target.value)
                              setWalkForwardStepSize(event.target.value)
                            }}
                          />
                        </label>
                      </>
                    )}
                  </div>
                </div>
                {strategyImplemented && draftStrategy && (
                  <StrategyParameters
                    strategyId={draftStrategy[0]}
                    fastPeriods={fastPeriods}
                    slowPeriods={slowPeriods}
                    values={strategyParameters}
                    onPeriodsChange={(fast, slow) => {
                      setFastPeriods(fast)
                      setSlowPeriods(slow)
                    }}
                    onValueChange={(key, value) => setStrategyParameters((current) => ({ ...current, [key]: value }))}
                  />
                )}
                {!strategyImplemented && (
                  <div className='rounded-md border border-[#d7a84b66] bg-[#2a2112] p-3 text-xs leading-5 text-[#f2d28c]'>
                    This strategy is visible in the catalog, but its dedicated backtest implementation is not available yet. No simulation can be run for it.
                  </div>
                )}
                <div className='flex justify-between gap-2 pt-2'>
                  <Button variant='ghost' onClick={() => setStep(1)}>
                    <ArrowLeft /> Back
                  </Button>
                  <Button
                    disabled={running || !strategyImplemented || !periodsValid || !requestSymbolsValid(symbols, allowsMultipleSymbols) || Number(initialCash) <= 0 || Number(quantity) <= 0}
                    onClick={() => void runSimulation()}
                  >
                    <Play /> Run simulation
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
