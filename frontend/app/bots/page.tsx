'use client'
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AppShell } from '@/components/app-shell'
import { api } from '@/lib/api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { PageHeader, PageLayout, SectionHeading, emptyStateClass, fieldLabelClass } from '@/components/page-layout'
import { Card, CardContent, CardHeader } from '@/components/ui/card'

export default function BotsPage() {
  const client = useQueryClient()
  const bots = useQuery({ queryKey: ['bots'], queryFn: api.bots })
  const [name, setName] = useState('')
  const [symbol, setSymbol] = useState('AAPL')
  const [error, setError] = useState('')
  const create = useMutation({
    mutationFn: () => api.createBot({ name, symbol, strategy_id: 'ema-trend', fast_period: 5, slow_period: 20, quantity: '1' }),
    onSuccess: () => {
      setName('')
      setError('')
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
        <PageHeader eyebrow='AUTOMATION · SIMULATION' title='Trading bots' description='Risk-gated strategy automation. Bots cannot trade live.' />
        {error && <div className='my-2 rounded-md border border-[#fb718566] bg-[#32151d] p-3 text-[#fecdd3]'>{error}</div>}
        <Card>
          <CardHeader>
            <SectionHeading eyebrow='CREATE BOT' title='New EMA trend bot' />
          </CardHeader>
          <CardContent>
            <div className='grid gap-3 md:grid-cols-2'>
              <label className={fieldLabelClass}>
                Name
                <Input className='mt-2' value={name} onChange={(e) => setName(e.target.value)} placeholder='Morning trend' />
              </label>
              <label className={fieldLabelClass}>
                Symbol
                <Input className='mt-2' value={symbol} onChange={(e) => setSymbol(e.target.value.toUpperCase())} />
              </label>
            </div>
            <Button className='w-full' disabled={!name || create.isPending} onClick={() => create.mutate()}>
              {create.isPending ? 'Creating…' : 'Create simulation bot'}
            </Button>
          </CardContent>
        </Card>
        <Card className='mt-[13px]'>
          <CardHeader>
            <SectionHeading eyebrow='BOT FLEET' title={`${bots.data?.length ?? 0} configured bots`} />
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
                      {bot.symbol} · EMA {bot.parameters.fast_period}/{bot.parameters.slow_period}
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
                <span className='text-xs'>Create a simulation bot above to begin.</span>
              </div>
            )}
          </CardContent>
        </Card>
      </PageLayout>
    </AppShell>
  )
}
