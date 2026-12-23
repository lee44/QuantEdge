'use client'
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Activity as ActivityIcon, Edit3, Expand, Info, Minimize2, Trash2 } from 'lucide-react'
import { AppShell } from '@/components/app-shell'
import { PageSkeleton } from '@/components/page-skeleton'
import { api, type BotStrategyId } from '@/lib/api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { PageHeader, PageLayout, SectionHeading, emptyStateClass, fieldLabelClass } from '@/components/page-layout'
import { Card, CardContent, CardHeader } from '@/components/ui/card'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { ClickTooltip } from '@/components/ui/click-tooltip'

type BotType = 'DAY_TRADING' | 'LONG_TERM'
type FrequencyUnit = 'hours' | 'days' | 'weeks' | 'months'
const strategyNames: Record<string, string> = {
  'ema-trend': 'EMA trend',
  'sma-crossover': 'SMA crossover',
  'fear-rebound': 'Fear rebound',
  'long-dip-buy': 'Buy the Dip',
  'scheduled-investing': 'Scheduled investing',
}

const strategyDescriptions: Record<BotStrategyId, string> = {
  'ema-trend':
    'Fast and slow periods count completed daily closing prices; for example, 5 and 20 compare a short trend with a longer one. EMA weights recent prices more heavily. The bot proposes a buy whenever the fast EMA is above the slow EMA, or a sell when it is below. It can propose another order on a later daily bar while that relationship persists; this is not limited to the crossing day.',
  'sma-crossover':
    'Fast and slow periods count completed daily closing prices; for example, 5 and 20. SMA gives each close in its period equal weight, so it reacts more gradually than EMA. The bot proposes a buy whenever the fast SMA is above the slow SMA, or a sell when it is below. Despite its name, it does not wait for a new crossover and can propose another order on a later daily bar.',
  'fear-rebound':
    'Uses fresh Alpaca news linked to this symbol and your selected local Ollama or LM Studio model to assess fear and uncertainty. A positive prior price trend, intraday dip and rebound, and volume must also agree. It enters at most once per market session and attempts to sell only its own filled shares near 3:45 p.m. ET. News and the local model must be available even in simulation. Missing or stale inputs prevent new entries; every order still passes risk checks.',
  'long-dip-buy':
    'The bot proposes a small buy when the latest completed daily close is at least the selected percentage below the prior close. The minimum interval controls how often buys may occur. It only buys and never sells.',
  'scheduled-investing':
    'Uses a current quote to size a whole-share buy at each weekly or monthly interval, regardless of price movement. The actual market fill may cost more or less than the selected amount. It only buys and never sells.',
}

/** Render one strategy in the shared selector.
 *
 * Args:
 *   id: Strategy identifier accepted by the bot API.
 *
 * Returns:
 *   Select option with the strategy name.
 */
function StrategyOption({ id }: { id: BotStrategyId }) {
  return <SelectItem value={id}>{strategyNames[id]}</SelectItem>
}

function FieldLabel({ children, description }: { children: React.ReactNode; description?: string }) {
  return (
    <span className='flex items-center gap-1.5'>
      {children}
      {description && (
        <ClickTooltip aria-label={`${description} information`} content={description} className='align-middle'>
          <Info className='size-3.5 text-[#7f91a5]' aria-hidden='true' />
        </ClickTooltip>
      )}
    </span>
  )
}

/** Show the complete strategy guidance in a readable, sized help panel.
 *
 * Args:
 *   botType: Strategy group currently selected in the form.
 *
 * Returns:
 *   Label help control with a wrapped, scrollable description panel.
 */
function StrategyHelp({ botType }: { botType: BotType }) {
  const ids: BotStrategyId[] = botType === 'DAY_TRADING'
    ? ['ema-trend', 'sma-crossover', 'fear-rebound']
    : ['long-dip-buy', 'scheduled-investing']
  return (
    <ClickTooltip aria-label='Strategy information' content={ids.map((id) => <p key={id} className='mb-3 last:mb-0'><strong className='text-[#f3f7fb]'>{strategyNames[id]}</strong><br />{strategyDescriptions[id]}</p>)}>
      <Info className='size-3.5 text-[#7f91a5]' aria-hidden='true' />
    </ClickTooltip>
  )
}

/** Show bot controls only for environments supported by the backend bot worker.
 *
 * Returns:
 *   Bot fleet and setup controls.
 */
