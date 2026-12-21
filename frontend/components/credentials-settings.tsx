'use client'

import { useEffect, useState, type FormEvent } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api, type CredentialName, type ResearchProvider } from '@/lib/api'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'

const groups: Array<{ title: string; description: string; fields: Array<{ name: CredentialName; label: string; help: string }> }> = [
  { title: 'Paper trading', description: 'Connects only to your Alpaca paper account when Paper becomes available.', fields: [
    { name: 'alpaca_paper_api_key', label: 'Alpaca paper API key', help: 'Use a key from your paper account.' },
    { name: 'alpaca_paper_secret_key', label: 'Alpaca paper secret key', help: 'Use the matching paper secret key.' },
  ] },
  { title: 'Live trading', description: 'Live orders use real money. The backend must explicitly enable this mode.', fields: [
    { name: 'alpaca_live_api_key', label: 'Alpaca live API key', help: 'Use a key from your live account.' },
    { name: 'alpaca_live_secret_key', label: 'Alpaca live secret key', help: 'Use the matching live secret key.' },
  ] },
  { title: 'Research', description: 'OpenAI is optional for TradingAgents reports.', fields: [] },
  { title: 'Market data', description: 'Used for Alpaca ticker search, charts, Discover, and forecasts.', fields: [] },
]

type CredentialFieldProps = {
  name: CredentialName
  label: string
  help: string
  configured: boolean
  userId: string
  inputType?: 'password' | 'text'
  placeholder?: string
  initialValue?: string
}

/** Edit one credential or non-secret research setting.
 *
 * Args:
 *   name: Server credential identifier.
 *   label: Visible input label.
 *   help: Description of the integration using this secret.
 *   configured: Whether this user has saved the secret.
 *   userId: Signed-in user ID used to scope status cache entries.
 *   inputType: Text for non-secret settings or password for secrets.
 *   placeholder: Example shown before a value is entered.
 *   initialValue: Saved non-secret setting shown for editing.
 *
 * Returns:
 *   A credential editor row.
 */
