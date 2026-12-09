'use client'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CircleDollarSign, Octagon, ShieldCheck } from 'lucide-react'
import { AppShell } from '@/components/app-shell'
import { PageSkeleton } from '@/components/page-skeleton'
import { Phase5Activity } from '@/components/phase5-activity'
import { api } from '@/lib/api'
import { Button } from '@/components/ui/button'
const money = (value?: string) => (value ? Number(value).toLocaleString('en-US', { style: 'currency', currency: 'USD' }) : '—')
/** Render the signed-in user's overview.
 *
 * Returns:
 *   Overview page within the application shell.
 */
export default function OverviewPage() {
  return (
    <AppShell>
      <Overview />
    </AppShell>
  )
}
/** Show activity and account data for the server-selected environment.
 *
 * Returns:
 *   Trading overview content.
 */
function Overview() {
  const client = useQueryClient()
  const account = useQuery({ queryKey: ['account'], queryFn: api.account, refetchInterval: 5_000 })
  const orders = useQuery({ queryKey: ['orders'], queryFn: api.orders, refetchInterval: 5_000 })
  const kill = useMutation({ mutationFn: api.setKillSwitch, onSuccess: () => void client.invalidateQueries() })
  const pnl = (account.data?.positions ?? []).reduce((sum, position) => sum + Number(position.unrealized_pl), 0)
  const mode = account.data?.trading_mode
  const environmentLabel = mode === 'LIVE' ? 'live trading' : mode === 'PAPER' ? 'paper trading' : 'simulation'
  if (account.isPending || orders.isPending) return <PageSkeleton />
  return (
    <div className='mx-auto max-w-[1500px] space-y-[13px] p-4 md:p-[34px]'>
      <div className='mb-2 flex items-start justify-between gap-4 md:items-end'>
        <div>
          <span className='text-xs font-extrabold tracking-[1.8px] text-[#38d6c7]'>TRADING WORKSPACE</span>
          <h1 className='my-1.5 text-[22px] font-semibold md:text-[28px]'>Good morning, Trader.</h1>
          <p className='hidden text-[#7f91a5] md:block'>Here is your {environmentLabel} portfolio and execution activity.</p>
        </div>
        <Button className='shrink-0' variant='secondary' onClick={() => kill.mutate(true)} disabled={kill.isPending}>
          <Octagon /> Activate kill switch
        </Button>
      </div>
      <div className='flex items-center gap-3 rounded-[10px] border border-[#38d6c733] bg-[#0b1b1b] px-4 py-3'>
        <ShieldCheck className='size-5 shrink-0 text-[#38d6c7]' />
        <div>
          <strong className='block'>{mode === 'LIVE' ? 'Alpaca live trading environment' : mode === 'PAPER' ? 'Alpaca paper trading environment' : 'Safe simulation environment'}</strong>
          <span className='text-xs text-[#7f91a5]'>{mode === 'LIVE' ? 'Orders use your Alpaca live account and real funds.' : mode === 'PAPER' ? 'Orders use paper credentials and no real funds.' : 'No real funds or brokerage credentials are in use.'}</span>
        </div>
        <span className='ml-auto hidden text-xs tracking-[1px] text-[#38d6c7] md:inline'>{mode === 'LIVE' ? 'LIVE ACCOUNT' : mode === 'PAPER' ? 'PAPER ACCOUNT' : 'SIMULATED ACCOUNT'}</span>
      </div>
      {account.isError && <div className='rounded-md border border-[#fb718566] bg-[#32151d] p-3 text-[#fecdd3]'>The API is unavailable. Start the backend and retry.</div>}
      <div className='grid grid-cols-2 gap-[13px]'>
        <article className='rounded-[10px] border border-[#1d2a38] bg-gradient-to-br from-[#0d141d] to-[#0b1119] p-4 md:p-[18px]'>
          <span className='block text-xs text-[#7f91a5]'>Account equity</span>
          <strong className='my-2 block text-lg md:text-2xl'>{money(account.data?.equity)}</strong>
          <small className='text-xs text-[#7f91a5]'>{mode === 'LIVE' ? 'Live account balance' : mode === 'PAPER' ? 'Paper account balance' : 'Simulated balance'}</small>
        </article>
        <article className='rounded-[10px] border border-[#1d2a38] bg-gradient-to-br from-[#0d141d] to-[#0b1119] p-4 md:p-[18px]'>
          <span className='block text-xs text-[#7f91a5]'>Buying power</span>
          <strong className='my-2 block text-lg md:text-2xl'>{money(account.data?.buying_power)}</strong>
          <small className='text-xs text-[#7f91a5]'>Cash only · no margin</small>
        </article>
        <article className='rounded-[10px] border border-[#1d2a38] bg-gradient-to-br from-[#0d141d] to-[#0b1119] p-4 md:p-[18px]'>
          <span className='block text-xs text-[#7f91a5]'>Unrealized P&amp;L</span>
          <strong className={`my-2 block text-lg md:text-2xl ${pnl >= 0 ? 'text-[#4ade80]' : 'text-[#fb7185]'}`}>{money(String(pnl))}</strong>
          <small className='text-xs text-[#7f91a5]'>Open positions</small>
        </article>
        <article className='rounded-[10px] border border-[#1d2a38] bg-gradient-to-br from-[#0d141d] to-[#0b1119] p-4 md:p-[18px]'>
          <span className='block text-xs text-[#7f91a5]'>Risk utilization</span>
          <strong className='my-2 block text-lg md:text-2xl'>{account.data?.positions.length ?? 0} / 10</strong>
          <small className='text-xs text-[#7f91a5]'>Active positions</small>
        </article>
      </div>
      <div className='grid gap-[13px] lg:grid-cols-[minmax(0,2fr)_minmax(300px,1fr)]'>
        <section className='min-h-[330px] rounded-[10px] border border-[#1d2a38] bg-gradient-to-br from-[#0d141d] to-[#0b1119] p-4 md:p-5'>
          <div className='mb-4 flex items-center justify-between'>
            <div>
              <span className='text-xs font-extrabold tracking-[1.8px] text-[#38d6c7]'>PORTFOLIO</span>
              <h2 className='mt-1 text-[15px]'>Equity overview</h2>
            </div>
          </div>
          <div className='relative h-[235px] overflow-hidden bg-[repeating-linear-gradient(0deg,transparent,transparent_45px,#1a273322_46px),repeating-linear-gradient(90deg,transparent,transparent_90px,#1a273322_91px)]'>
            <svg viewBox='0 0 800 220' preserveAspectRatio='none'>
              <path
                className='fill-none stroke-[#38d6c7] [stroke-width:2] [filter:drop-shadow(0_0_7px_#38d6c766)]'
                d='M0 190 C80 180 90 150 160 155 S250 110 320 125 S410 80 480 95 S570 40 640 55 S730 15 800 22'
              />
            </svg>
            <span className='absolute bottom-2.5 left-3 text-xs text-[#617385]'>Equity history begins after your first snapshot</span>
          </div>
        </section>
        <section className='rounded-[10px] border border-[#1d2a38] bg-gradient-to-br from-[#0d141d] to-[#0b1119] p-4 md:p-5'>
          <div className='mb-4 flex items-center justify-between'>
            <div>
              <span className='text-xs font-extrabold tracking-[1.8px] text-[#38d6c7]'>EXECUTION</span>
              <h2 className='mt-1 text-[15px]'>Recent orders</h2>
            </div>
            <span className='text-xs text-[#7f91a5]'>{orders.data?.length ?? 0} total</span>
          </div>
          <div>
            {orders.data?.slice(0, 5).map((order) => (
              <div className='grid grid-cols-[55px_70px_1fr_auto] items-center border-b border-[#17222e] py-2.5 text-xs text-[#7f91a5]' key={order.id}>
                <span className={order.side === 'BUY' ? 'font-black text-xs text-[#4ade80]' : 'font-black text-xs text-[#fb7185]'}>{order.side}</span>
                <b>{order.symbol}</b>
                <span>{order.quantity} shares</span>
                <span className='text-xs text-[#38d6c7]'>{order.status.replaceAll('_', ' ')}</span>
              </div>
            ))}
            {!orders.data?.length && (
              <div className='flex min-h-[100px] flex-col items-center justify-center gap-1.5 text-[#7f91a5]'>
                <CircleDollarSign />
                <strong>No order activity</strong>
                <span>Your {environmentLabel} orders will appear here.</span>
              </div>
            )}
          </div>
        </section>
      </div>
      <Phase5Activity />
    </div>
  )
}