export default function BotsPage() {
  const client = useQueryClient()
  const bots = useQuery({ queryKey: ['bots'], queryFn: api.bots })
  const account = useQuery({ queryKey: ['account'], queryFn: api.account })
  const liveMode = account.data?.trading_mode?.toUpperCase() === 'LIVE'
  const mode = liveMode ? 'live' : account.data?.trading_mode?.toUpperCase() === 'PAPER' ? 'paper' : 'simulation'
  const [name, setName] = useState('')
  const [symbol, setSymbol] = useState('')
  const [symbolSearchOpen, setSymbolSearchOpen] = useState(false)
  const [createOpen, setCreateOpen] = useState(false)
  const [editBot, setEditBot] = useState<{ id: string; name: string } | null>(null)
  const symbolSuggestions = useQuery({
    queryKey: ['bot-assets', symbol.trim()],
    queryFn: () => api.searchAssets(symbol.trim()),
    enabled: createOpen && symbolSearchOpen && symbol.trim().length > 0,
    staleTime: 60_000,
  })
  const [strategyId, setStrategyId] = useState<BotStrategyId>('ema-trend')
  const [botType, setBotType] = useState<BotType>('DAY_TRADING')
  const [fastPeriod, setFastPeriod] = useState('5')
  const [slowPeriod, setSlowPeriod] = useState('20')
  const [quantity, setQuantity] = useState('1')
  const [frequencyCount, setFrequencyCount] = useState('1')
  const [frequencyUnit, setFrequencyUnit] = useState<FrequencyUnit>('weeks')
  const [dropPercent, setDropPercent] = useState('2')
  const [investmentAmount, setInvestmentAmount] = useState('100')
  const [deleteRequest, setDeleteRequest] = useState<{ id: string; name: string } | null>(null)
  const [activityBot, setActivityBot] = useState<{ id: string; name: string } | null>(null)
  const [activityExpanded, setActivityExpanded] = useState(false)
  const [error, setError] = useState('')
  const create = useMutation({
    mutationFn: () =>
      api.createBot({
        name,
        symbol,
        bot_type: botType,
        strategy_id: strategyId,
        fast_period: Number(fastPeriod),
        slow_period: Number(slowPeriod),
        drop_percent: dropPercent,
        investment_amount: investmentAmount,
        frequency_count: Number(frequencyCount),
        frequency_unit: frequencyUnit,
        quantity,
      }),
    onSuccess: () => {
      setName('')
      setSymbol('')
      setSymbolSearchOpen(false)
      setError('')
      setCreateOpen(false)
      client.invalidateQueries({ queryKey: ['bots'] })
    },
    onError: (e: Error) => setError(e.message),
  })
  const edit = useMutation({
    mutationFn: (id: string) => api.editBot(id, {
      name, symbol, bot_type: botType, strategy_id: strategyId, fast_period: Number(fastPeriod), slow_period: Number(slowPeriod),
      drop_percent: dropPercent, investment_amount: investmentAmount, frequency_count: Number(frequencyCount), frequency_unit: frequencyUnit, quantity,
    }),
    onSuccess: () => { setEditBot(null); setCreateOpen(false); setError(''); client.invalidateQueries({ queryKey: ['bots'] }) },
    onError: (e: Error) => setError(e.message),
  })
  const change = useMutation({
    mutationFn: ({ id, action }: { id: string; action: 'start' | 'stop' }) => api.changeBot(id, action),
    onSuccess: () => client.invalidateQueries({ queryKey: ['bots'] }),
    onError: (e: Error) => setError(e.message),
  })
  const remove = useMutation({
    mutationFn: (id: string) => api.deleteBot(id),
    onSuccess: () => client.invalidateQueries({ queryKey: ['bots'] }),
    onError: (e: Error) => setError(e.message),
  })
  const activity = useQuery({
    queryKey: ['bot-activity', activityBot?.id],
    queryFn: () => api.botActivity(activityBot!.id),
    enabled: activityBot !== null,
    refetchInterval: activityBot ? 10_000 : false,
  })
  return (
    <AppShell>
      <PageLayout>
        <PageHeader
          eyebrow={`AUTOMATION · ${mode.toUpperCase()}`}
          title='Trading bots'
          description='Risk-gated strategy automation. Paper bots submit to Alpaca paper. Bots cannot trade live.'
        />
        {liveMode && <p className='mb-4 text-sm text-[#a8b7c5]'>Automated bots are unavailable in Live. Manual orders remain available from Orders.</p>}
        {error && <div className='my-2 rounded-md border border-[#fb718566] bg-[#32151d] p-3 text-[#fecdd3]'>{error}</div>}
        <Dialog open={createOpen} onOpenChange={(open) => { setCreateOpen(open); if (!open) setEditBot(null) }}>
          <DialogContent>
            <DialogHeader>
              <DialogTitle>{editBot ? 'Edit Bot' : 'Create Bot'}</DialogTitle>
              <DialogDescription>
              Configure a {mode} bot. Long term bots buy on a schedule or after a decline. Stop a bot before editing its configuration.
              </DialogDescription>
            </DialogHeader>
            {error && (
              <div role='alert' className='mb-3 rounded-md border border-[#fb718566] bg-[#32151d] p-3 text-sm text-[#fecdd3]'>
                {error}
              </div>
            )}
            <div className='grid gap-3 sm:grid-cols-2'>
              <label className={fieldLabelClass}>
                <FieldLabel description='A name to identify this bot in Bot Fleet.'>Name</FieldLabel>
                <Input className='mt-2' value={name} onChange={(e) => setName(e.target.value)} placeholder='Morning trend' />
              </label>
              <div className={fieldLabelClass}>
                <FieldLabel description='The stock ticker the bot will evaluate and trade.'>Symbol</FieldLabel>
                <div className='relative mt-2'>
                  <Input aria-label='Symbol' autoComplete='off' placeholder='Search ticker or company' value={symbol} onChange={(e) => { setSymbol(e.target.value.toUpperCase()); setSymbolSearchOpen(true) }} onFocus={() => setSymbolSearchOpen(true)} onBlur={() => window.setTimeout(() => setSymbolSearchOpen(false), 150)} />
                  {symbolSearchOpen && symbol.trim() && symbolSuggestions.data?.assets.length ? <div className='absolute left-0 top-11 z-[102] w-full overflow-hidden rounded-md border border-[#1d2a38] bg-[#0a1119] p-1 shadow-xl'>
                    {symbolSuggestions.data.assets.slice(0, 6).map((asset) => <button key={asset.symbol} type='button' className='flex w-full gap-3 rounded px-3 py-2 text-left text-sm hover:bg-[#15302c]' onMouseDown={(event) => event.preventDefault()} onClick={() => { setSymbol(asset.symbol); setSymbolSearchOpen(false) }}>
                      <strong className='min-w-16 text-[#38d6c7]'>{asset.symbol}</strong><span className='truncate text-[#a8b7c5]'>{asset.name}</span>
                    </button>)}
                  </div> : null}
                </div>
              </div>
              <div className={`${fieldLabelClass} sm:col-span-2`}>
                <FieldLabel description='Day trading can buy or sell from its trend signal. Long term bots buy only.'>Bot type</FieldLabel>
                <div className='mt-2 grid grid-cols-2 gap-2' role='group' aria-label='Bot type'>
                  {([
                    ['DAY_TRADING', 'Day trading'],
                    ['LONG_TERM', 'Long term · buy only'],
                  ] as const).map(([value, label]) => (
                    <Button
                      key={value}
                      type='button'
                      variant={botType === value ? 'default' : 'outline'}
                      aria-pressed={botType === value}
                      onClick={() => {
                        setBotType(value)
                        setStrategyId(value === 'DAY_TRADING' ? 'ema-trend' : 'scheduled-investing')
                        setFastPeriod(value === 'DAY_TRADING' ? '5' : '50')
                        setSlowPeriod(value === 'DAY_TRADING' ? '20' : '200')
                      }}
                    >
                      {label}
                    </Button>
                  ))}
                </div>
              </div>
              {botType === 'LONG_TERM' && (
                <p className='sm:col-span-2 text-xs text-[#7f91a5]'>Long term bots only propose buys. Scheduled investing uses a current quote; dip buying uses completed daily bars.</p>
              )}
              <div className={fieldLabelClass}>
                <span className='flex items-center gap-1.5'>Strategy <StrategyHelp botType={botType} /></span>
                <Select value={strategyId} onValueChange={(value) => {
                  setStrategyId(value as BotStrategyId)
                  if (value === 'scheduled-investing' && !['weeks', 'months'].includes(frequencyUnit)) setFrequencyUnit('weeks')
                }}>
                  <SelectTrigger className='mt-2' aria-label='Strategy'>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent position='popper' side='bottom' align='start' sideOffset={4} className='w-[var(--radix-select-trigger-width)]'>
                    {botType === 'DAY_TRADING' ? (
                      <>
                        <StrategyOption id='ema-trend' />
                        <StrategyOption id='sma-crossover' />
                        <StrategyOption id='fear-rebound' />
                      </>
                    ) : (
                      <>
                        <StrategyOption id='long-dip-buy' />
                        <StrategyOption id='scheduled-investing' />
                      </>
                    )}
                  </SelectContent>
                </Select>
              </div>
              {strategyId === 'fear-rebound' && (
                <p className='sm:col-span-2 text-xs text-[#7f91a5]'>
                  Select Ollama or LM Studio and save its model in Settings. This strategy also needs fresh Alpaca news and market data, including in simulation. It enters at most once per session and seeks to exit its filled position near 3:45 p.m. ET.
                </p>
              )}
              {botType === 'LONG_TERM' ? (
                strategyId === 'scheduled-investing' ? (
                <label className={fieldLabelClass}>
                  <FieldLabel description='Target dollars per purchase. A current quote determines the whole-share order size; the market fill price may vary.'>Amount per purchase ($)</FieldLabel>
                    <span className='relative mt-2 block'><span className='pointer-events-none absolute inset-y-0 left-3 flex items-center text-sm text-[#7f91a5]'>$</span><Input className='pl-7' type='number' min='0.01' step='0.01' value={investmentAmount} onChange={(e) => setInvestmentAmount(e.target.value)} /></span>
                </label>
                ) : (
                <div className='sm:col-span-2 grid grid-cols-2 gap-3'>
                  <label className={fieldLabelClass}>
                    <FieldLabel description='Number of shares proposed for each order. Every order remains subject to the account risk checks.'>Quantity</FieldLabel>
                    <Input className='mt-2' type='number' min='0.000001' step='0.000001' value={quantity} onChange={(e) => setQuantity(e.target.value)} />
                  </label>
                  <label className={fieldLabelClass}>
                    <FieldLabel description='Percent decline from the previous buy price, or from the prior daily close before the first buy, needed to propose another purchase.'>Drop trigger (%)</FieldLabel>
                    <Input className='mt-2' type='number' min='0.01' max='50' step='0.01' value={dropPercent} onChange={(e) => setDropPercent(e.target.value)} />
                  </label>
                </div>
                )
              ) : (
                <label className={fieldLabelClass}>
                  <FieldLabel description='Number of shares proposed for each order. Every order remains subject to the account risk checks.'>Quantity</FieldLabel>
                  <Input className='mt-2' type='number' min='0.000001' step='0.000001' value={quantity} onChange={(e) => setQuantity(e.target.value)} />
                </label>
              )}
              {botType === 'LONG_TERM' && (
                <>
                  <div className='sm:col-span-2 grid grid-cols-2 gap-3'>
                    <label className={fieldLabelClass}>
                      <FieldLabel description='Elapsed interval between proposed purchases.'>{strategyId === 'scheduled-investing' ? 'Purchase every' : 'Minimum time'}</FieldLabel>
                      <Input className='mt-2' type='number' min='1' max='365' step='1' value={frequencyCount} onChange={(e) => setFrequencyCount(e.target.value)} />
                    </label>
                    <div className={fieldLabelClass}>
                      <FieldLabel description='Calendar unit used with the interval value.'>Interval unit</FieldLabel>
                      <Select value={frequencyUnit} onValueChange={(value: FrequencyUnit) => setFrequencyUnit(value)}>
                        <SelectTrigger className='mt-2' aria-label='Interval unit'><SelectValue /></SelectTrigger>
                        <SelectContent position='popper' side='bottom' align='start' sideOffset={4} className='w-[var(--radix-select-trigger-width)]'>
                          {strategyId !== 'scheduled-investing' && <SelectItem value='hours'>Hours</SelectItem>}
                          {strategyId !== 'scheduled-investing' && <SelectItem value='days'>Days</SelectItem>}
                          <SelectItem value='weeks'>Weeks</SelectItem>
                          <SelectItem value='months'>Months</SelectItem>
                        </SelectContent>
                      </Select>
                    </div>
                  </div>
                </>
              )}
              {botType === 'DAY_TRADING' && strategyId !== 'fear-rebound' && (
                <div className='sm:col-span-2 grid grid-cols-2 gap-3'>
                  <label className={fieldLabelClass}>
                    <FieldLabel description='Number of completed daily bars used for the faster average.'>Fast period</FieldLabel>
                    <Input className='mt-2' type='number' min='2' max='100' step='1' value={fastPeriod} onChange={(e) => setFastPeriod(e.target.value)} />
                  </label>
                  <label className={fieldLabelClass}>
                    <FieldLabel description='Number of completed daily bars used for the slower average.'>Slow period</FieldLabel>
                    <Input className='mt-2' type='number' min='3' max='365' step='1' value={slowPeriod} onChange={(e) => setSlowPeriod(e.target.value)} />
                  </label>
                </div>
              )}
            </div>
            <Button
              className='mt-5 w-full'
              disabled={
                !name.trim() ||
                !symbol.trim() ||
                (strategyId !== 'scheduled-investing' && (!quantity || Number(quantity) <= 0)) ||
                (botType === 'LONG_TERM' &&
                  (!Number.isInteger(Number(frequencyCount)) ||
                    Number(frequencyCount) < 1 ||
                    Number(frequencyCount) > 365 ||
                    (strategyId === 'long-dip-buy' && (Number(dropPercent) <= 0 || Number(dropPercent) > 50)) ||
                    (strategyId === 'scheduled-investing' && (!investmentAmount || !/^\d+(\.\d{1,2})?$/.test(investmentAmount) || Number(investmentAmount) < 0.01)))) ||
                (botType === 'DAY_TRADING' && strategyId !== 'fear-rebound' &&
                  (!Number.isInteger(Number(fastPeriod)) || !Number.isInteger(Number(slowPeriod)) || Number(fastPeriod) < 2 || Number(slowPeriod) <= Number(fastPeriod))) ||
                create.isPending || edit.isPending
              }
              onClick={() => editBot ? edit.mutate(editBot.id) : create.mutate()}
            >
              {(create.isPending || edit.isPending) ? (editBot ? 'Saving…' : 'Creating…') : editBot ? 'Save changes' : `Create ${mode} bot`}
            </Button>
          </DialogContent>
        </Dialog>
        <Dialog open={deleteRequest !== null} onOpenChange={(open) => { if (!open && !remove.isPending) setDeleteRequest(null) }}>
          <DialogContent className='max-w-md'>
            <DialogHeader>
              <DialogTitle>Delete bot?</DialogTitle>
              <DialogDescription>
                Delete “{deleteRequest?.name}”? This cannot be undone.
              </DialogDescription>
            </DialogHeader>
            <div className='flex justify-end gap-2'>
              <Button type='button' variant='ghost' disabled={remove.isPending} onClick={() => setDeleteRequest(null)}>Cancel</Button>
              <Button
                type='button'
                variant='secondary'
                disabled={remove.isPending || deleteRequest === null}
                onClick={() => {
                  if (!deleteRequest) return
                  remove.mutate(deleteRequest.id, { onSuccess: () => setDeleteRequest(null) })
                }}
              >
                {remove.isPending ? 'Deleting…' : 'Delete'}
              </Button>
            </div>
          </DialogContent>
        </Dialog>
        <Dialog open={activityBot !== null} onOpenChange={(open) => { if (!open) { setActivityBot(null); setActivityExpanded(false) } }}>
          <DialogContent className={`flex max-h-[calc(100vh-2rem)] flex-col gap-0 overflow-hidden border-[#263747] bg-[#080d12] p-0 font-mono transition-[width,height] duration-200 ${activityExpanded ? 'h-[min(90vh,900px)] w-[calc(100%-1rem)] max-w-none sm:w-[calc(100%-3rem)] sm:rounded-lg' : 'h-[min(60vh,520px)] w-[min(46rem,calc(100%-2rem))] rounded-lg'}`}>
            <DialogHeader className='mb-0 border-b border-[#263747] bg-[#101820] px-5 py-4 pr-12 sm:px-7'>
              <div className='flex items-start justify-between gap-4'>
                <div className='min-w-0 space-y-2'>
                  <DialogTitle>{activityBot?.name} activity</DialogTitle>
                  <DialogDescription className='text-xs'>Live worker trace · refreshes every 10 seconds · worker checks every 10 seconds</DialogDescription>
                </div>
                <Button variant='ghost' size='sm' className='mr-5 shrink-0 text-[#a8b7c5]' aria-label={activityExpanded ? 'Shrink activity window' : 'Expand activity window'} onClick={() => setActivityExpanded((expanded) => !expanded)}>
                  {activityExpanded ? <Minimize2 className='mr-1.5 size-4' aria-hidden='true' /> : <Expand className='mr-1.5 size-4' aria-hidden='true' />}
                  {activityExpanded ? 'Shrink' : 'Expand'}
                </Button>
              </div>
            </DialogHeader>
            {bots.data?.find((bot) => bot.id === activityBot?.id) && (() => {
              const selectedBot = bots.data.find((bot) => bot.id === activityBot?.id)!
              return <div className='flex items-center gap-2 border-b border-[#1c2934] px-5 py-2 text-xs text-[#8ea0af] sm:px-7'>
                <span className={`size-2 rounded-full ${selectedBot.status === 'RUNNING' ? 'bg-emerald-400 shadow-[0_0_8px_#34d399]' : 'bg-slate-500'}`} />
                <span>BOT STATUS</span><strong className='text-[#d6e0e8]'>{selectedBot.status}</strong>
                <span className='ml-auto text-[#607286]'>{activity.data?.length ?? 0} EVENTS</span>
              </div>
            })()}
            {activity.isLoading ? (
              <p className='flex-1 px-5 py-6 text-sm text-[#7f91a5] sm:px-7'>Connecting to worker log…</p>
            ) : activity.isError ? (
              <p role='alert' className='flex-1 px-5 py-6 text-sm text-[#fecdd3] sm:px-7'>Log stream error: {(activity.error as Error).message}</p>
            ) : activity.data?.length ? (
              <ol aria-label='Bot execution log, newest first' className='min-h-0 flex-1 overflow-y-auto px-3 py-3 sm:px-5'>
                {activity.data.map((item) => (
                  <li key={item.id} className='grid grid-cols-[auto_minmax(112px,180px)_1fr] gap-x-3 border-b border-[#14202a] px-2 py-2.5 text-xs leading-relaxed hover:bg-[#0c141b] sm:grid-cols-[auto_170px_minmax(150px,190px)_1fr] sm:gap-x-4'>
                    <span className='pt-px text-[#4e6475]'>{String(activity.data.length - activity.data.indexOf(item)).padStart(3, '0')}</span>
                    <time className='whitespace-nowrap text-[#687f90]' dateTime={item.created_at}>{new Date(item.created_at.endsWith('Z') || /[+-]\d{2}:\d{2}$/.test(item.created_at) ? item.created_at : `${item.created_at}Z`).toLocaleString()}</time>
                    <strong className={`col-span-1 break-words uppercase tracking-wide ${item.event_type === 'ERROR' || item.event_type === 'RISK_REJECTED' || item.event_type === 'WORKER_EXCEPTION' ? 'text-[#fb7185]' : item.event_type === 'SIGNAL' || item.event_type === 'ORDER_RESULT' || item.event_type === 'RISK_DECISION' ? 'text-[#7dd3fc]' : 'text-[#a8b7c5]'}`}>
                      {item.event_type.replaceAll('_', ' ')}
                    </strong>
                    {item.detail && <p className='col-span-3 mt-1 break-words pl-7 text-[#bdcbd5] sm:col-span-1 sm:mt-0 sm:pl-0'>{item.detail}</p>}
                  </li>
                ))}
              </ol>
            ) : (
              <div className='flex flex-1 items-start px-5 py-6 text-xs text-[#718596] sm:px-7'><span className='mr-3 text-[#3b8f66]'>&gt;</span>No events recorded yet. Start the bot to begin logging.</div>
            )}
            <div className='border-t border-[#1c2934] bg-[#0c1319] px-5 py-2 text-[10px] text-[#506575] sm:px-7'>BOT TRACE · LOCAL TIME · NEWEST EVENT FIRST</div>
          </DialogContent>
        </Dialog>
        <Card>
          <CardHeader className='flex flex-row items-center justify-between gap-3'>
            <SectionHeading eyebrow='BOT FLEET' title={`${bots.data?.length ?? 0} configured bots`} />
            <Button
              disabled={liveMode || account.isPending || account.isError}
              onClick={() => {
                setError('')
                setCreateOpen(true)
              }}
            >
              Create Bot
            </Button>
          </CardHeader>
          <CardContent>
            {bots.isLoading ? (
              <PageSkeleton variant='bots' />
            ) : bots.data?.length ? (
              <div>
                {bots.data.map((bot) => (
                  <div
                    className='grid grid-cols-[minmax(90px,1fr)_minmax(180px,2fr)_auto_auto_auto_auto] items-center gap-3 border-b border-[#17222e] py-3 text-xs text-[#7f91a5]'
                    key={bot.id}
                  >
                    <b className='text-[#e9f0f7]'>{bot.name}</b>
                    <span>
                      {bot.bot_type === 'LONG_TERM' ? 'Long term · Buy only' : 'Day trading'} · {bot.symbol} · {strategyNames[bot.strategy_id] ?? bot.strategy_id}
                      {bot.bot_type === 'LONG_TERM'
                        ? bot.strategy_id === 'scheduled-investing'
                          ? ` · $${bot.parameters.investment_amount} per purchase · Every ${bot.parameters.frequency_count} ${bot.parameters.frequency_unit}`
                          : ` · ${bot.parameters.drop_percent}% dip · Every ${bot.parameters.frequency_count} ${bot.parameters.frequency_unit}`
                        : bot.strategy_id === 'fear-rebound' ? '' : ` · ${bot.parameters.fast_period}/${bot.parameters.slow_period}`}{' '}
                      {bot.strategy_id !== 'scheduled-investing' && ` · Qty ${bot.parameters.quantity}`}
                    </span>
                    <span className={bot.status === 'RUNNING' ? 'rounded-full bg-[#16351f] px-2 py-1 text-[#4ade80]' : 'rounded-full bg-[#111b27] px-2 py-1'}>
                      {bot.status}
                    </span>
                    <Button variant='ghost' size='sm' onClick={() => setActivityBot({ id: bot.id, name: bot.name })}>
                      <ActivityIcon className='mr-1 size-3.5' aria-hidden='true' />Activity
                    </Button>
                    <ClickTooltip asChild aria-label={`Edit ${bot.name}`} content={`Edit ${bot.name}`}><Button variant='ghost' size='icon' aria-label={`Edit ${bot.name}`} disabled={liveMode || account.isPending || account.isError || bot.status === 'RUNNING'} onClick={() => {
                      setError('')
                      setEditBot({ id: bot.id, name: bot.name })
                      setName(bot.name); setSymbol(bot.symbol); setBotType(bot.bot_type); setStrategyId(bot.strategy_id as BotStrategyId)
                      setFastPeriod(String(bot.parameters.fast_period ?? 5)); setSlowPeriod(String(bot.parameters.slow_period ?? 20)); setQuantity(String(bot.parameters.quantity ?? 1))
                      setDropPercent(String(bot.parameters.drop_percent ?? 2)); setInvestmentAmount(String(bot.parameters.investment_amount ?? 100)); setFrequencyCount(String(bot.parameters.frequency_count ?? 1)); setFrequencyUnit(bot.parameters.frequency_unit ?? 'weeks')
                      setCreateOpen(true)
                    }}><Edit3 className='size-4' aria-hidden='true' /></Button></ClickTooltip>
                    <Button variant='secondary' size='sm' disabled={liveMode || account.isPending || account.isError} onClick={() => change.mutate({ id: bot.id, action: bot.status === 'RUNNING' ? 'stop' : 'start' })}>
                      {bot.status === 'RUNNING' ? 'Stop' : 'Start'}
                    </Button>
                    <ClickTooltip asChild aria-label={`Delete ${bot.name}`} content={`Delete ${bot.name}`}><Button variant='ghost' size='icon' aria-label={`Delete ${bot.name}`} disabled={liveMode || account.isPending || account.isError || remove.isPending} onClick={() => setDeleteRequest({ id: bot.id, name: bot.name })}>
                      <Trash2 className='size-4' aria-hidden='true' />
                    </Button></ClickTooltip>
                  </div>
                ))}
              </div>
            ) : (
              <div className={emptyStateClass}>
                <strong className='text-[#a8b7c5]'>No bots configured</strong>
                <span className='text-xs'>Use Create Bot to add a {mode} bot.</span>
              </div>
            )}
          </CardContent>
        </Card>
      </PageLayout>
    </AppShell>
  )
}
