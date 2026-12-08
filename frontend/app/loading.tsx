import { AppShell } from '@/components/app-shell'
import { PageSkeleton } from '@/components/page-skeleton'

/** Render the workspace skeleton during route transitions.
 *
 * Returns:
 *   The loading state within the application shell.
 */
export default function Loading() {
  return <AppShell><PageSkeleton /></AppShell>
}
