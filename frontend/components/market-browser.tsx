'use client'

import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { RefreshCw, Search } from 'lucide-react'
import { api } from '@/lib/api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Card, CardContent, CardHeader } from '@/components/ui/card'
import { MarketAssetDetail } from '@/components/market-asset-detail'
import { SectionHeading, emptyStateClass } from '@/components/page-layout'

type MarketBrowserProps = {
  query: string
  onQueryChange: (query: string) => void
  onSelectSymbol: (symbol: string) => void
}

/**
 * Render Alpaca ticker suggestions and the selected ticker's market data.
 *
 * @param query Current search input.
 * @param onQueryChange Updates the search input.
 * @param onSelectSymbol Notifies the page when a ticker is chosen.
 * @returns Markets search and selected ticker display.
 */
export function MarketBrowser({ query, onQueryChange, onSelectSymbol }: MarketBrowserProps) {
  const [selectedAsset, setSelectedAsset] = useState<{ symbol: string; name: string } | null>(null)
  const [searchQuery, setSearchQuery] = useState('')
  const [suggestionsOpen, setSuggestionsOpen] = useState(true)
  const [activeSuggestion, setActiveSuggestion] = useState(0)
  const normalizedQuery = query.trim().toUpperCase()
  useEffect(() => {
    const timer = window.setTimeout(() => setSearchQuery(normalizedQuery), 300)
    return () => window.clearTimeout(timer)
  }, [normalizedQuery])
  const assets = useQuery({
    queryKey: ['alpaca-assets', searchQuery],
    queryFn: () => api.searchAssets(searchQuery),
    enabled: suggestionsOpen && searchQuery.length > 0 && searchQuery === normalizedQuery,
    staleTime: 60_000,
  })
  const suggestions = searchQuery === normalizedQuery ? (assets.data?.assets ?? []) : []
  const showSuggestions = suggestionsOpen && normalizedQuery.length > 0
  /**
   * Choose one Alpaca asset and load market data for that ticker.
   *
   * @param asset Selected Alpaca ticker and company name.
   */
  const selectAsset = (asset: { symbol: string; name: string }) => {
    setSelectedAsset(asset)
    setSuggestionsOpen(false)
    onQueryChange(asset.symbol)
    onSelectSymbol(asset.symbol)
  }
  const market = useQuery({
    queryKey: ['alpaca-market', selectedAsset?.symbol],
    queryFn: () => api.assetMarket(selectedAsset!.symbol),
    enabled: selectedAsset !== null,
    staleTime: 15_000,
    refetchInterval: 30_000,
    retry: false,
  })

  return (
    <Card className='scroll-mt-20' id='markets' aria-labelledby='markets-title'>
      <CardHeader>
        <SectionHeading
          eyebrow='MARKET DATA'
          title='Markets'
          titleId='markets-title'
          action={
            <Button variant='secondary' size='sm' onClick={() => void market.refetch()} disabled={!selectedAsset || market.isFetching}>
              <RefreshCw className={market.isFetching ? 'animate-spin' : ''} /> Refresh data
            </Button>
          }
        />
      </CardHeader>
      <CardContent>
        <div className='relative mb-4'>
          <div className='flex items-center gap-2.5 rounded-md border border-[#1d2a38] bg-[#080d14] px-3'>
            <Search className='size-4 text-[#7f91a5]' />
            <Input
              className='min-w-0 flex-1 border-0 bg-transparent px-0 focus-visible:ring-0'
              aria-label='Search Alpaca tickers'
              aria-controls='alpaca-ticker-suggestions'
              aria-expanded={showSuggestions}
              aria-autocomplete='list'
              role='combobox'
              placeholder='Search ticker or company'
              value={query}
              onFocus={() => { if (!selectedAsset) setSuggestionsOpen(true) }}
              onChange={(event) => {
                setSelectedAsset(null)
                setActiveSuggestion(0)
                setSuggestionsOpen(true)
                onQueryChange(event.target.value.toUpperCase())
              }}
              onKeyDown={(event) => {
                if (event.key === 'Escape') setSuggestionsOpen(false)
                if (!showSuggestions || !suggestions.length) return
                if (event.key === 'ArrowDown') {
                  event.preventDefault()
                  setActiveSuggestion((index) => (index + 1) % suggestions.length)
                }
                if (event.key === 'ArrowUp') {
                  event.preventDefault()
                  setActiveSuggestion((index) => (index - 1 + suggestions.length) % suggestions.length)
                }
                if (event.key === 'Enter') {
                  event.preventDefault()
                  selectAsset(suggestions[activeSuggestion] ?? suggestions[0])
                }
              }}
            />
          </div>
          {showSuggestions && (
            <div id='alpaca-ticker-suggestions' role='listbox' className='absolute z-20 mt-1 max-h-72 w-full overflow-y-auto rounded-md border border-[#1d2a38] bg-[#0a1119] p-1 shadow-xl'>
              {assets.isError && <p className='p-3 text-sm text-[#fecdd3]'>{assets.error.message}</p>}
              {(assets.isFetching || searchQuery !== normalizedQuery) && <p className='p-3 text-sm text-[#7f91a5]'>Searching Alpaca assets…</p>}
              {!assets.isFetching && !assets.isError && searchQuery === normalizedQuery && !suggestions.length && <p className='p-3 text-sm text-[#7f91a5]'>No matching Alpaca tickers.</p>}
              {suggestions.map((asset, index) => (
                <button
                  key={asset.symbol}
                  type='button'
                  role='option'
                  aria-selected={index === activeSuggestion}
                  className={`flex w-full gap-3 rounded px-3 py-2 text-left text-sm hover:bg-[#15302c] ${index === activeSuggestion ? 'bg-[#15302c]' : ''}`}
                  onClick={() => selectAsset(asset)}
                >
                  <strong className='min-w-20 text-[#38d6c7]'>{asset.symbol}</strong>
                  <span className='truncate text-[#a8b7c5]'>{asset.name}</span>
                </button>
              ))}
            </div>
          )}
        </div>
        {!selectedAsset && !showSuggestions && <div className={emptyStateClass}><Search /><strong className='text-[#a8b7c5]'>Search for a ticker to load its data</strong></div>}
        {selectedAsset && (
          <MarketAssetDetail
            symbol={selectedAsset.symbol}
            name={selectedAsset.name}
            data={market.data}
            error={market.isError ? market.error.message : undefined}
            loading={market.isFetching}
          />
        )}
      </CardContent>
    </Card>
  )
}
