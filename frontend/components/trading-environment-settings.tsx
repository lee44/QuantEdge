'use client'

import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api, type TradingEnvironment, type TradingEnvironmentStatus } from '@/lib/api'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'

/** Show server-owned simulation, paper, and live trading selection.
 *
 * Args:
 *   userId: Signed-in user ID used to isolate cached status.
 *
 * Returns:
 *   Environment selection card.
 */
export function TradingEnvironmentSettings({ userId }: { userId: string }) {
  const client = useQueryClient()
  const status = useQuery({ queryKey: ['trading-environment', userId], queryFn: api.tradingEnvironment })
  const [pending, setPending] = useState(false)
  const [liveDialogOpen, setLiveDialogOpen] = useState(false)
  const [confirmation, setConfirmation] = useState('')
  const [message, setMessage] = useState('')

  /** Apply a mode change only after the backend confirms the selected mode.
   *
   * Args:
   *   environment: Requested trading environment.
   *
   * Returns:
   *   A promise resolved after the server response and cache refresh.
   */
  async function select(environment: TradingEnvironment): Promise<void> {
    setPending(true)
    setMessage('')
    try {
      const result = await api.selectTradingEnvironment(environment)
      if (result.selected !== environment) throw new Error('The server did not activate the requested environment.')
      client.setQueryData<TradingEnvironmentStatus>(['trading-environment', userId], result)
      await client.invalidateQueries({ queryKey: ['account'] })
      await client.invalidateQueries({ queryKey: ['orders'] })
      await client.invalidateQueries({ queryKey: ['bots'] })
      await client.invalidateQueries({ queryKey: ['portfolio'] })
      setLiveDialogOpen(false)
      setConfirmation('')
      setMessage(`${environment === 'LIVE' ? 'Live' : environment === 'PAPER' ? 'Paper' : 'Simulation'} is active.`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Unable to change trading environment.')
    } finally {
      setPending(false)
      await client.invalidateQueries({ queryKey: ['trading-environment', userId] })
    }
  }

  /** Change the signed-in user's live order permission.
   *
   * Args:
   *   enabled: Whether live order submissions should be allowed.
   *
   * Returns:
   *   A promise resolved after the backend confirms the setting.
   */
  async function setLiveTrading(enabled: boolean): Promise<void> {
    setPending(true)
    setMessage('')
    try {
      const result = await api.setLiveTrading(enabled)
      client.setQueryData<TradingEnvironmentStatus>(['trading-environment', userId], result)
      setMessage(enabled ? 'Live order submission enabled.' : 'Live order submission disabled.')
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Unable to update live trading.')
    } finally {
      setPending(false)
      await client.invalidateQueries({ queryKey: ['trading-environment', userId] })
    }
  }

  const selected = status.data?.selected
  const paperReady = status.data?.paper_available === true
  const liveReady = status.data?.live_available === true && status.data?.live_enabled === true
  const selectedActive = status.data?.active !== false

  return <Card className='mt-[13px]'>
    <CardHeader><div><CardTitle>Trading environment</CardTitle><CardDescription className='mt-1'>The backend verifies each user’s selected account before connected orders are allowed.</CardDescription></div></CardHeader>
    <CardContent>
      {status.isPending && <p className='text-xs text-[#7f91a5]'>Loading trading environment…</p>}
      {status.isError && <p className='text-xs text-[#fecdd3]' role='alert'>Unable to load the trading environment. Order controls are unavailable here until this status loads.</p>}
      {status.data && <div className='grid gap-3 md:grid-cols-3'>
        <div className={`rounded-lg border p-4 ${selected === 'SIMULATION' ? 'border-[#38d6c7] bg-[#102521]' : 'border-[#2a3b4d]'}`}>
          <h3 className='font-semibold'>Simulation</h3>
          <p className='mt-2 min-h-12 text-xs text-[#a8b7c5]'>Simulated orders. No broker credentials required.</p>
          <Button className='mt-3' type='button' variant={selected === 'SIMULATION' ? 'secondary' : 'outline'} disabled={pending || selected === 'SIMULATION'} onClick={() => void select('SIMULATION')}>{selected === 'SIMULATION' ? 'Active' : 'Switch to Simulation'}</Button>
        </div>
        <div className={`rounded-lg border p-4 ${selected === 'PAPER' ? 'border-[#38d6c7] bg-[#102521]' : 'border-[#2a3b4d]'}`}>
          <h3 className='font-semibold'>Paper</h3>
          <p className='mt-2 min-h-12 text-xs text-[#a8b7c5]'>Orders use your Alpaca paper account and paper funds.</p>
          <p className='mt-2 text-xs text-[#7f91a5]'>{status.data.paper_configured ? 'Paper keys saved' : 'Save both paper keys below'}</p>
          {!paperReady && <p className='mt-2 text-xs text-[#fecdd3]'>Paper is unavailable. {status.data.paper_reason ?? (status.data.paper_configured ? 'Verify saved broker credentials and account access.' : 'Save both paper keys below.')}</p>}
          <Button className='mt-3' type='button' variant={selected === 'PAPER' && selectedActive ? 'secondary' : 'outline'} disabled={pending || (selected === 'PAPER' && selectedActive) || !paperReady} onClick={() => void select('PAPER')}>{selected === 'PAPER' ? (selectedActive ? 'Active' : 'Unavailable') : 'Switch to Paper'}</Button>
        </div>
        <div className={`rounded-lg border p-4 ${selected === 'LIVE' ? 'border-[#fb7185] bg-[#32151d]' : 'border-[#2a3b4d]'}`}>
          <h3 className='font-semibold'>Live</h3>
          <p className='mt-2 min-h-12 text-xs text-[#a8b7c5]'>Real-money orders are sent to your Alpaca live account.</p>
          {status.data.live_enabled && !liveReady && <p className='mt-2 text-xs text-[#fecdd3]'>Live is unavailable. {status.data.live_configured ? 'Verify saved broker credentials and account access before selecting a connected environment.' : 'Save both live keys below, then verify broker credentials and account access before selecting a connected environment.'}</p>}
          {liveReady && <p className='mt-2 text-xs text-[#7f91a5]'>Live keys saved and account access verified.</p>}
          {liveReady && <div className='mt-4 flex items-center justify-between gap-3 rounded-md border border-[#51323a] bg-[#21151a] p-3'>
            <div><p className='text-sm font-medium'>Allow live orders</p><p className='mt-1 text-xs text-[#a8b7c5]'>When off, Live can remain selected but order submissions are blocked.</p></div>
            <Button type='button' role='switch' aria-checked={status.data.live_orders_enabled} variant={status.data.live_orders_enabled ? 'secondary' : 'outline'} disabled={pending} onClick={() => void setLiveTrading(!status.data.live_orders_enabled)}>{status.data.live_orders_enabled ? 'On' : 'Off'}</Button>
          </div>}
          <Button className='mt-3' type='button' variant={selected === 'LIVE' && selectedActive ? 'secondary' : 'outline'} disabled={pending || (selected === 'LIVE' && selectedActive) || !liveReady} onClick={() => { setConfirmation(''); setMessage(''); setLiveDialogOpen(true) }}>{selected === 'LIVE' ? (selectedActive ? 'Active' : 'Unavailable') : 'Switch to Live'}</Button>
        </div>
      </div>}
      {message && <p className='mt-3 text-xs text-[#d7e2ec]' role='status'>{message}</p>}
      <Dialog open={liveDialogOpen} onOpenChange={(open) => { if (!pending) { setLiveDialogOpen(open); if (!open) setConfirmation('') } }}>
        <DialogContent>
          <DialogHeader><DialogTitle>Activate live trading?</DialogTitle><DialogDescription>Live orders use real money and can execute immediately. Confirm that the displayed account and risk settings are correct before placing an order.</DialogDescription></DialogHeader>
          <label className='block text-sm font-medium' htmlFor='live-confirmation'>Type LIVE to confirm</label>
          <Input id='live-confirmation' value={confirmation} onChange={(event) => setConfirmation(event.target.value)} autoComplete='off' />
          <div className='mt-4 flex justify-end gap-2'>
            <Button type='button' variant='ghost' disabled={pending} onClick={() => setLiveDialogOpen(false)}>Cancel</Button>
            <Button type='button' disabled={pending || confirmation !== 'LIVE' || !liveReady} onClick={() => void select('LIVE')}>{pending ? 'Activating…' : 'Activate Live'}</Button>
          </div>
          {message && <p className='text-xs text-[#fecdd3]' role='alert'>{message}</p>}
        </DialogContent>
      </Dialog>
    </CardContent>
  </Card>
}
