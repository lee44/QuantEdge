'use client'
import { Bell, Bot, ChartCandlestick, CircleDollarSign, LayoutDashboard, Settings, ShieldCheck, WalletCards, FlaskConical, Compass, Star, ScrollText, PanelLeftClose, PanelLeftOpen, Circle, Info, LogOut, UserRound } from 'lucide-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import Link from 'next/link'
import { usePathname, useRouter } from 'next/navigation'
import { AuthGate } from '@/components/auth-gate'
import { Button } from '@/components/ui/button'
import { ClickTooltip } from '@/components/ui/click-tooltip'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'
import { api } from '@/lib/api'
import { useEffect, useState } from 'react'
const links = [
  ['/', 'Overview', LayoutDashboard],
  ['/markets', 'Markets', ChartCandlestick],
  ['/watchlist', 'Watchlist', Star],
  ['/discover', 'Discover', Compass],
  ['/portfolio', 'Portfolio', WalletCards],
  ['/orders', 'Orders', CircleDollarSign],
  ['/simulations', 'Simulations', FlaskConical],
  ['/bots', 'Trading bots', Bot],
  ['/risk', 'Risk center', ShieldCheck],
  ['/logs', 'Logs', ScrollText],
  ['/notifications', 'Notifications', Bell],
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
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  const [notificationsOpen, setNotificationsOpen] = useState(false)
  const [profileOpen, setProfileOpen] = useState(false)
  const client = useQueryClient()
  const me = useQuery({ queryKey: ['auth', 'me'], queryFn: api.me, retry: false })
  const router = useRouter()
  const logout = useMutation({
    mutationFn: api.logout,
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ['auth'] })
      await client.invalidateQueries({ queryKey: ['me'] })
      setProfileOpen(false)
      router.refresh()
    },
  })
  const account = useQuery({
    queryKey: ['account'],
    queryFn: api.account,
    refetchInterval: pathname === '/' || pathname === '/portfolio' ? 5_000 : false,
  })
  const notifications = useQuery({ queryKey: ['notifications'], queryFn: api.notifications, refetchInterval: 30_000 })
  const unreadNotifications = notifications.data?.filter((item) => !item.read).length ?? 0
  const tradingMode = account.data?.trading_mode === 'LIVE' ? 'Live' : account.data?.trading_mode === 'PAPER' ? 'Paper' : account.data?.trading_mode === 'SIMULATION' ? 'Simulation' : 'Loading environment'
  return (
    <div className={cn('min-h-screen bg-[#070b11] text-[#e9f0f7] md:grid md:transition-[grid-template-columns] md:duration-300 md:ease-in-out', sidebarCollapsed ? 'md:grid-cols-[72px_1fr]' : 'md:grid-cols-[230px_1fr]')}>
      <aside className={cn('sticky top-0 hidden h-screen flex-col overflow-hidden border-r border-[#1d2a38] bg-[#080d14] px-3.5 py-6 md:flex md:transition-[padding] md:duration-300 md:ease-in-out', sidebarCollapsed && 'px-2')}>
        <div className={cn(sidebarCollapsed ? 'group relative mb-8 flex h-9 justify-center px-0' : 'flex items-center gap-3 px-2 pb-8')}>
          <span className={cn('grid size-9 shrink-0 place-items-center rounded-[10px] border border-[#41e3d2] font-black text-[#38d6c7] shadow-[inset_0_0_14px_#38d6c722] transition-opacity duration-200', sidebarCollapsed && 'group-hover:opacity-0')}>
            Q
          </span>
          {!sidebarCollapsed && <div className='min-w-0 animate-in fade-in duration-200'>
            <strong className='block text-base'>QuantEdge</strong>
            <small className='mt-1 block text-xs tracking-[2px] text-[#7f91a5]'>AI TRADING</small>
          </div>}
          <ClickTooltip asChild aria-label={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'} content={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}><Button variant='ghost' size='icon' className={cn('shrink-0 text-[#8da0b3] hover:bg-[#102521] hover:text-[#dffffc]', sidebarCollapsed ? 'pointer-events-none absolute inset-0 m-auto opacity-0 transition-opacity duration-200 group-hover:pointer-events-auto group-hover:opacity-100' : 'ml-auto')} onClick={() => setSidebarCollapsed((collapsed) => !collapsed)} aria-label={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}>
            {sidebarCollapsed ? <PanelLeftOpen className='size-[17px]' /> : <PanelLeftClose className='size-[17px]' />}
          </Button></ClickTooltip>
        </div>
        <nav className='grid gap-1' aria-label='Primary navigation'>
          {links.map(([href, label, Icon]) => (
            <ClickTooltip key={href} asChild disabled={!sidebarCollapsed} aria-label={label} content={label}><Link
              className={cn(
                'flex items-center gap-3 rounded-lg px-3 py-2.5 text-[#8da0b3] transition-colors hover:bg-[#102521] hover:text-[#dffffc]',
                sidebarCollapsed && 'justify-center px-0',
                pathname === href && 'border-l-2 border-[#38d6c7] bg-[#102521] text-[#dffffc]',
              )}
              href={href}
            >
              <Icon className='size-[17px] shrink-0' />
              {!sidebarCollapsed && <span className='min-w-0 flex-1'>{label}</span>}
              {href === '/notifications' && unreadNotifications > 0 && <span className={cn('grid min-h-4 min-w-4 place-items-center rounded-full bg-[#38d6c7] px-1 text-[10px] font-bold text-[#07100f]', sidebarCollapsed && 'absolute right-0 top-0')}>{unreadNotifications > 99 ? '99+' : unreadNotifications}</span>}
            </Link></ClickTooltip>
          ))}
        </nav>
        <div className='mt-auto grid gap-1'>
          <ClickTooltip asChild disabled={!sidebarCollapsed} aria-label='Settings' content='Settings'><Link className={cn('flex items-center gap-3 rounded-lg px-3 py-2.5 text-[#8da0b3] hover:bg-[#102521] hover:text-[#dffffc]', sidebarCollapsed && 'justify-center px-0')} href='/settings'>
            <Settings className='size-[17px] shrink-0' /> {!sidebarCollapsed && 'Settings'}
          </Link></ClickTooltip>
        </div>
      </aside>
      <main className='min-w-0'>
        <header className='sticky top-0 z-[60] flex h-[66px] items-center justify-between border-b border-[#1d2a38] bg-[#080d14]/80 px-4 backdrop-blur-xl md:px-8'>
          <NavbarTickerSearch />
          <div className='flex min-w-0 items-center gap-2 md:gap-5'>
            <span className='hidden text-xs tracking-[1.2px] text-[#aebbc8] md:inline'>
              <i className='mr-2 inline-block size-2 rounded-full bg-[#4ade80]' />
              {tradingMode}
            </span>
            <div className='relative'>
              <Button variant='ghost' size='icon' className='relative text-[#aebbc8] hover:bg-[#102521] hover:text-[#dffffc]' aria-label={`Notifications${unreadNotifications ? `, ${unreadNotifications} unread` : ''}`} aria-expanded={notificationsOpen} aria-controls='notification-popover' onClick={() => setNotificationsOpen((open) => !open)}>
                <Bell className='size-[18px]' />
                {unreadNotifications > 0 && <span className='absolute -right-1 -top-1 grid min-h-4 min-w-4 place-items-center rounded-full bg-[#38d6c7] px-1 text-[10px] font-bold text-[#07100f]'>{unreadNotifications > 99 ? '99+' : unreadNotifications}</span>}
              </Button>
              {notificationsOpen && <div id='notification-popover' role='dialog' aria-label='Recent notifications' className='absolute right-0 top-11 z-50 flex max-h-[min(28rem,75vh)] w-[min(24rem,calc(100vw-2rem))] flex-col overflow-hidden rounded-lg border border-[#1d2a38] bg-[#0a1119] shadow-2xl'>
                <div className='flex items-center justify-between border-b border-[#1d2a38] px-4 py-3'><strong className='text-sm'>Notifications</strong><span className='text-xs text-[#7f91a5]'>{unreadNotifications} unread</span></div>
                <div className='min-h-0 flex-1 overflow-y-auto'>
                  {notifications.isPending && <p className='p-4 text-sm text-[#7f91a5]'>Loading notifications…</p>}
                  {notifications.isError && <p className='p-4 text-sm text-[#fecdd3]' role='alert'>Unable to load notifications.</p>}
                  {notifications.isSuccess && !notifications.data.length && <p className='p-4 text-sm text-[#7f91a5]'>No notifications yet.</p>}
                  {notifications.data?.map((item) => <div key={item.id} className={cn('flex gap-3 border-b border-[#1d2a38] px-4 py-3 last:border-0', !item.read && 'bg-[#0b151c]')}>
                    {item.read ? <Circle className='mt-0.5 size-4 shrink-0 text-[#647587]' /> : <Info className='mt-0.5 size-4 shrink-0 text-[#38d6c7]' />}
                    <div className='min-w-0'><p className='break-words text-sm text-[#e9f0f7]'>{item.message}</p><time className='mt-1 block text-xs text-[#7f91a5]' dateTime={item.created_at}>{new Date(item.created_at).toLocaleString()}</time></div>
                  </div>)}
                </div>
                <Link href='/notifications' onClick={() => setNotificationsOpen(false)} className='border-t border-[#1d2a38] px-4 py-3 text-center text-sm font-medium text-[#38d6c7] hover:bg-[#102521]'>View all notifications</Link>
              </div>}
            </div>
            <div className='relative'>
              <Button variant='ghost' size='icon' aria-label='Account menu' aria-expanded={profileOpen} aria-controls='account-popover' className='size-9 rounded-full bg-[#16302d] text-xs font-extrabold text-[#38d6c7] hover:bg-[#20534c]' onClick={() => setProfileOpen((open) => !open)}>QE</Button>
              {profileOpen && <div id='account-popover' role='dialog' aria-label='Account menu' className='absolute right-0 top-11 z-50 w-64 overflow-hidden rounded-lg border border-[#1d2a38] bg-[#0a1119] shadow-2xl'>
                <div className='flex items-center gap-3 border-b border-[#1d2a38] px-4 py-3'>
                  <span className='grid size-9 shrink-0 place-items-center rounded-full bg-[#16302d] text-[#38d6c7]'><UserRound className='size-4' /></span>
                  <div className='min-w-0'><strong className='block truncate text-sm'>{me.data?.email ?? 'Signed-in account'}</strong><span className='text-xs text-[#7f91a5]'>{me.data?.role ?? 'Account'}</span></div>
                </div>
                <div className='border-b border-[#1d2a38] px-4 py-3'><span className='block text-[10px] font-semibold uppercase tracking-[1.2px] text-[#7f91a5]'>Trading environment</span><span className='mt-1 flex items-center gap-2 text-sm'><i className='inline-block size-2 rounded-full bg-[#4ade80]' />{tradingMode}</span></div>
                <Link href='/settings' onClick={() => setProfileOpen(false)} className='flex items-center gap-3 px-4 py-3 text-sm text-[#aebbc8] hover:bg-[#102521] hover:text-[#dffffc]'><Settings className='size-4' />Settings</Link>
                <button type='button' disabled={logout.isPending} onClick={() => logout.mutate()} className='flex w-full items-center gap-3 border-t border-[#1d2a38] px-4 py-3 text-left text-sm text-[#aebbc8] hover:bg-[#102521] hover:text-[#dffffc] disabled:opacity-50'><LogOut className='size-4' />{logout.isPending ? 'Signing out…' : 'Sign out'}</button>
                {logout.error && <p role='alert' className='px-4 pb-3 text-xs text-[#fecdd3]'>{logout.error.message}</p>}
              </div>}
            </div>
          </div>
        </header>
        {children}
      </main>
    </div>
  )
}

/** Search Alpaca tickers from the shared navigation and open their Markets view.
 *
 * Returns:
 *   Navbar ticker search control.
 */
function NavbarTickerSearch() {
  const router = useRouter()
  const [query, setQuery] = useState('')
  const [searchQuery, setSearchQuery] = useState('')
  const [open, setOpen] = useState(false)
  const [activeSuggestion, setActiveSuggestion] = useState(0)

  useEffect(() => {
    const timer = window.setTimeout(() => setSearchQuery(query.trim().toUpperCase()), 300)
    return () => window.clearTimeout(timer)
  }, [query])

  const assets = useQuery({
    queryKey: ['navbar-alpaca-assets', searchQuery],
    queryFn: () => api.searchAssets(searchQuery),
    enabled: open && searchQuery.length > 0,
    staleTime: 60_000,
  })
  const suggestions = assets.data?.assets ?? []

  const selectAsset = (symbol: string) => {
    setOpen(false)
    setQuery(symbol)
    router.push(`/markets?symbol=${encodeURIComponent(symbol)}`)
  }

  return (
    <div className='relative w-40 min-w-0 sm:w-56'>
      <Input
        aria-label='Search Alpaca tickers from navigation'
        aria-autocomplete='list'
        aria-controls='navbar-ticker-suggestions'
        aria-expanded={open && query.trim().length > 0}
        className='h-9 border-[#1d2a38] bg-[#0a1119] text-sm'
        placeholder='Search tickers'
        role='combobox'
        value={query}
        onFocus={() => setOpen(true)}
        onChange={(event) => {
          setQuery(event.target.value.toUpperCase())
          setActiveSuggestion(0)
          setOpen(true)
        }}
        onKeyDown={(event) => {
          if (event.key === 'Escape') setOpen(false)
          if (event.key === 'ArrowDown' && suggestions.length) {
            event.preventDefault()
            setActiveSuggestion((index) => (index + 1) % suggestions.length)
          }
          if (event.key === 'ArrowUp' && suggestions.length) {
            event.preventDefault()
            setActiveSuggestion((index) => (index - 1 + suggestions.length) % suggestions.length)
          }
          if (event.key === 'Enter' && suggestions.length) {
            event.preventDefault()
            selectAsset(suggestions[activeSuggestion]?.symbol ?? suggestions[0].symbol)
          }
        }}
      />
      {open && query.trim() && (
        <div id='navbar-ticker-suggestions' role='listbox' className='absolute left-0 top-10 z-50 max-h-64 w-full overflow-y-auto rounded-md border border-[#1d2a38] bg-[#0a1119] p-1 shadow-xl'>
          {assets.isFetching && <p className='p-3 text-sm text-[#7f91a5]'>Searching Alpaca assets…</p>}
          {!assets.isFetching && !assets.isError && !suggestions.length && <p className='p-3 text-sm text-[#7f91a5]'>No matching Alpaca tickers.</p>}
          {assets.isError && <p className='p-3 text-sm text-[#fecdd3]'>{assets.error.message}</p>}
          {suggestions.map((asset, index) => (
            <button key={asset.symbol} type='button' role='option' aria-selected={index === activeSuggestion} className={`flex w-full gap-3 rounded px-3 py-2 text-left text-sm hover:bg-[#15302c] ${index === activeSuggestion ? 'bg-[#15302c]' : ''}`} onClick={() => selectAsset(asset.symbol)}>
              <strong className='min-w-16 text-[#38d6c7]'>{asset.symbol}</strong>
              <span className='truncate text-[#a8b7c5]'>{asset.name}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
