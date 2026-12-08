'use client'
import { useQuery } from '@tanstack/react-query'
import { AppShell } from '@/components/app-shell'
import { PageSkeleton } from '@/components/page-skeleton'
import { UserManagement } from '@/components/user-management'
import { api } from '@/lib/api'
import { PageHeader, PageLayout } from '@/components/page-layout'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'

/** Render account settings after the current user has loaded.
 *
 * Returns:
 *   The settings page or its loading skeleton.
 */
export default function SettingsPage() {
  const me = useQuery({ queryKey: ['me'], queryFn: api.me })
  return <AppShell>{me.isPending ? <PageSkeleton /> : <PageLayout>
    <PageHeader eyebrow='WORKSPACE CONFIGURATION' title='Settings' description='Manage your account and administrative controls.' />
    {me.data?.role === 'ADMIN' && <UserManagement currentUserId={me.data.id} />}
    <Card className='mt-[13px]'><CardHeader><CardTitle>Environment</CardTitle></CardHeader><CardContent><p className='text-xs text-[#7f91a5]'>Simulation is enabled by default. Brokerage secrets remain server-side and live trading is not available from the frontend.</p></CardContent></Card>
  </PageLayout>}</AppShell>
}
