'use client'

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Bell, CheckCheck, Circle, Info, RefreshCw } from 'lucide-react'
import { AppShell } from '@/components/app-shell'
import { PageHeader, PageLayout } from '@/components/page-layout'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { api } from '@/lib/api'

/** Show recent account notifications and persist read acknowledgements.
 *
 * Returns:
 *   The notifications page.
 */
export default function NotificationsPage() {
  const client = useQueryClient()
  const query = useQuery({ queryKey: ['notifications'], queryFn: api.notifications, refetchInterval: 30_000 })
  const refresh = () => client.invalidateQueries({ queryKey: ['notifications'] })
  const one = useMutation({ mutationFn: api.markNotificationRead, onSuccess: refresh })
  const all = useMutation({ mutationFn: api.markAllNotificationsRead, onSuccess: refresh })
  const unread = (query.data ?? []).filter((item) => !item.read).length

  return <AppShell><PageLayout>
    <PageHeader eyebrow='ACCOUNT ACTIVITY' title='Notifications' description={`${unread} unread notification${unread === 1 ? '' : 's'} from your account activity.`} actions={<div className='flex gap-2'><Button variant='outline' size='sm' onClick={() => void query.refetch()} disabled={query.isFetching}><RefreshCw className={query.isFetching ? 'animate-spin' : ''} /> Refresh</Button><Button size='sm' onClick={() => all.mutate()} disabled={!unread || all.isPending}><CheckCheck /> Mark all read</Button></div>} />
    <Card><CardContent className='p-0'>
      {query.isPending && <p className='p-6 text-sm text-[#7f91a5]'>Loading notifications…</p>}
      {query.isError && <p className='p-6 text-sm text-[#fecdd3]' role='alert'>Unable to load notifications: {query.error.message}</p>}
      {query.isSuccess && !query.data.length && <div className='grid min-h-48 place-items-center text-sm text-[#7f91a5]'><span><Bell className='mx-auto mb-2' />No notifications yet.</span></div>}
      {query.data?.map((item) => <div key={item.id} className={`flex items-start gap-3 border-b border-[#1d2a38] px-5 py-4 last:border-0 ${item.read ? 'opacity-70' : 'bg-[#0b151c]'}`}>
        {item.read ? <Circle className='mt-1 size-4 shrink-0 text-[#647587]' /> : <Info className='mt-1 size-4 shrink-0 text-[#38d6c7]' />}
        <div className='min-w-0 flex-1'><p className='break-words text-sm text-[#e9f0f7]'>{item.message}</p><time className='mt-1 block text-xs text-[#7f91a5]' dateTime={item.created_at}>{new Date(item.created_at).toLocaleString()}</time></div>
        {!item.read && <Button variant='ghost' size='sm' onClick={() => one.mutate(item.id)} disabled={one.isPending}>Mark read</Button>}
      </div>)}
    </CardContent></Card>
  </PageLayout></AppShell>
}
