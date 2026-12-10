'use client'

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '@/lib/api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Card, CardContent, CardHeader } from '@/components/ui/card'
import { SectionHeading, fieldLabelClass } from '@/components/page-layout'

type OrderTicketProps = {
  symbol: string
  onSymbolChange: (symbol: string) => void
  onSubmitted?: () => void
}

/** Render an order form for the active trading environment.
 *
 * Args:
 *   symbol: The selected market symbol.
 *   onSymbolChange: Updates the selected symbol.
 *   onSubmitted: Called after a risk approved submission.
 *
 * Returns:
 *   The order ticket form.
 */
export function OrderTicket({ symbol, onSymbolChange, onSubmitted }: OrderTicketProps) {
  const client = useQueryClient()
  const account = useQuery({ queryKey: ['account'], queryFn: api.account })
  const [side, setSide] = useState<'BUY' | 'SELL'>('BUY')
  const [quantity, setQuantity] = useState('1')
  const [orderType, setOrderType] = useState<'MARKET' | 'LIMIT'>('MARKET')
  const [limitPrice, setLimitPrice] = useState('')
  const [message, setMessage] = useState<string | null>(null)
  const [idempotencyKey, setIdempotencyKey] = useState(() => crypto.randomUUID())
  const quote = useQuery({ queryKey: ['quote', symbol], queryFn: () => api.quote(symbol), enabled: symbol.length > 0 })
  const order = useMutation({
    mutationFn: () => api.submitOrder({ symbol, side, quantity, order_type: orderType, ...(orderType === 'LIMIT' ? { limit_price: limitPrice } : {}) }, idempotencyKey),
    onSuccess: (result) => {
      setMessage(result.risk_approved ? `Order ${result.order.status.toLowerCase()}.` : result.risk_reasons.join(' · '))
      if (result.order.status !== 'UNKNOWN') setIdempotencyKey(crypto.randomUUID())
      void client.invalidateQueries({ queryKey: ['account'] })
      void client.invalidateQueries({ queryKey: ['orders'] })
      if (result.risk_approved) onSubmitted?.()
    },
    onError: (error: Error) => setMessage(error.message),
  })
  const estimate = Number(quantity || 0) * Number(orderType === 'LIMIT' ? limitPrice : side === 'BUY' ? quote.data?.ask : quote.data?.bid)
  const validLimit = orderType !== 'LIMIT' || (Number.isFinite(Number(limitPrice)) && Number(limitPrice) > 0)
  const mode = account.data?.trading_mode

  return (
    <Card className='lg:row-span-2' aria-labelledby='ticket-title'>
      <CardHeader>
        <SectionHeading
          eyebrow={mode === 'LIVE' ? 'LIVE EXECUTION' : mode === 'PAPER' ? 'PAPER EXECUTION' : 'SIMULATED EXECUTION'}
          title='Order ticket'
          titleId='ticket-title'
          action={<span className='rounded-full bg-[#16351f] px-2 py-1 text-xs leading-tight text-[#4ade80]'>Risk online</span>}
        />
      </CardHeader>
      <CardContent>
        <div className='mb-4 grid grid-cols-2 rounded-md bg-[#080d14] p-1' role='group' aria-label='Order side'>
          <Button variant={side === 'BUY' ? 'secondary' : 'ghost'} size='sm' onClick={() => setSide('BUY')}>
            Buy
          </Button>
          <Button variant={side === 'SELL' ? 'secondary' : 'ghost'} size='sm' onClick={() => setSide('SELL')}>
            Sell
          </Button>
        </div>
        <label className={fieldLabelClass}>
          Symbol
          <Input className='mt-2' value={symbol} onChange={(e) => onSymbolChange(e.target.value.toUpperCase())} maxLength={10} />
        </label>
        <div className='flex justify-between text-xs text-[#7f91a5]'>
          <span>
            Bid <strong className='ml-1 text-[#e9f0f7]'>${quote.data?.bid ?? '—'}</strong>
          </span>
          <span>
            Ask <strong className='ml-1 text-[#e9f0f7]'>${quote.data?.ask ?? '—'}</strong>
          </span>
        </div>
        <label className={fieldLabelClass}>
          Quantity
          <Input className='mt-2' type='number' min='0.000001' step='1' value={quantity} onChange={(e) => setQuantity(e.target.value)} />
        </label>
        <div className={fieldLabelClass}>
          <span id='order-type-label'>Order type</span>
          <Select value={orderType} onValueChange={(value: 'MARKET' | 'LIMIT') => setOrderType(value)}>
            <SelectTrigger className='mt-2' aria-labelledby='order-type-label'><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value='MARKET'>Market</SelectItem>
              <SelectItem value='LIMIT'>Limit</SelectItem>
            </SelectContent>
          </Select>
        </div>
        {orderType === 'LIMIT' && <label className={fieldLabelClass}>
          Limit price
          <span className='relative mt-2 block'><span className='pointer-events-none absolute inset-y-0 left-3 flex items-center text-sm text-[#7f91a5]'>$</span><Input className='pl-7' type='number' min='0.0001' step='0.0001' value={limitPrice} onChange={(e) => setLimitPrice(e.target.value)} /></span>
        </label>}
        <div className='mt-4 flex justify-between border-t border-[#1d2a38] pt-3 text-xs text-[#7f91a5]'>
          <span>Estimated value</span>
          <strong className='text-[#e9f0f7]'>${Number.isFinite(estimate) ? estimate.toLocaleString(undefined, { maximumFractionDigits: 2 }) : '—'}</strong>
        </div>
        <Button className='mt-4 w-full' variant={side === 'BUY' ? 'default' : 'secondary'} disabled={account.isPending || account.isError || order.isPending || !quote.data || !validLimit || !(Number(quantity) > 0)} onClick={() => order.mutate()}>
          {order.isPending ? 'Validating…' : `Review & ${side.toLowerCase()}`}
        </Button>
        <p className='mt-3 text-xs leading-5 text-[#647587]'>All orders pass centralized risk controls. {mode === 'LIVE' ? 'Live orders can execute using real funds.' : mode === 'PAPER' ? 'Paper orders use your Alpaca paper account.' : 'Simulated fills do not represent market execution.'} Quote source: {quote.data?.source ?? 'unavailable'}.</p>
        {message && (
          <div className='my-2 rounded-md border border-[#38d6c744] bg-[#102421] p-3 text-xs text-[#b9fff7]' role='status'>
            {message}
          </div>
        )}
      </CardContent>
    </Card>
  )
}
