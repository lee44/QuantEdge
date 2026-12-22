'use client'
import { useRef, useState, type KeyboardEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import { AppShell } from '@/components/app-shell'
import { PageSkeleton } from '@/components/page-skeleton'
import { UserManagement } from '@/components/user-management'
import { CredentialsSettings } from '@/components/credentials-settings'
import { TradingEnvironmentSettings } from '@/components/trading-environment-settings'
import { api } from '@/lib/api'
import { PageHeader, PageLayout } from '@/components/page-layout'
import { Button } from '@/components/ui/button'

type SettingsTab = 'general' | 'administration'

/** Render general and admin-only settings in accessible tabs.
 *
 * Returns:
 *   The settings page or its loading skeleton.
 */
export default function SettingsPage() {
  const me = useQuery({ queryKey: ['me'], queryFn: api.me })
  const [selectedTab, setSelectedTab] = useState<SettingsTab>('general')
  const generalTab = useRef<HTMLButtonElement>(null)
  const administrationTab = useRef<HTMLButtonElement>(null)
  const isAdmin = me.data?.role === 'ADMIN'
  const activeTab = isAdmin ? selectedTab : 'general'
  const tradingEnvironment = useQuery({
    queryKey: ['trading-environment', me.data?.id],
    queryFn: api.tradingEnvironment,
    enabled: Boolean(me.data?.id),
  })
  const credentials = useQuery({
    queryKey: ['credentials', me.data?.id],
    queryFn: api.credentials,
    enabled: Boolean(me.data?.id),
  })
  const users = useQuery({
    queryKey: ['users'],
    queryFn: api.users,
    enabled: Boolean(me.data?.id && isAdmin),
  })
  const settingsLoading = me.isPending || tradingEnvironment.isPending || credentials.isPending || (isAdmin && users.isPending)

  /** Move focus and selection between the available settings tabs.
   *
   * Args:
   *   event: Keyboard event on a tab button.
   */
  function handleTabKeyDown(event: KeyboardEvent<HTMLButtonElement>) {
    if (!isAdmin || !['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return
    event.preventDefault()
    const nextTab: SettingsTab = event.key === 'Home' ? 'general' : event.key === 'End' ? 'administration' : activeTab === 'general' ? 'administration' : 'general'
    setSelectedTab(nextTab)
    ;(nextTab === 'general' ? generalTab : administrationTab).current?.focus()
  }

  return (
    <AppShell>
      {settingsLoading ? (
        <PageSkeleton variant='settings' />
      ) : (
        <PageLayout>
          <PageHeader eyebrow='WORKSPACE CONFIGURATION' title='Settings' description='Manage your workspace settings and access.' />
          {isAdmin && (
            <div aria-label='Settings sections' className='mt-[13px] flex gap-2 border-b border-[#2a3b4d] pb-2' role='tablist'>
              <Button
                ref={generalTab}
                id='settings-general-tab'
                type='button'
                role='tab'
                variant={activeTab === 'general' ? 'secondary' : 'ghost'}
                aria-controls='settings-general-panel'
                aria-selected={activeTab === 'general'}
                tabIndex={activeTab === 'general' ? 0 : -1}
                onClick={() => setSelectedTab('general')}
                onKeyDown={handleTabKeyDown}
              >
                General
              </Button>
              <Button
                ref={administrationTab}
                id='settings-administration-tab'
                type='button'
                role='tab'
                variant={activeTab === 'administration' ? 'secondary' : 'ghost'}
                aria-controls='settings-administration-panel'
                aria-selected={activeTab === 'administration'}
                tabIndex={activeTab === 'administration' ? 0 : -1}
                onClick={() => setSelectedTab('administration')}
                onKeyDown={handleTabKeyDown}
              >
                Administration
              </Button>
            </div>
          )}
          {activeTab === 'general' && (
            <div id='settings-general-panel' role={isAdmin ? 'tabpanel' : undefined} aria-labelledby={isAdmin ? 'settings-general-tab' : undefined}>
              {me.data && <TradingEnvironmentSettings userId={me.data.id} />}
              {me.data && <CredentialsSettings userId={me.data.id} />}
            </div>
          )}
          {me.data && isAdmin && activeTab === 'administration' && (
            <div id='settings-administration-panel' role='tabpanel' aria-labelledby='settings-administration-tab'>
              <UserManagement currentUserId={me.data.id} />
            </div>
          )}
        </PageLayout>
      )}
    </AppShell>
  )
}
