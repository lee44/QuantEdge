'use client'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CircleDollarSign, Octagon, ShieldCheck } from 'lucide-react'
import { AppShell } from '@/components/app-shell'
import { Phase5Activity } from '@/components/phase5-activity'
import { api } from '@/lib/api'
const money = (value?: string) => (value ? Number(value).toLocaleString('en-US', { style: 'currency', currency: 'USD' }) : '—')
export default function OverviewPage() {
    return (
        <AppShell>
            <Overview />
        </AppShell>
    )
}
function Overview() {
    const client = useQueryClient()
    const account = useQuery({ queryKey: ['account'], queryFn: api.account, refetchInterval: 5_000 })
    const orders = useQuery({ queryKey: ['orders'], queryFn: api.orders, refetchInterval: 5_000 })
    const kill = useMutation({ mutationFn: api.setKillSwitch, onSuccess: () => void client.invalidateQueries() })
    const pnl = (account.data?.positions ?? []).reduce((sum, position) => sum + Number(position.unrealized_pl), 0)
    const isPaper = account.data?.trading_mode === 'PAPER'
    const environmentLabel = isPaper ? 'paper trading' : 'simulation'
    return (
        <div className='workspace'>
            <div className='title-row'>
                <div>
                    <span className='eyebrow'>TRADING WORKSPACE</span>
                    <h1>Good morning, Trader.</h1>
                    <p>Here is your {environmentLabel} portfolio and execution activity.</p>
                </div>
                <button className='kill' onClick={() => kill.mutate(true)} disabled={kill.isPending}>
                    <Octagon /> Activate kill switch
                </button>
            </div>
            <div className='simulation-banner'>
                <ShieldCheck />
                <div>
                    <strong>{isPaper ? 'Alpaca paper trading environment' : 'Safe simulation environment'}</strong>
                    <span>{isPaper ? 'Orders use paper credentials and no real funds.' : 'No real funds or brokerage credentials are in use.'}</span>
                </div>
                <span className='tag'>{isPaper ? 'PAPER DATA' : 'SIMULATED DATA'}</span>
            </div>
            {account.isError && <div className='error'>The API is unavailable. Start the backend and retry.</div>}
            <div className='metrics'>
                <article>
                    <span>Account equity</span>
                    <strong>{money(account.data?.equity)}</strong>
                    <small>{isPaper ? 'Paper account balance' : 'Simulated balance'}</small>
                </article>
                <article>
                    <span>Buying power</span>
                    <strong>{money(account.data?.buying_power)}</strong>
                    <small>Cash only · no margin</small>
                </article>
                <article>
                    <span>Unrealized P&amp;L</span>
                    <strong className={pnl >= 0 ? 'positive' : 'negative'}>{money(String(pnl))}</strong>
                    <small>Open positions</small>
                </article>
                <article>
                    <span>Risk utilization</span>
                    <strong>{account.data?.positions.length ?? 0} / 10</strong>
                    <small>Active positions</small>
                </article>
            </div>
            <div className='dashboard-grid'>
                <section className='panel chart-panel'>
                    <div className='panel-heading'>
                        <div>
                            <span className='eyebrow'>PORTFOLIO</span>
                            <h2>Equity overview</h2>
                        </div>
                    </div>
                    <div className='chart-placeholder'>
                        <svg viewBox='0 0 800 220' preserveAspectRatio='none'>
                            <path d='M0 190 C80 180 90 150 160 155 S250 110 320 125 S410 80 480 95 S570 40 640 55 S730 15 800 22' />
                        </svg>
                        <span>Equity history begins after your first snapshot</span>
                    </div>
                </section>
                <section className='panel activity-panel'>
                    <div className='panel-heading'>
                        <div>
                            <span className='eyebrow'>EXECUTION</span>
                            <h2>Recent orders</h2>
                        </div>
                        <span>{orders.data?.length ?? 0} total</span>
                    </div>
                    <div className='order-list'>
                        {orders.data?.slice(0, 5).map((order) => (
                            <div key={order.id}>
                                <span className={`side ${order.side.toLowerCase()}`}>{order.side}</span>
                                <b>{order.symbol}</b>
                                <span>{order.quantity} shares</span>
                                <span className='order-status'>{order.status.replaceAll('_', ' ')}</span>
                            </div>
                        ))}
                        {!orders.data?.length && (
                            <div className='empty compact'>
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