function CredentialField({ name, label, help, configured, userId, inputType = 'password', placeholder, initialValue = '' }: CredentialFieldProps) {
  const client = useQueryClient()
  const [value, setValue] = useState(initialValue)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')

  /** Save the entered value and discard it from the form after the request.
   *
   * Args:
   *   event: Credential form submission.
   *
   * Returns:
   *   A promise resolved after the save attempt.
   */
  async function save(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault()
    if (!value.trim()) return
    setBusy(true)
    setMessage('')
    try {
      await api.saveCredential(name, value.trim())
      await client.invalidateQueries({ queryKey: ['credentials', userId] })
      await client.invalidateQueries({ queryKey: ['trading-environment', userId] })
      setMessage(`${label} saved.`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Unable to save credential.')
    } finally {
      if (inputType === 'password') setValue('')
      setBusy(false)
    }
  }

  /** Remove this user's saved credential.
   *
   * Returns:
   *   A promise resolved after the removal attempt.
   */
  async function remove(): Promise<void> {
    setBusy(true)
    setMessage('')
    try {
      await api.removeCredential(name)
      await client.invalidateQueries({ queryKey: ['credentials', userId] })
      await client.invalidateQueries({ queryKey: ['trading-environment', userId] })
      setValue('')
      setMessage(`${label} removed.`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Unable to remove credential.')
    } finally {
      setBusy(false)
    }
  }

  return <div className='py-2 first:pt-0 last:pb-0'>
    <div className='mb-2 flex flex-wrap items-center justify-between gap-2'>
      <label className='text-sm font-medium' htmlFor={`credential-${name}`}>{label}</label>
    </div>
    <p className='mb-3 text-xs text-[#7f91a5]'>{help}</p>
    <form className='flex flex-wrap gap-2' onSubmit={save}>
      <Input id={`credential-${name}`} className='min-w-[220px] flex-1' type={inputType} autoComplete='off' value={value} onChange={(event) => setValue(event.target.value)} placeholder={configured ? '••••••••••••' : placeholder ?? (inputType === 'text' ? 'Enter value' : 'Enter key')} disabled={busy} aria-describedby={`credential-${name}-hint`} />
      <Button type='submit' disabled={busy || !value.trim()}>{busy ? 'Saving…' : configured ? 'Replace' : 'Save'}</Button>
      {configured && <Button type='button' variant='outline' disabled={busy} onClick={() => void remove()}>Remove</Button>}
    </form>
    <p id={`credential-${name}-hint`} className='sr-only'>{inputType === 'password' ? 'Saved secrets are never displayed here.' : 'Saved setting can be edited here.'}</p>
    {message && <p className='mt-2 text-xs text-[#d7e2ec]' role='status'>{message}</p>}
  </div>
}

/** Show signed-in user's integration credentials and their configured status.
 *
 * Args:
 *   userId: Signed-in user ID used to scope status cache entries.
 *
 * Returns:
 *   Credential settings card.
 */
export function CredentialsSettings({ userId }: { userId: string }) {
  const client = useQueryClient()
  const status = useQuery({ queryKey: ['credentials', userId], queryFn: api.credentials })
  const [marketDataSource, setMarketDataSource] = useState<'paper' | 'live'>(() => {
    if (typeof window === 'undefined') return 'paper'
    return window.localStorage.getItem('quantedge-market-data-source') === 'live' ? 'live' : 'paper'
  })
  const [researchProvider, setResearchProvider] = useState<ResearchProvider>(() => {
    if (typeof window === 'undefined') return 'openai'
    const saved = window.localStorage.getItem(`quantedge-research-provider-${userId}`)
    return saved === 'ollama' || saved === 'lm_studio' ? saved : 'openai'
  })
  const [providerError, setProviderError] = useState('')
  const [providerBusy, setProviderBusy] = useState(false)
  const [marketDataDownloadBusy, setMarketDataDownloadBusy] = useState(false)
  const [marketDataDownloadError, setMarketDataDownloadError] = useState('')

  useEffect(() => {
    if (!status.data || typeof window === 'undefined') return
    if (status.data.research_provider_value) {
      setResearchProvider(status.data.research_provider_value)
      return
    }
    const saved = window.localStorage.getItem(`quantedge-research-provider-${userId}`)
    const initialProvider = saved === 'lm_studio' ? 'lm_studio' : saved === 'ollama' || saved === 'local' ? 'ollama' : 'openai'
    setResearchProvider(initialProvider)
    void api.saveCredential('research_provider', initialProvider).then(() =>
      client.invalidateQueries({ queryKey: ['credentials', userId] })).catch(() =>
      setProviderError('Could not save the research provider. Select it again.'))
  }, [status.data, userId, client])

  /** Persist the research provider choice for the signed-in user.
   *
   * Args:
   *   value: Research provider family selected in Settings.
   *
   * Returns:
   *   A promise resolved after the selection is saved for the user.
   */
  async function changeResearchProvider(value: ResearchProvider): Promise<void> {
    setProviderBusy(true)
    setProviderError('')
    try {
      await api.saveCredential('research_provider', value)
      setResearchProvider(value)
      window.localStorage.setItem(`quantedge-research-provider-${userId}`, value)
      await client.invalidateQueries({ queryKey: ['credentials', userId] })
    } catch (error) {
      setProviderError(error instanceof Error ? error.message : 'Unable to save research provider.')
    } finally {
      setProviderBusy(false)
    }
  }

  async function changeMarketDataSource(value: 'paper' | 'live'): Promise<void> {
    setMarketDataSource(value)
    window.localStorage.setItem('quantedge-market-data-source', value)
    await api.saveCredential('alpaca_market_data_source', value)
    await client.invalidateQueries({ queryKey: ['credentials', userId] })
  }

  /** Download the public parquet archive into the backend's configured data directory.
   *
   * Returns:
   *   Nothing; credential status is refreshed after a successful download.
   */
  async function downloadMarketDataArchive(): Promise<void> {
    setMarketDataDownloadBusy(true)
    setMarketDataDownloadError('')
    try {
      await api.downloadMarketDataArchive()
      await client.invalidateQueries({ queryKey: ['credentials', userId] })
    } catch (error) {
      setMarketDataDownloadError(error instanceof Error ? error.message : 'Unable to download market data.')
    } finally {
      setMarketDataDownloadBusy(false)
    }
  }

  return <Card className='mt-[13px]'>
    <CardHeader><div><CardTitle>Integration credentials</CardTitle><CardDescription className='mt-1'>These keys belong to your account. Saved values are never shown again.</CardDescription></div></CardHeader>
    <CardContent>
      {status.isPending && <p className='text-xs text-[#7f91a5]'>Loading credential status…</p>}
      {status.isError && <p className='text-xs text-[#fecdd3]' role='alert'>Unable to load credential status. Try reloading Settings.</p>}
      {status.data && groups.map((group) => <section className='mt-4 rounded-lg border border-[#26384a] bg-[#101b27] p-4 first:mt-0' key={group.title} aria-label={group.title}>
        <div className='border-b border-[#26384a] pb-3'>
          <h3 className='text-xs font-semibold uppercase tracking-[0.14em] text-[#d7e2ec]'>{group.title}</h3>
          <p className='mt-1 text-xs text-[#8fa2b5]'>{group.description}</p>
        </div>
        {group.title === 'Market data' && <div className='mt-4 max-w-xs'>
          <div className='mb-4 rounded-md border border-[#26384a] bg-[#0b131d] p-3'>
            <p className='text-sm font-medium'>Historical price data</p>
            <p className='mt-1 text-xs text-[#8fa2b5]'>{status.data.market_data_archive_available ? 'Historical stock prices are ready for simulations without using Alpaca.' : 'Download historical stock prices to run simulations without relying on Alpaca data access. The file is saved by the backend.'}</p>
            <Button className='mt-3' type='button' disabled={marketDataDownloadBusy} onClick={() => void downloadMarketDataArchive()}>
              {marketDataDownloadBusy ? 'Downloading historical prices…' : status.data.market_data_archive_available ? 'Download historical prices again' : 'Download historical prices'}
            </Button>
            {marketDataDownloadError && <p className='mt-2 text-xs text-[#fecdd3]' role='alert'>{marketDataDownloadError}</p>}
          </div>
          <label className='mb-2 block text-sm font-medium' htmlFor='market-data-source'>Use credentials from</label>
          <Select value={marketDataSource} onValueChange={(value: 'paper' | 'live') => void changeMarketDataSource(value)}>
            <SelectTrigger id='market-data-source'><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value='paper'>Paper account (default)</SelectItem>
              <SelectItem value='live'>Live account</SelectItem>
            </SelectContent>
          </Select>
          <p className='mt-2 text-xs text-[#7f91a5]'>Enter the selected account&apos;s keys below. This does not change the trading environment.</p>
        </div>}
        {group.title === 'Research' && <div className='mt-4'>
          <CredentialField
            name='tauric_api_key'
            label='Tauric API key'
            help='Available for Tauric research integrations.'
            configured={status.data.tauric_api_key}
            userId={userId}
          />
          <div className='max-w-xs mb-3'>
            <label className='mb-2 block text-sm font-medium' htmlFor='research-provider'>Research model</label>
            <Select value={researchProvider} disabled={providerBusy} onValueChange={(value: ResearchProvider) => void changeResearchProvider(value)}>
              <SelectTrigger id='research-provider'><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value='openai'>OpenAI API</SelectItem>
                <SelectItem value='ollama'>Ollama (local)</SelectItem>
                <SelectItem value='lm_studio'>LM Studio (local)</SelectItem>
              </SelectContent>
            </Select>
            {providerError && <p role='alert' className='mt-2 text-xs text-[#fecdd3]'>{providerError}</p>}
          </div>
          <div className='mt-1'>
            {researchProvider === 'openai' && <CredentialField
              name='openai_api_key'
              label='OpenAI API key'
              help='Needed when using OpenAI for TradingAgents research.'
              configured={status.data.openai_api_key}
              userId={userId}
            />}
            {researchProvider !== 'openai' && <>
              {researchProvider === 'ollama' && <CredentialField
                key={`ollama-url-${status.data.local_llm_host_value ?? ''}`}
                name='local_llm_host'
                label='Ollama URL'
                help='Address reachable from the QuantEdge backend container. For Ollama on your LAN, enter http://192.168.1.111:11434. The backend uses its /v1 API.'
                configured={status.data.local_llm_host}
                userId={userId}
                inputType='text'
                placeholder='http://192.168.1.111:11434'
                initialValue={status.data.local_llm_host_value ?? ''}
              />}
              {researchProvider === 'lm_studio' && <p className='mb-3 text-xs text-[#7f91a5]'>The LM Studio server address is configured on the backend.</p>}
              <CredentialField
                key={researchProvider}
                name={researchProvider === 'ollama' ? 'ollama_model' : 'lm_studio_model'}
                label={researchProvider === 'ollama' ? 'Ollama model ID' : 'LM Studio model ID'}
                help='Enter the exact model ID served by the selected local server.'
                configured={status.data[researchProvider === 'ollama' ? 'ollama_model' : 'lm_studio_model']}
                userId={userId}
                inputType='text'
                placeholder={researchProvider === 'ollama' ? 'e.g. qwen3:8b' : 'e.g. google/gemma-4-e4b'}
                initialValue={researchProvider === 'ollama' ? status.data.ollama_model_value ?? status.data.local_llm_model_value ?? '' : status.data.lm_studio_model_value ?? status.data.local_llm_model_value ?? ''}
              />
            </>}
          </div>
        </div>}
        {group.fields.map((field) => {
          const name = group.title === 'Market data'
            ? marketDataSource === 'paper'
              ? field.name === 'alpaca_api_key' ? 'alpaca_paper_api_key' : 'alpaca_paper_secret_key'
              : field.name === 'alpaca_api_key' ? 'alpaca_live_api_key' : 'alpaca_live_secret_key'
            : field.name
          return <CredentialField key={`${marketDataSource}-${field.name}`} {...field} name={name} configured={status.data[name]} userId={userId} />
        })}
      </section>)}
      <p className='mt-4 text-xs text-[#7f91a5]'>Simulation works without these keys. Saving credentials does not switch your trading environment.</p>
    </CardContent>
  </Card>
}
