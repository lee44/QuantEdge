'use client'
import { useEffect, useState } from 'react'
import { AppShell } from '@/components/app-shell'
import { MarketBrowser } from '@/components/market-browser'
export default function MarketsPage() {
  const [query, setQuery] = useState('')
  const [selectedSymbol, setSelectedSymbol] = useState<string | null>(null)
  useEffect(() => setQuery(new URLSearchParams(window.location.search).get('symbol') ?? ''), [])
  return (
    <AppShell>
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
          <MarketBrowser query={query} onQueryChange={setQuery} onSelectSymbol={setSelectedSymbol} selectedSymbol={selectedSymbol} />
        </div>
      </div>
    </AppShell>
  )
}
