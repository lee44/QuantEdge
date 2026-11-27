'use client'
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { AppShell } from '@/components/app-shell'
import { OrderTicket } from '@/components/order-ticket'
import { api } from '@/lib/api'
import { PageHeader, PageLayout, SectionHeading } from '@/components/page-layout'
import { Card, CardContent, CardHeader } from '@/components/ui/card'
export default function OrdersPage() {
  const [symbol, setSymbol] = useState('AAPL')
  const orders = useQuery({ queryKey: ['orders'], queryFn: api.orders, refetchInterval: 5_000 })
  return (
    <AppShell>
      <PageLayout>
        <PageHeader eyebrow='EXECUTION' title='Orders' description='Submit, monitor, and cancel simulated or paper orders.' />
        <div className='grid gap-[13px] lg:grid-cols-[minmax(300px,1fr)_minmax(0,2fr)]'>
          <OrderTicket symbol={symbol} onSymbolChange={setSymbol} />
          <Card>
            <CardHeader>
              <SectionHeading title='Order history' action={<span className='text-xs text-[#7f91a5]'>{orders.data?.length ?? 0} total</span>} />
            </CardHeader>
            <CardContent>
              {orders.data?.map((order) => (
                <div className='grid grid-cols-[55px_70px_1fr_auto] items-center border-b border-[#17222e] py-3 text-xs text-[#7f91a5]' key={order.id}>
                  <span className={order.side === 'BUY' ? 'text-xs font-black text-[#4ade80]' : 'text-xs font-black text-[#fb7185]'}>{order.side}</span>
                  <b className='text-[#e9f0f7]'>{order.symbol}</b>
                  <span>{order.quantity} shares</span>
                  <span className='text-[#38d6c7]'>{order.status.replaceAll('_', ' ')}</span>
                </div>
              ))}
            </CardContent>
          </Card>
        </div>
      </PageLayout>
    </AppShell>
  )
}
