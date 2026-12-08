import { Skeleton } from '@/components/ui/skeleton'

/** Render a page-shaped loading state shared by workspace routes.
 *
 * Returns:
 *   An animated header, summary cards, and content placeholders.
 */
export function PageSkeleton() {
  return (
    <div role='status' aria-label='Loading page' className='mx-auto max-w-[1500px] space-y-5 p-4 md:p-[34px]'>
      <span className='sr-only'>Loading page…</span>
      <div className='space-y-3'>
        <Skeleton className='h-3 w-32' />
        <Skeleton className='h-8 w-56 max-w-full' />
        <Skeleton className='h-4 w-80 max-w-full' />
      </div>
      <div className='grid gap-[13px] sm:grid-cols-2 lg:grid-cols-4'>
        {Array.from({ length: 4 }, (_, index) => <Skeleton key={index} className='h-28 rounded-[10px]' />)}
      </div>
      <div className='grid gap-[13px] lg:grid-cols-[minmax(0,2fr)_minmax(280px,1fr)]'>
        <Skeleton className='h-80 rounded-[10px]' />
        <Skeleton className='h-80 rounded-[10px]' />
      </div>
    </div>
  )
}
