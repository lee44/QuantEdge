import Link from 'next/link'
import { PageHeader, PageLayout } from '@/components/page-layout'

/** Render the static Strategies placeholder.
 *
 * Returns:
 *   The page without client API requests.
 */
export default function StrategiesPage() {
  return (
    <main className='min-h-screen bg-[#070b11] text-[#e9f0f7]'>
      <PageLayout>
        <Link className='text-sm text-[#38d6c7] hover:underline' href='/' prefetch={false}>← Back to dashboard</Link>
        <PageHeader eyebrow='RESEARCH' title='Strategies' description='Strategy research is paused for now.' />
      </PageLayout>
    </main>
  )
}
