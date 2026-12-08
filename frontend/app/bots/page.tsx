'use client'
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Info } from 'lucide-react'
import { AppShell } from '@/components/app-shell'
import { api } from '@/lib/api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { PageHeader, PageLayout, SectionHeading, emptyStateClass, fieldLabelClass } from '@/components/page-layout'
import { Card, CardContent, CardHeader } from '@/components/ui/card'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'

type BotType = 'DAY_TRADING' | 'LONG_TERM'
type FrequencyUnit = 'hours' | 'days' | 'weeks' | 'months'
type BotStrategy = 'ema-trend' | 'sma-crossover' | 'long-dip-buy'

const strategyNames: Record<string, string> = {
  'ema-trend': 'EMA trend',
  'sma-crossover': 'SMA crossover',
  'long-dip-buy': 'Buy the Dip',
}

const strategyDescriptions: Record<BotStrategy, string> = {
  'ema-trend':
    'Fast and slow periods count completed daily closing prices; for example, 5 and 20 compare a short trend with a longer one. EMA weights recent prices more heavily. The bot proposes a buy whenever the fast EMA is above the slow EMA, or a sell when it is below. It can propose another order on a later daily bar while that relationship persists; this is not limited to the crossing day.',
  'sma-crossover':
    'Fast and slow periods count completed daily closing prices; for example, 5 and 20. SMA gives each close in its period equal weight, so it reacts more gradually than EMA. The bot proposes a buy whenever the fast SMA is above the slow SMA, or a sell when it is below. Despite its name, it does not wait for a new crossover and can propose another order on a later daily bar.',
  'long-dip-buy':
    'The bot proposes a small buy when the latest completed daily close is at least the selected percentage below the prior close. The minimum interval controls how often buys may occur. It only buys and never sells.',
}

function StrategyOption({ id }: { id: BotStrategy }) {
  return <SelectItem value={id}>{strategyNames[id]}</SelectItem>
}

function FieldLabel({ children, description }: { children: React.ReactNode; description?: string }) {
  return (
    <span className='flex items-center gap-1.5'>
      {children}
      {description && (
        <span title={description} aria-label={description} className='inline-flex cursor-help'>
          <Info className='size-3.5 text-[#7f91a5]' aria-hidden='true' />
        </span>
      )}
    </span>
  )
}

