import { cn } from '@/lib/utils'

/** Render an animated placeholder for content that has not loaded yet.
 *
 * Args:
 *   className: Optional sizing and shape classes.
 *
 * Returns:
 *   An accessible decorative placeholder.
 */
export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden='true' className={cn('skeleton-shimmer rounded-md bg-[#1d2a38]', className)} />
}
