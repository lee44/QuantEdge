'use client'
import { useEffect, useState } from 'react'
import { AppShell } from '@/components/app-shell'
import { MarketBrowser } from '@/components/market-browser'
export default function MarketsPage() {
  const [query, setQuery] = useState('')
  useEffect(() => setQuery(new URLSearchParams(window.location.search).get('symbol') ?? ''), [])
  return (
    <AppShell>
      <div className='mx-auto max-w-[1500px] p-4 md:p-[34px]'>
        <div className='mb-6'>
          <span className='text-xs font-extrabold tracking-[1.8px] text-[#38d6c7]'>MARKET DATA</span>
          <h1 className='my-1.5 text-[28px]'>Markets</h1>
          <p className='text-[#7f91a5]'>Explore Alpaca asset details, IEX prices, and recent market history.</p>
        </div>
        <MarketBrowser query={query} onQueryChange={setQuery} onSelectSymbol={() => undefined} />
      </div>
    </AppShell>
  )
}
