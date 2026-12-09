'use client'
import { useQuery } from '@tanstack/react-query'
import { LoaderCircle, WalletCards } from 'lucide-react'
import { useState } from 'react'
import { AppShell } from '@/components/app-shell'
import { PageSkeleton } from '@/components/page-skeleton'
import { Phase5Panel } from '@/components/phase5-panel'
import { api } from '@/lib/api'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
const money = (value?: string) => (value ? Number(value).toLocaleString('en-US', { style: 'currency', currency: 'USD' }) : '—')

/**
 * Show the persisted position research status on its Portfolio row.
 *
 * Args:
 *   symbol: Open position ticker.
 *   onAnalyze: Opens the research controls for this position.
 *
 * Returns:
 *   A button that shows progress while position research is active.
 */
function PortfolioAnalyzeButton({ symbol, onAnalyze }: { symbol: string; onAnalyze: () => void }) {
  const jobs = useQuery({
    queryKey: ['research-jobs', symbol, true],
    queryFn: () => api.tradingAgentsJobs(symbol, true),
    refetchInterval: (query) => query.state.data?.some((job) => job.status === 'QUEUED' || job.status === 'RUNNING') ? 3000 : false,
  })
  const analyzing = jobs.data?.some((job) => job.status === 'QUEUED' || job.status === 'RUNNING') ?? false

  return (
    <Button type='button' size='sm' variant='secondary' onClick={onAnalyze} aria-label={`${symbol}: ${analyzing ? 'Analyzing, open reports' : 'Analyze'}`}>
      {analyzing && <LoaderCircle aria-hidden='true' className='size-4 animate-spin' />}
      {analyzing ? 'Analyzing…' : 'Analyze'}
    </Button>
  )
}

/**
 * Render account positions with access to position-aware research.
 *
 * Returns:
 *   The Portfolio page.
 */
export default function PortfolioPage() {
  const account = useQuery({ queryKey: ['account'], queryFn: api.account, refetchInterval: 5_000 })
  const [researchSymbol, setResearchSymbol] = useState<string | null>(null)
  return (
    <AppShell>
      {account.isPending ? <PageSkeleton variant='portfolio' /> : (
      <div className='mx-auto max-w-[1500px] p-4 md:p-[34px]'>
        <div className='mb-6'>
          <span className='text-xs font-extrabold tracking-[1.8px] text-[#38d6c7]'>HOLDINGS</span>
          <h1 className='my-1.5 text-[28px]'>Portfolio</h1>
          <p className='text-[#7f91a5]'>Review positions, market value, and unrealized performance.</p>
          {account.data && (
            <div className='mt-4 grid gap-3 sm:grid-cols-3'>
              <div className='rounded-lg border border-[#1d2a38] bg-[#0d141d] p-3'><span className='text-xs text-[#7f91a5]'>Equity</span><div className='mt-1 text-lg font-semibold'>{money(account.data.equity)}</div></div>
              <div className='rounded-lg border border-[#1d2a38] bg-[#0d141d] p-3'><span className='text-xs text-[#7f91a5]'>Cash</span><div className='mt-1 text-lg font-semibold'>{money(account.data.cash)}</div></div>
              <div className='rounded-lg border border-[#1d2a38] bg-[#0d141d] p-3'><span className='text-xs text-[#7f91a5]'>Trading account</span><div className='mt-1 text-lg font-semibold'>{account.data.trading_mode === 'LIVE' ? 'Alpaca Live' : account.data.trading_mode === 'PAPER' ? 'Alpaca Paper' : 'Simulation'}</div></div>
            </div>
          )}
        </div>
        <section className='min-h-[250px] overflow-auto rounded-[10px] border border-[#1d2a38] bg-gradient-to-br from-[#0d141d] to-[#0b1119] p-5'>
          {account.data?.positions.length ? (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Symbol</TableHead>
                  <TableHead>Quantity</TableHead>
                  <TableHead>Avg. entry</TableHead>
                  <TableHead>Market value</TableHead>
                  <TableHead>P&amp;L</TableHead>
                  <TableHead>Buy, Sell, or Hold</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {account.data.positions.map((position) => (
                  <TableRow key={position.symbol}>
                    <TableCell>
                      <b>{position.symbol}</b>
                    </TableCell>
                    <TableCell>{position.quantity}</TableCell>
                    <TableCell>{money(position.average_entry_price)}</TableCell>
                    <TableCell>{money(position.market_value)}</TableCell>
                    <TableCell className={Number(position.unrealized_pl) >= 0 ? 'text-[#4ade80]' : 'text-[#fb7185]'}>{money(position.unrealized_pl)}</TableCell>
                    <TableCell><PortfolioAnalyzeButton symbol={position.symbol} onAnalyze={() => setResearchSymbol(position.symbol)} /></TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          ) : (
            <div className='flex min-h-[150px] flex-col items-center justify-center gap-2 text-[#7f91a5]'>
              <WalletCards />
              <strong className='text-[#a8b7c5]'>No open positions</strong>
              <span className='text-xs'>{account.data?.trading_mode === 'PAPER' || account.data?.trading_mode === 'LIVE' ? 'No open positions in the connected Alpaca account.' : 'Submit a simulated buy order to begin.'}</span>
            </div>
          )}
        </section>
        <Dialog open={researchSymbol !== null} onOpenChange={(open) => { if (!open) setResearchSymbol(null) }}>
          <DialogContent className='max-w-2xl'>
            <DialogHeader>
              <DialogTitle>Buy, Sell, or Hold: {researchSymbol}</DialogTitle>
              <DialogDescription>Run TradingAgents with your current position, then open the full report. Research does not place an order.</DialogDescription>
            </DialogHeader>
            {researchSymbol && <Phase5Panel key={researchSymbol} symbol={researchSymbol} includePosition />}
          </DialogContent>
        </Dialog>
      </div>
      )}
    </AppShell>
  )
}
