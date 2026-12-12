'use client'
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Activity as ActivityIcon, Info, Trash2 } from 'lucide-react'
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
  const [symbol, setSymbol] = useState('AAPL')
  const [strategyId, setStrategyId] = useState<BotStrategyId>('ema-trend')
  const [botType, setBotType] = useState<BotType>('DAY_TRADING')
  const [fastPeriod, setFastPeriod] = useState('5')
  const [slowPeriod, setSlowPeriod] = useState('20')
  const [quantity, setQuantity] = useState('1')
  const [frequencyCount, setFrequencyCount] = useState('1')
  const [frequencyUnit, setFrequencyUnit] = useState<FrequencyUnit>('weeks')
  const [dropPercent, setDropPercent] = useState('2')
  const [investmentAmount, setInvestmentAmount] = useState('100')
  const [createOpen, setCreateOpen] = useState(false)
  const [deleteRequest, setDeleteRequest] = useState<{ id: string; name: string } | null>(null)
  const [activityBot, setActivityBot] = useState<{ id: string; name: string } | null>(null)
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
      setError('')
      setCreateOpen(false)
      client.invalidateQueries({ queryKey: ['bots'] })
    },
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
        <Dialog open={createOpen} onOpenChange={setCreateOpen}>
          <DialogContent>
            <DialogHeader>
              <DialogTitle>Create Bot</DialogTitle>
              <DialogDescription>
                Configure a {mode} bot. Long term bots buy on a schedule or after a decline. Bots remain stopped until started from Bot Fleet.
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
              <label className={fieldLabelClass}>
                <FieldLabel description='The stock ticker the bot will evaluate and trade.'>Symbol</FieldLabel>
                <Input className='mt-2' value={symbol} onChange={(e) => setSymbol(e.target.value.toUpperCase())} />
              </label>
              <div className={`${fieldLabelClass} sm:col-span-2`}>
                <FieldLabel description='Day trading can buy or sell from its trend signal. Long term bots buy only.'>Bot type</FieldLabel>
                <Select
                  value={botType}
                  onValueChange={(value: BotType) => {
                    setBotType(value)
                    setStrategyId(value === 'DAY_TRADING' ? 'ema-trend' : 'scheduled-investing')
                    setFastPeriod(value === 'DAY_TRADING' ? '5' : '50')
                    setSlowPeriod(value === 'DAY_TRADING' ? '20' : '200')
                  }}
                >
                  <SelectTrigger className='mt-2' aria-label='Bot type'>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent position='popper' side='bottom' align='start' sideOffset={4} className='w-[var(--radix-select-trigger-width)]'>
                    <SelectItem value='DAY_TRADING'>Day trading</SelectItem>
                    <SelectItem value='LONG_TERM'>Long term · buy only</SelectItem>
                  </SelectContent>
                </Select>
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
                create.isPending
              }
              onClick={() => create.mutate()}
            >
              {create.isPending ? 'Creating…' : `Create ${mode} bot`}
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
        <Dialog open={activityBot !== null} onOpenChange={(open) => { if (!open) setActivityBot(null) }}>
          <DialogContent>
            <DialogHeader>
              <DialogTitle>{activityBot?.name} activity</DialogTitle>
              <DialogDescription>Signals, order decisions, worker status changes, and errors for this bot.</DialogDescription>
            </DialogHeader>
            {activity.isLoading ? (
              <p className='py-6 text-sm text-[#7f91a5]'>Loading activity…</p>
            ) : activity.isError ? (
              <p role='alert' className='py-6 text-sm text-[#fecdd3]'>Unable to load bot activity: {(activity.error as Error).message}</p>
            ) : activity.data?.length ? (
              <ol className='max-h-[55vh] space-y-3 overflow-y-auto pr-1'>
                {activity.data.map((item) => (
                  <li key={item.id} className='rounded-md border border-[#1d2a38] bg-[#0a1017] p-3'>
                    <div className='flex items-center justify-between gap-3'>
                      <strong className={`text-xs uppercase tracking-wide ${item.event_type === 'ERROR' || item.event_type === 'RISK_REJECTED' ? 'text-[#fb7185]' : item.event_type === 'SIGNAL' || item.event_type === 'ORDER_RESULT' ? 'text-[#7dd3fc]' : 'text-[#a8b7c5]'}`}>
                        {item.event_type.replaceAll('_', ' ')}
                      </strong>
                      <time className='shrink-0 text-xs text-[#607286]' dateTime={item.created_at}>{new Date(item.created_at).toLocaleString()}</time>
                    </div>
                    {item.detail && <p className='mt-2 break-words text-sm text-[#c5d0dc]'>{item.detail}</p>}
                  </li>
                ))}
              </ol>
            ) : (
              <p className='py-6 text-sm text-[#7f91a5]'>No activity recorded yet. Start this bot and make sure the bot worker is running.</p>
            )}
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
