'use client'
import { Fragment, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { AppShell } from '@/components/app-shell'
import { PageSkeleton } from '@/components/page-skeleton'
import { OrderTicket } from '@/components/order-ticket'
import { api } from '@/lib/api'
import { PageHeader, PageLayout, SectionHeading } from '@/components/page-layout'
import { Card, CardContent, CardHeader } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { ChevronDown, ChevronRight } from 'lucide-react'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'

/** Render account order history and open the order ticket on demand.
 *
 * Returns:
 *   The Orders page.
 */
export default function OrdersPage() {
  const [symbol, setSymbol] = useState('AAPL')
  const [orderDialogOpen, setOrderDialogOpen] = useState(false)
  const [expandedOrderId, setExpandedOrderId] = useState<string | null>(null)
  const account = useQuery({ queryKey: ['account'], queryFn: api.account })
  const mode = account.data?.trading_mode?.toUpperCase()
  const connected = mode === 'PAPER' || mode === 'LIVE'
  const orders = useQuery({ queryKey: ['orders', 'simulation'], queryFn: api.orders, enabled: mode === 'SIMULATION', refetchInterval: 5_000 })
  const connectedOrders = useQuery({ queryKey: ['orders', mode], queryFn: api.connectedOrderHistory, enabled: connected, refetchInterval: 15_000 })
  const history = connected ? connectedOrders : orders
  return (
    <AppShell>
      <PageLayout>
        <PageHeader eyebrow='EXECUTION' title='Orders' description='Submit and monitor orders in your active trading environment.' />
        <div className='mb-4 flex justify-end'>
          <Dialog open={orderDialogOpen} onOpenChange={setOrderDialogOpen}>
            <DialogTrigger asChild><Button>Order</Button></DialogTrigger>
            <DialogContent>
              <DialogHeader>
                <DialogTitle>Place an order</DialogTitle>
                <DialogDescription>Review the quote and submit an order through the active trading environment.</DialogDescription>
              </DialogHeader>
              <OrderTicket symbol={symbol} onSymbolChange={setSymbol} onSubmitted={() => setOrderDialogOpen(false)} />
            </DialogContent>
          </Dialog>
        </div>
        <Card>
          <CardHeader>
              <SectionHeading title={connected ? `Alpaca ${mode === 'LIVE' ? 'live' : 'paper'} order history` : 'Simulation order history'} action={<span className='text-xs text-[#7f91a5]'>{history.data?.length ?? 0} total</span>} />
          </CardHeader>
          <CardContent>
            {(account.isPending || history.isPending) && <PageSkeleton variant='table' />}
            {account.isError && <p className='text-sm text-[#fb7185]' role='alert'>{account.error.message}</p>}
            {history.isError && <p className='text-sm text-[#fb7185]' role='alert'>{history.error.message}</p>}
            {history.isSuccess && history.data.length === 0 && <p className='text-sm text-[#7f91a5]'>No orders found.</p>}
            {history.data && history.data.length > 0 && (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Submitted</TableHead>
                    <TableHead>Side</TableHead>
                    <TableHead>Symbol</TableHead>
                    <TableHead>Quantity</TableHead>
                    <TableHead>Type</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead><span className='sr-only'>Details</span></TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {history.data.map((order) => {
                const submittedAt = 'submitted_at' in order ? order.submitted_at : order.created_at
                const expanded = expandedOrderId === order.id
                return (
                  <Fragment key={order.id}>
                    <TableRow className='text-xs text-[#7f91a5]'>
                      <TableCell className='whitespace-nowrap'>{submittedAt ? new Date(submittedAt).toLocaleString() : 'Time unavailable'}</TableCell>
                      <TableCell className={order.side === 'BUY' ? 'font-black text-[#4ade80]' : 'font-black text-[#fb7185]'}>{order.side}</TableCell>
                      <TableCell className='font-bold text-[#e9f0f7]'>{order.symbol}</TableCell>
                      <TableCell className='whitespace-nowrap'>{order.quantity} shares</TableCell>
                      <TableCell className='whitespace-nowrap'>{order.order_type.replaceAll('_', ' ')}</TableCell>
                      <TableCell className='whitespace-nowrap text-[#38d6c7]'>{order.status.replaceAll('_', ' ')}</TableCell>
                      <TableCell className='text-right'>
                        <Button variant='ghost' size='sm' aria-expanded={expanded} aria-label={`${expanded ? 'Hide' : 'Show'} details for ${order.symbol} order`} onClick={() => setExpandedOrderId(expanded ? null : order.id)}>
                          {expanded ? <ChevronDown /> : <ChevronRight />} Details
                        </Button>
                      </TableCell>
                    </TableRow>
                    {expanded && (
                      <TableRow>
                        <TableCell colSpan={7}>
                          <dl className='grid gap-x-6 gap-y-2 rounded-md bg-[#080d14] p-4 text-xs sm:grid-cols-2 lg:grid-cols-3'>
                        <div><dt className='text-[#7f91a5]'>Filled quantity</dt><dd className='mt-1 text-[#e9f0f7]'>{order.filled_quantity} shares</dd></div>
                        <div><dt className='text-[#7f91a5]'>Average fill price</dt><dd className='mt-1 text-[#e9f0f7]'>{order.filled_average_price ? `$${order.filled_average_price}` : '—'}</dd></div>
                        {'limit_price' in order && order.limit_price && <div><dt className='text-[#7f91a5]'>Limit price</dt><dd className='mt-1 text-[#e9f0f7]'>${order.limit_price}</dd></div>}
                        <div><dt className='text-[#7f91a5]'>Order ID</dt><dd className='mt-1 break-all text-[#e9f0f7]'>{order.id}</dd></div>
                        <div><dt className='text-[#7f91a5]'>Client order ID</dt><dd className='mt-1 break-all text-[#e9f0f7]'>{order.client_order_id || '—'}</dd></div>
                        {'broker_order_id' in order && order.broker_order_id && <div><dt className='text-[#7f91a5]'>Broker order ID</dt><dd className='mt-1 break-all text-[#e9f0f7]'>{order.broker_order_id}</dd></div>}
                        {'rejection_reason' in order && order.rejection_reason && <div><dt className='text-[#7f91a5]'>Rejection reason</dt><dd className='mt-1 text-[#fb7185]'>{order.rejection_reason}</dd></div>}
                          </dl>
                        </TableCell>
                      </TableRow>
                    )}
                  </Fragment>
                )
                  })}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>
      </PageLayout>
    </AppShell>
  )
}
