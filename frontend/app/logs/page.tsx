'use client'

import { useState } from 'react'
import { AlertTriangle, CheckCircle2, Info, RefreshCw } from 'lucide-react'
import { useQuery } from '@tanstack/react-query'
import { AppShell } from '@/components/app-shell'
import { PageHeader, PageLayout } from '@/components/page-layout'
import { PageSkeleton } from '@/components/page-skeleton'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { api } from '@/lib/api'

type LogEntry = Awaited<ReturnType<typeof api.audit>>[number]

const isError = (entry: LogEntry) => /error|fail|reject|denied|unavailable/i.test(`${entry.event_type} ${entry.detail ?? ''}`)

function LogIcon({ entry }: { entry: LogEntry }) {
  if (isError(entry)) return <AlertTriangle className='mt-0.5 size-4 shrink-0 text-[#fb7185]' />
  if (/success|fill|approved|created|login/i.test(entry.event_type)) return <CheckCircle2 className='mt-0.5 size-4 shrink-0 text-[#4ade80]' />
  return <Info className='mt-0.5 size-4 shrink-0 text-[#38d6c7]' />
}

/** Render the authenticated user's application activity and error history.
 *
 * Returns:
 *   The Logs page.
 */
export default function LogsPage() {
  const [showErrorsOnly, setShowErrorsOnly] = useState(false)
  const logs = useQuery({ queryKey: ['audit', 200], queryFn: () => api.audit(200), refetchInterval: 10_000 })
  const entries = (logs.data ?? []).filter((entry) => !showErrorsOnly || isError(entry))

  return (
    <AppShell>
      <PageLayout>
        <PageHeader eyebrow='OBSERVABILITY' title='Logs' description='Application activity, decisions, and errors for your account.' />
        <div className='mb-4 flex flex-wrap items-center justify-between gap-3'>
          <Button variant={showErrorsOnly ? 'secondary' : 'outline'} size='sm' onClick={() => setShowErrorsOnly((value) => !value)}>
            <AlertTriangle /> {showErrorsOnly ? 'Show all activity' : 'Errors only'}
          </Button>
          <Button variant='ghost' size='sm' onClick={() => void logs.refetch()} disabled={logs.isFetching}>
            <RefreshCw className={logs.isFetching ? 'animate-spin' : ''} /> Refresh
          </Button>
        </div>
        <Card>
          <CardContent className='p-0'>
            {logs.isPending && <PageSkeleton variant='table' />}
            {logs.isError && <div className='p-6 text-sm text-[#fecdd3]' role='alert'>Unable to load logs: {logs.error.message}</div>}
            {logs.isSuccess && entries.length === 0 && <div className='p-6 text-sm text-[#7f91a5]'>{showErrorsOnly ? 'No errors have been recorded.' : 'No application activity has been recorded yet.'}</div>}
            {entries.length > 0 && <div className='divide-y divide-[#1d2a38]'>
              {entries.map((entry) => {
                const error = isError(entry)
                return <div key={entry.id} className='flex gap-3 px-5 py-4'>
                  <LogIcon entry={entry} />
                  <div className='min-w-0 flex-1'>
                    <div className='flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1'>
                      <p className={error ? 'font-medium text-[#fecdd3]' : 'font-medium text-[#e9f0f7]'}>{entry.event_type.replaceAll('.', ' ').replaceAll('_', ' ')}</p>
                      <time className='text-xs text-[#7f91a5]' dateTime={entry.created_at}>{new Date(entry.created_at).toLocaleString()}</time>
                    </div>
                    {entry.detail && <p className='mt-1 break-words text-sm text-[#aebbc8]'>{entry.detail}</p>}
                    {entry.resource_id && <p className='mt-1 truncate font-mono text-xs text-[#61758a]'>Resource: {entry.resource_id}</p>}
                  </div>
                </div>
              })}
            </div>}
          </CardContent>
        </Card>
      </PageLayout>
    </AppShell>
  )
}
