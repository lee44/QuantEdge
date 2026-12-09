'use client'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Octagon, ShieldCheck } from 'lucide-react'
import { AppShell } from '@/components/app-shell'
import { PageSkeleton } from '@/components/page-skeleton'
import { api } from '@/lib/api'
import { Button } from '@/components/ui/button'
import { PageHeader, PageLayout, SectionHeading } from '@/components/page-layout'
import { Card, CardContent, CardHeader } from '@/components/ui/card'

/** Render risk controls after account state has loaded.
 *
 * Returns:
 *   The risk page or its loading skeleton.
 */
export default function RiskPage() {
  const client = useQueryClient()
  const account = useQuery({ queryKey: ['account'], queryFn: api.account })
  const kill = useMutation({ mutationFn: api.setKillSwitch, onSuccess: () => void client.invalidateQueries() })
  return <AppShell>{account.isPending ? <PageSkeleton variant='risk' /> : <PageLayout>
    <PageHeader eyebrow='SAFETY CONTROLS' title='Risk center' description='Review account state and control simulated order intake.' actions={<Button variant='secondary' onClick={() => kill.mutate(true)} disabled={kill.isPending}><Octagon /> Activate kill switch</Button>} />
    <Card><CardHeader><SectionHeading title='Trading safeguards' action={<ShieldCheck />} /></CardHeader><CardContent><p className='text-xs text-[#7f91a5]'>Every order is validated by the centralized risk service before submission. Current positions: {account.data?.positions.length ?? 0} / 10.</p></CardContent></Card>
  </PageLayout>}</AppShell>
}