export default function BotsPage() {
  const client = useQueryClient()
  const bots = useQuery({ queryKey: ['bots'], queryFn: api.bots })
  const account = useQuery({ queryKey: ['account'], queryFn: api.account })
  const mode = account.data?.trading_mode?.toUpperCase() === 'PAPER' ? 'paper' : 'simulation'
  const [name, setName] = useState('')
  const [symbol, setSymbol] = useState('AAPL')
  const [strategyId, setStrategyId] = useState<BotStrategy>('ema-trend')
  const [botType, setBotType] = useState<BotType>('DAY_TRADING')
  const [fastPeriod, setFastPeriod] = useState('5')
  const [slowPeriod, setSlowPeriod] = useState('20')
  const [quantity, setQuantity] = useState('1')
  const [frequencyCount, setFrequencyCount] = useState('1')
  const [frequencyUnit, setFrequencyUnit] = useState<FrequencyUnit>('weeks')
  const [dropPercent, setDropPercent] = useState('2')
  const [createOpen, setCreateOpen] = useState(false)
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
  return (
    <AppShell>
      <PageLayout>
        <PageHeader
          eyebrow={`AUTOMATION · ${mode.toUpperCase()}`}
          title='Trading bots'
          description='Risk-gated strategy automation. Paper bots submit to Alpaca paper. Bots cannot trade live.'
        />
        {error && <div className='my-2 rounded-md border border-[#fb718566] bg-[#32151d] p-3 text-[#fecdd3]'>{error}</div>}
        <Dialog open={createOpen} onOpenChange={setCreateOpen}>
          <DialogContent>
            <DialogHeader>
              <DialogTitle>Create Bot</DialogTitle>
              <DialogDescription>
                Configure a {mode} bot. Dip-buy bots make small purchases after a daily price decline, subject to the minimum interval. Bots remain stopped until started from
                Bot Fleet.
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
                <FieldLabel description='Day trading can buy or sell from its trend signal. Long term buys small amounts on declines and never sells.'>Bot type</FieldLabel>
                <Select
                  value={botType}
                  onValueChange={(value: BotType) => {
                    setBotType(value)
                    setStrategyId(value === 'DAY_TRADING' ? 'ema-trend' : 'long-dip-buy')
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
                <p className='sm:col-span-2 text-xs text-[#7f91a5]'>Uses completed daily bars, buys only after a decline trigger, and never proposes a sell.</p>
              )}
              <div className={fieldLabelClass}>
                <FieldLabel description={strategyDescriptions[strategyId]}>Strategy · {strategyNames[strategyId]}</FieldLabel>
                <Select value={strategyId} onValueChange={(value) => setStrategyId(value as BotStrategy)}>
                  <SelectTrigger className='mt-2' aria-label='Strategy'>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent position='popper' side='bottom' align='start' sideOffset={4} className='w-[var(--radix-select-trigger-width)]'>
                    {botType === 'DAY_TRADING' ? (
                      <>
                        <StrategyOption id='ema-trend' />
                        <StrategyOption id='sma-crossover' />
                      </>
                    ) : (
                      <>
                        <StrategyOption id='long-dip-buy' />
                      </>
                    )}
                  </SelectContent>
                </Select>
              </div>
              {botType === 'LONG_TERM' ? (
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
                      <FieldLabel description='The minimum elapsed interval after an accepted buy before another dip-buy order can be proposed.'>Minimum time</FieldLabel>
                      <Input className='mt-2' type='number' min='1' max='365' step='1' value={frequencyCount} onChange={(e) => setFrequencyCount(e.target.value)} />
                    </label>
                    <div className={fieldLabelClass}>
                      <FieldLabel description='Calendar unit used with the minimum interval value.'>Interval unit</FieldLabel>
                      <Select value={frequencyUnit} onValueChange={(value: FrequencyUnit) => setFrequencyUnit(value)}>
                        <SelectTrigger className='mt-2' aria-label='Interval unit'><SelectValue /></SelectTrigger>
                        <SelectContent position='popper' side='bottom' align='start' sideOffset={4} className='w-[var(--radix-select-trigger-width)]'>
                          <SelectItem value='hours'>Hours</SelectItem>
                          <SelectItem value='days'>Days</SelectItem>
                          <SelectItem value='weeks'>Weeks</SelectItem>
                          <SelectItem value='months'>Months</SelectItem>
                        </SelectContent>
                      </Select>
                    </div>
                  </div>
                </>
              )}
              {botType === 'DAY_TRADING' && (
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
                !quantity ||
                Number(quantity) <= 0 ||
                (botType === 'LONG_TERM' &&
                  (!Number.isInteger(Number(frequencyCount)) ||
                    Number(frequencyCount) < 1 ||
                    Number(frequencyCount) > 365 ||
                    Number(dropPercent) <= 0 ||
                    Number(dropPercent) > 50)) ||
                (botType === 'DAY_TRADING' &&
                  (!Number.isInteger(Number(fastPeriod)) || !Number.isInteger(Number(slowPeriod)) || Number(fastPeriod) < 2 || Number(slowPeriod) <= Number(fastPeriod))) ||
                create.isPending
              }
              onClick={() => create.mutate()}
            >
              {create.isPending ? 'Creating…' : `Create ${mode} bot`}
            </Button>
          </DialogContent>
        </Dialog>
        <Card>
          <CardHeader className='flex flex-row items-center justify-between gap-3'>
            <SectionHeading eyebrow='BOT FLEET' title={`${bots.data?.length ?? 0} configured bots`} />
            <Button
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
              <p className='text-xs text-[#7f91a5]'>Loading bots…</p>
            ) : bots.data?.length ? (
              <div>
                {bots.data.map((bot) => (
                  <div
                    className='grid grid-cols-[minmax(100px,1fr)_minmax(160px,2fr)_auto_auto] items-center gap-3 border-b border-[#17222e] py-3 text-xs text-[#7f91a5]'
                    key={bot.id}
                  >
                    <b className='text-[#e9f0f7]'>{bot.name}</b>
                    <span>
                      {bot.bot_type === 'LONG_TERM' ? 'Long term · Buy only' : 'Day trading'} · {bot.symbol} · {strategyNames[bot.strategy_id] ?? bot.strategy_id}
                      {bot.bot_type === 'LONG_TERM'
                        ? ` · ${bot.parameters.drop_percent}% dip · Every ${bot.parameters.frequency_count} ${bot.parameters.frequency_unit}`
                        : ` · ${bot.parameters.fast_period}/${bot.parameters.slow_period}`}{' '}
                      · Qty {bot.parameters.quantity}
                    </span>
                    <span className={bot.status === 'RUNNING' ? 'rounded-full bg-[#16351f] px-2 py-1 text-[#4ade80]' : 'rounded-full bg-[#111b27] px-2 py-1'}>
                      {bot.status}
                    </span>
                    <Button variant='secondary' size='sm' onClick={() => change.mutate({ id: bot.id, action: bot.status === 'RUNNING' ? 'stop' : 'start' })}>
                      {bot.status === 'RUNNING' ? 'Stop' : 'Start'}
                    </Button>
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
