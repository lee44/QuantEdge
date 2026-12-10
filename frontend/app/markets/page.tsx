'use client'
import { useEffect, useState } from 'react'
import { useSearchParams } from 'next/navigation'
import { AppShell } from '@/components/app-shell'
import { MarketBrowser } from '@/components/market-browser'
import { PageSkeleton } from '@/components/page-skeleton'

/**
 * Restore the last market ticker and render the Markets workspace.
 *
 * Returns:
 *   The Markets page with its selected ticker.
 */
export default function MarketsPage() {
  const searchParams = useSearchParams()
  const [query, setQuery] = useState('')
  const [selectedSymbol, setSelectedSymbol] = useState<string | null>(null)
  const [hydrated, setHydrated] = useState(false)
  useEffect(() => {
    const stored = searchParams.get('symbol') ?? window.sessionStorage.getItem('quantedge:last-market-symbol')
    if (stored && /^[A-Za-z0-9][A-Za-z0-9.\-]{0,19}$/.test(stored)) {
      setQuery(stored.toUpperCase())
      setSelectedSymbol(stored.toUpperCase())
    }
    setHydrated(true)
  }, [searchParams])
  /**
   * Remember the selected ticker so an active research job is easy to reopen.
   *
   * Args:
   *   symbol: Selected market ticker.
   */
  const selectSymbol = (symbol: string) => {
    setSelectedSymbol(symbol)
    window.sessionStorage.setItem('quantedge:last-market-symbol', symbol)
    window.history.replaceState(null, '', `/markets?symbol=${encodeURIComponent(symbol)}`)
  }
  return (
    <AppShell>
      {!hydrated ? <PageSkeleton variant='markets' /> :
      <div className={`mx-auto max-w-[1500px] px-4 py-8 transition-all duration-500 md:px-[34px] md:py-12 ${selectedSymbol ? 'min-h-0' : 'flex min-h-[calc(100vh-5rem)] flex-col justify-center'}`}>
        {!selectedSymbol && <header className='mx-auto mb-8 text-center'>
          <p className='mb-3 text-xs font-semibold uppercase tracking-[0.24em] text-[#7f91a5]'>
            Market intelligence
          </p>
          <h1 className='text-3xl font-semibold tracking-tight text-white md:text-5xl'>
            Explore the markets
          </h1>
        </header>}

        <div className='animate-in fade-in slide-in-from-bottom-2 duration-500'>
          <MarketBrowser query={query} onQueryChange={setQuery} onSelectSymbol={selectSymbol} selectedSymbol={selectedSymbol} />
        </div>
      </div>}
    </AppShell>
  )
}
