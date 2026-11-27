import { AppShell } from '@/components/app-shell'
import { Phase5Panel } from '@/components/phase5-panel'
import { Phase5Activity } from '@/components/phase5-activity'
import { PageHeader, PageLayout } from '@/components/page-layout'
export default function StrategiesPage() {
  return (
    <AppShell>
      <PageLayout>
        <PageHeader eyebrow='RESEARCH' title='Strategies' description='Research and advisory tools are isolated from execution.' />
        <Phase5Panel />
        <Phase5Activity />
      </PageLayout>
    </AppShell>
  )
}
