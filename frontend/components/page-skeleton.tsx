import type { ReactNode } from 'react'
import { Skeleton } from '@/components/ui/skeleton'

type PageSkeletonVariant = 'dashboard' | 'table' | 'settings' | 'risk' | 'portfolio' | 'discover' | 'bots' | 'simulations' | 'markets'

/** Render a loading placeholder that follows the selected route's layout.
 *
 * Args:
 *   variant: Page layout or embedded content layout to mirror.
 *
 * Returns:
 *   An accessible, animated loading placeholder.
 */
export function PageSkeleton({ variant = 'dashboard' }: { variant?: PageSkeletonVariant }) {
  if (variant === 'table') return <TableSkeleton />
  if (variant === 'discover') return <DiscoverSkeleton />
  if (variant === 'bots') return <BotsSkeleton />
  if (variant === 'simulations') return <SimulationSkeleton />

  return <Shell>{variant === 'settings' ? <SettingsSkeleton /> : variant === 'risk' ? <RiskSkeleton /> : variant === 'portfolio' ? <PortfolioSkeleton /> : variant === 'markets' ? <MarketsSkeleton /> : <DashboardSkeleton />}</Shell>
}

function DashboardSkeleton() {
  return <><HeaderSkeleton action /><Skeleton className='h-16 rounded-[10px]' /><div className='grid grid-cols-2 gap-[13px]'>{Array.from({ length: 4 }, (_, index) => <Skeleton key={index} className='h-[108px] rounded-[10px]' />)}</div><div className='grid gap-[13px] lg:grid-cols-[minmax(0,2fr)_minmax(300px,1fr)]'><Skeleton className='h-[330px] rounded-[10px]' /><Skeleton className='h-[330px] rounded-[10px]' /></div></>
}

function TableSkeleton() {
  return <div role='status' aria-label='Loading table' className='space-y-3'><span className='sr-only'>Loading table…</span><div className='overflow-hidden rounded-md border border-[#1d2a38]'><Skeleton className='h-10 rounded-none' />{Array.from({ length: 7 }, (_, index) => <div key={index} className='grid grid-cols-[1.5fr_.55fr_1fr_1fr_1fr_1fr_.7fr] gap-3 border-t border-[#17222e] p-3'><Skeleton className='h-4' /><Skeleton className='h-4' /><Skeleton className='h-4' /><Skeleton className='h-4' /><Skeleton className='h-4' /><Skeleton className='h-4' /><Skeleton className='ml-auto h-8 w-16 rounded-md' /></div>)}</div></div>
}

function DiscoverSkeleton() {
  return <div role='status' aria-label='Loading discovery results' className='grid gap-5 xl:grid-cols-2'><span className='sr-only'>Loading discovery results…</span><DiscoveryCard rows={4} /><DiscoveryCard rows={4} /><DiscoveryCard rows={5} wide /></div>
}

function DiscoveryCard({ rows, wide = false }: { rows: number; wide?: boolean }) {
  return <div className={`rounded-[10px] border border-[#1d2a38] p-5 ${wide ? 'xl:col-span-2' : ''}`}><div className='space-y-2 border-b border-[#1d2a38] pb-4'><Skeleton className='h-5 w-36' /><Skeleton className='h-3 w-72 max-w-full' /></div><div className='divide-y divide-[#1d2a38]'>{Array.from({ length: rows }, (_, index) => <div key={index} className='flex items-center justify-between gap-4 py-4'><div className='min-w-0 flex-1 space-y-2'><Skeleton className='h-4 w-20' /><Skeleton className='h-3 w-3/4' /><Skeleton className='h-3 w-32' /></div><div className='w-20 space-y-2'><Skeleton className='h-4 w-full' /><Skeleton className='h-3 w-3/4' /></div></div>)}</div></div>
}

function BotsSkeleton() {
  return <div role='status' aria-label='Loading bots' className='space-y-3'><span className='sr-only'>Loading bots…</span>{Array.from({ length: 4 }, (_, index) => <div key={index} className='grid grid-cols-[minmax(100px,1fr)_minmax(160px,2fr)_auto_auto] items-center gap-3 border-b border-[#17222e] py-3'><Skeleton className='h-4' /><Skeleton className='h-4' /><Skeleton className='h-6 w-20 rounded-full' /><Skeleton className='h-8 w-16 rounded-md' /></div>)}</div>
}

function SimulationSkeleton() {
  return <div role='status' aria-label='Loading simulation history' className='space-y-2'><span className='sr-only'>Loading simulation history…</span>{Array.from({ length: 5 }, (_, index) => <div key={index} className='flex items-center justify-between gap-3 rounded-md border border-[#1d2a38] p-3'><div className='min-w-0 flex-1 space-y-2'><Skeleton className='h-4 w-48 max-w-full' /><Skeleton className='h-3 w-72 max-w-full' /><Skeleton className='h-3 w-56 max-w-full' /></div><Skeleton className='h-8 w-24 rounded-md' /></div>)}</div>
}

function SettingsSkeleton() {
  return <><HeaderSkeleton /><div className='mt-[13px] flex gap-2 border-b border-[#2a3b4d] pb-2'><Skeleton className='h-9 w-20 rounded-md' /><Skeleton className='h-9 w-32 rounded-md' /></div><div className='mt-5 space-y-5'><Skeleton className='h-32 rounded-[10px]' /><Skeleton className='h-64 rounded-[10px]' /></div></>
}

function RiskSkeleton() {
  return <><HeaderSkeleton action /><div className='rounded-[10px] border border-[#1d2a38] p-5'><div className='mb-5 flex items-center justify-between'><Skeleton className='h-5 w-40' /><Skeleton className='size-5 rounded-full' /></div><Skeleton className='h-4 w-3/4 max-w-full' /></div></>
}

function PortfolioSkeleton() {
  return <><HeaderSkeleton /><div className='mt-4 grid gap-3 sm:grid-cols-3'>{Array.from({ length: 3 }, (_, index) => <Skeleton key={index} className='h-20 rounded-lg' />)}</div><Skeleton className='mt-6 h-[250px] rounded-[10px]' /></>
}

function MarketsSkeleton() {
  return <div className='flex min-h-[calc(100vh-5rem)] flex-col justify-center'><div className='mx-auto mb-8 space-y-3 text-center'><Skeleton className='mx-auto h-3 w-32' /><Skeleton className='mx-auto h-10 w-72 max-w-full' /></div><Skeleton className='h-12 rounded-[10px]' /><Skeleton className='mt-5 h-[520px] rounded-[10px]' /></div>
}

function HeaderSkeleton({ action = false }: { action?: boolean }) {
  return <div className='mb-6 flex items-start justify-between gap-4 md:items-end'><div className='space-y-2'><Skeleton className='h-3 w-40' /><Skeleton className='h-8 w-64 max-w-full' /><Skeleton className='h-4 w-96 max-w-full' /></div>{action && <Skeleton className='h-9 w-36 shrink-0 rounded-md' />}</div>
}

function Shell({ children }: { children: ReactNode }) {
  return <div role='status' aria-label='Loading page' className='mx-auto max-w-[1500px] space-y-5 p-4 md:p-[34px]'><span className='sr-only'>Loading page…</span>{children}</div>
}
