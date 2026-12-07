'use client'

import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from '@/lib/api'
import { Input } from '@/components/ui/input'
import { Button } from '@/components/ui/button'
import { MarketAssetDetail } from '@/components/market-asset-detail'
import { Phase5Panel } from '@/components/phase5-panel'

type MarketBrowserProps = {
  query: string
  onQueryChange: (query: string) => void
  onSelectSymbol: (symbol: string) => void
  selectedSymbol: string | null
}

/**
 * Render Alpaca ticker suggestions and the selected ticker's market data.
 *
 * Args:
 *   query: Current search input.
 *   onQueryChange: Updates the search input.
 *   onSelectSymbol: Notifies the page when a ticker is chosen.
 *   selectedSymbol: Selected ticker to restore after navigation.
 *
 * Returns:
 *   Markets search and selected ticker display.
 */
export function MarketBrowser({ query, onQueryChange, onSelectSymbol, selectedSymbol }: MarketBrowserProps) {
  const [selectedAsset, setSelectedAsset] = useState<{ symbol: string; name: string } | null>(null)
  const [searchQuery, setSearchQuery] = useState('')
  const [suggestionsOpen, setSuggestionsOpen] = useState(false)
  const [activeSuggestion, setActiveSuggestion] = useState(0)
  useEffect(() => {
    if (selectedSymbol) {
      setSelectedAsset((current) => current?.symbol === selectedSymbol ? current : { symbol: selectedSymbol, name: selectedSymbol })
    }
  }, [selectedSymbol])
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
  /** Select the exact ticker match, or the first matching suggestion. */
  const submitSearch = () => {
    const asset = suggestions.find((item) => item.symbol === normalizedQuery) ?? suggestions[0]
    if (asset) selectAsset(asset)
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
    <div className='scroll-mt-20' id='markets' aria-label='Ticker search and market details'>
      <div className={selectedSymbol ? 'relative z-30 w-full' : 'mx-auto w-full max-w-5xl'}>
        <div className={selectedSymbol ? 'flex w-full flex-wrap items-center justify-end gap-2' : ''}>
          {selectedSymbol && <Phase5Panel key={selectedSymbol} symbol={selectedSymbol} />}
          <div className={selectedSymbol ? 'w-64 max-w-full' : 'w-full'}>
            <div className='relative w-full'>
              <div className={`flex items-center gap-2 rounded-md border border-[#1d2a38] bg-[#080d14] pl-4 pr-1 shadow-lg ${selectedSymbol ? 'h-9' : 'h-12'}`}>
                <Input
                  className={`h-full min-w-0 flex-1 border-0 bg-transparent px-0 focus-visible:ring-0 ${selectedSymbol ? 'text-sm' : 'text-base'}`}
                  aria-label='Search Alpaca tickers'
                  aria-controls='alpaca-ticker-suggestions'
                  aria-expanded={showSuggestions}
                  aria-autocomplete='list'
                  role='combobox'
                  placeholder='Search ticker or company'
                  value={query}
                  onFocus={() => {
                    if (!selectedSymbol || normalizedQuery !== selectedSymbol) setSuggestionsOpen(true)
                  }}
                  onChange={(event) => {
                    if (!selectedSymbol) setSelectedAsset(null)
                    setActiveSuggestion(0)
                    setSuggestionsOpen(true)
                    onQueryChange(event.target.value.toUpperCase())
                  }}
                  onKeyDown={(event) => {
                    if (event.key === 'Escape') setSuggestionsOpen(false)
                    if (event.key === 'Enter' && selectedAsset) return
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
                {!selectedSymbol && (
                  <Button type='button' size='sm' className='shrink-0' onClick={submitSearch} disabled={!showSuggestions || !suggestions.length}>
                    Search
                  </Button>
                )}
              </div>
              {showSuggestions && (
                <div
                  id='alpaca-ticker-suggestions'
                  role='listbox'
                  className='absolute z-20 mt-1 max-h-72 w-full overflow-y-auto rounded-md border border-[#1d2a38] bg-[#0a1119] p-1 shadow-xl'
                >
                  {assets.isError && <p className='p-3 text-sm text-[#fecdd3]'>{assets.error.message}</p>}
                  {(assets.isFetching || searchQuery !== normalizedQuery) && <p className='p-3 text-sm text-[#7f91a5]'>Searching Alpaca assets…</p>}
                  {!assets.isFetching && !assets.isError && searchQuery === normalizedQuery && !suggestions.length && (
                    <p className='p-3 text-sm text-[#7f91a5]'>No matching Alpaca tickers.</p>
                  )}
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
          </div>
        </div>
      </div>
      <div className='mt-8 motion-safe:animate-in motion-safe:fade-in motion-safe:slide-in-from-bottom-2 motion-safe:duration-500'>
        {selectedAsset && (
          <MarketAssetDetail
            symbol={selectedAsset.symbol}
            name={selectedAsset.name}
            data={market.data}
            error={market.isError ? market.error.message : undefined}
            loading={market.isFetching}
          />
        )}
      </div>
    </div>
  )
}
