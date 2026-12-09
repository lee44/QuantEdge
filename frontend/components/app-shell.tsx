'use client'
import { Bell, Bot, ChartCandlestick, CircleDollarSign, LayoutDashboard, Settings, ShieldCheck, WalletCards, FlaskConical, Compass } from 'lucide-react'
import { useQuery } from '@tanstack/react-query'
import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { AuthGate } from '@/components/auth-gate'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { api } from '@/lib/api'
const links = [
  ['/', 'Overview', LayoutDashboard],
  ['/markets', 'Markets', ChartCandlestick],
  ['/discover', 'Discover', Compass],
  ['/portfolio', 'Portfolio', WalletCards],
  ['/orders', 'Orders', CircleDollarSign],
  ['/simulations', 'Simulations', FlaskConical],
  ['/bots', 'Trading bots', Bot],
  ['/risk', 'Risk center', ShieldCheck],
] as const
/** Wrap authenticated pages in the shared navigation.
 *
 * Args:
 *   children: Page content.
 *
 * Returns:
 *   Authenticated application shell.
 */
export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <AuthGate>
      <AuthenticatedShell>{children}</AuthenticatedShell>
    </AuthGate>
  )
}
/** Show the server-confirmed trading mode in navigation.
 *
 * Args:
 *   children: Page content.
 *
 * Returns:
 *   Navigation and current page.
 */
function AuthenticatedShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname()
  const account = useQuery({
    queryKey: ['account'],
    queryFn: api.account,
    refetchInterval: pathname === '/' || pathname === '/portfolio' ? 5_000 : false,
  })
  const tradingMode = account.data?.trading_mode === 'LIVE' ? 'Live' : account.data?.trading_mode === 'PAPER' ? 'Paper' : account.data?.trading_mode === 'SIMULATION' ? 'Simulation' : 'Loading environment'
  return (
    <div className='min-h-screen bg-[#070b11] text-[#e9f0f7] md:grid md:grid-cols-[230px_1fr] lg:grid-cols-[230px_1fr]'>
      <aside className='sticky top-0 hidden h-screen flex-col border-r border-[#1d2a38] bg-[#080d14] px-3.5 py-6 md:flex lg:px-3.5'>
        <div className='flex items-center gap-3 px-2 pb-8 lg:px-2'>
          <span className='grid size-9 place-items-center rounded-[10px] border border-[#41e3d2] font-black text-[#38d6c7] shadow-[inset_0_0_14px_#38d6c722]'>Q</span>
          <div className='lg:block md:hidden'>
            <strong className='block text-base'>QuantEdge</strong>
            <small className='mt-1 block text-xs tracking-[2px] text-[#7f91a5]'>AI TRADING</small>
          </div>
        </div>
        <nav className='grid gap-1' aria-label='Primary navigation'>
          {links.map(([href, label, Icon]) => (
            <Link
              key={href}
              className={cn(
                'flex items-center gap-3 rounded-lg px-3 py-2.5 text-[#8da0b3] transition-colors hover:bg-[#102521] hover:text-[#dffffc] md:justify-center lg:justify-start',
                pathname === href && 'border-l-2 border-[#38d6c7] bg-[#102521] text-[#dffffc]',
              )}
              href={href}
            >
              <Icon className='size-[17px] shrink-0' />
              <span className='md:hidden lg:inline'>{label}</span>
            </Link>
          ))}
        </nav>
        <div className='mt-auto md:hidden lg:block'>
          <Link className='flex items-center gap-3 rounded-lg px-3 py-2.5 text-[#8da0b3] hover:bg-[#102521] hover:text-[#dffffc]' href='/settings'>
            <Settings className='size-[17px]' /> Settings
          </Link>
        </div>
      </aside>
      <main className='min-w-0'>
        <header className='sticky top-0 z-10 flex h-[66px] items-center justify-end border-b border-[#1d2a38] bg-[#080d14]/80 px-4 backdrop-blur-xl md:px-8'>
          <div className='flex items-center gap-2 md:gap-5'>
            <span className='hidden text-xs tracking-[1.2px] text-[#aebbc8] md:inline'>
              <i className='mr-2 inline-block size-2 rounded-full bg-[#4ade80]' />
              {tradingMode}
            </span>
            <Button variant='ghost' size='icon' aria-label='Notifications'>
              <Bell />
            </Button>
            <div className='grid size-8 place-items-center rounded-full bg-[#16302d] text-xs font-extrabold text-[#38d6c7]'>QE</div>
          </div>
        </header>
        {children}
      </main>
    </div>
  )
}
