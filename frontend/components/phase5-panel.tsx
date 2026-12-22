'use client'

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useId, useState } from 'react'
import { ChevronDown } from 'lucide-react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { api, type ResearchJob } from '@/lib/api'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'

const moneyForResearch = (value?: string) => value === undefined ? '—' : Number(value).toLocaleString('en-US', { style: 'currency', currency: 'USD' })

/**
 * Render a Markdown report section with a preview when its source is long.
 *
 * Args:
 *   title: Section heading.
 *   content: Markdown returned by TradingAgents.
 *
 * Returns:
 *   A styled report section with an expand control when needed.
 */
function ResearchSection({ title, content }: { title: string; content: string }) {
  const [expanded, setExpanded] = useState(false)
  const contentId = useId()
  const isLong = content.length > 1200 || content.split('\n').length > 24

  return (
    <section className='rounded-lg border border-white/10 p-3'>
      <div className='flex items-center justify-between gap-3'>
        <h3 className='font-semibold'>{title}</h3>
        {isLong && (
          <Button
            type='button'
            variant='ghost'
            size='sm'
            aria-controls={contentId}
            aria-expanded={expanded}
            onClick={() => setExpanded((current) => !current)}
          >
            {expanded ? 'Show less' : 'Show more'}
          </Button>
        )}
      </div>
      <div className='relative'>
        <div id={contentId} className={`research-markdown mt-3 ${isLong && !expanded ? 'max-h-72 overflow-hidden' : ''}`}>
          <ReactMarkdown remarkPlugins={[remarkGfm]}>{content}</ReactMarkdown>
        </div>
        {isLong && !expanded && <div aria-hidden='true' className='pointer-events-none absolute inset-x-0 bottom-0 h-16 bg-gradient-to-t from-[#0d141d] to-transparent' />}
      </div>
      {isLong && expanded && (
        <div className='mt-3 flex justify-end'>
          <Button type='button' variant='ghost' size='sm' aria-controls={contentId} aria-expanded={expanded} onClick={() => setExpanded(false)}>
            Show less
          </Button>
        </div>
      )}
    </section>
  )
}

/**
 * Show separate actions for starting research and viewing saved reports.
 *
 * Args:
 *   symbol: Selected market ticker.
 *   includePosition: Request the server's current holdings for this ticker.
 *
 * Returns:
 *   Generate and report dialogs for the selected ticker.
 */
export function Phase5Panel({ symbol, includePosition = false }: { symbol: string; includePosition?: boolean }) {
  const [generateOpen, setGenerateOpen] = useState(false)
  const [reportsOpen, setReportsOpen] = useState(false)
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null)
  const queryClient = useQueryClient()
  const me = useQuery({ queryKey: ['me'], queryFn: api.me })
  const settings = useQuery({ queryKey: ['credentials', me.data?.id], queryFn: api.credentials, enabled: Boolean(me.data?.id) && generateOpen })
  const provider = settings.data?.research_provider_value
  const model = provider === 'ollama' ? settings.data?.ollama_model_value ?? settings.data?.local_llm_model_value
    : provider === 'lm_studio' ? settings.data?.lm_studio_model_value ?? settings.data?.local_llm_model_value : null
  const missingConfiguration = provider === 'openai' ? !settings.data?.openai_api_key : Boolean(provider && !model)
  const jobs = useQuery({
    queryKey: ['research-jobs', symbol, includePosition],
    queryFn: () => api.tradingAgentsJobs(symbol, includePosition),
    refetchInterval: (query) => query.state.data?.some((job) => job.status === 'QUEUED' || job.status === 'RUNNING') ? 3000 : false,
  })
  const selectedJob = useQuery({
    queryKey: ['research-job', selectedJobId, includePosition],
    queryFn: () => api.tradingAgentsJob(selectedJobId!, includePosition),
    enabled: selectedJobId !== null,
    refetchInterval: (query) => query.state.data?.status === 'QUEUED' || query.state.data?.status === 'RUNNING' ? 3000 : false,
  })
  const start = useMutation({
    mutationFn: (quick: boolean) => api.startTradingAgentsResearch(symbol, includePosition, quick),
    onSuccess: (job) => {
      queryClient.setQueryData<ResearchJob[]>(['research-jobs', symbol, includePosition], (current) => [job, ...(current ?? []).filter((item) => item.id !== job.id)])
      setSelectedJobId(null)
      setGenerateOpen(false)
      void queryClient.invalidateQueries({ queryKey: ['research-jobs', symbol, includePosition] })
    },
  })
  const latest = jobs.data?.[0]
  const activeForProvider = jobs.data?.some((job) => job.provider === provider && (job.status === 'QUEUED' || job.status === 'RUNNING'))
  const report = selectedJob.data?.report
  return (
    <div className='flex items-center gap-2'>
      <Dialog open={generateOpen} onOpenChange={setGenerateOpen}>
        <DialogTrigger asChild>
          <Button type='button' variant='secondary' size='sm' className='shrink-0'>Generate Analysis Report</Button>
        </DialogTrigger>
        <DialogContent className='max-w-2xl'>
        <DialogHeader>
          <DialogTitle>TradingAgents research for {symbol}</DialogTitle>
          <DialogDescription>
            Research runs in the background. You can use the site and return to View Analysis Report for the result. {includePosition && 'The current quantity, average entry, unrealized P&L, and cash are sent from your account to TradingAgents. '}OpenAI uses paid API access; Ollama and LM Studio use the model server configured on the backend.
          </DialogDescription>
        </DialogHeader>
        <p className='text-sm text-[#d7e2ec]'>Model provider from Settings: {provider === 'lm_studio' ? 'LM Studio' : provider === 'ollama' ? 'Ollama' : provider === 'openai' ? 'OpenAI' : 'Not selected'}</p>
        {model && <p className='text-xs text-[#8da0b3]'>Model ID: {model}</p>}
        {settings.isSuccess && !provider && <p className='mt-2 text-sm text-[#8da0b3]'>Choose a research provider in Settings before generating a report.</p>}
        {settings.isSuccess && provider && missingConfiguration && <p className='mt-2 text-sm text-[#8da0b3]'>Save the {provider === 'openai' ? 'OpenAI API key' : 'model ID'} in Settings before generating a report.</p>}
        {settings.isError && <p role='alert' className='mt-2 text-sm text-[#fb7185]'>Unable to load research settings.</p>}
        <div className='mt-4 flex gap-2'>
          <Button type='button' disabled={!provider || missingConfiguration || settings.isPending || settings.isError || start.isPending || activeForProvider} onClick={() => start.mutate(true)}>
            {start.isPending ? 'Starting…' : 'Quick Report'}
          </Button>
          <Button type='button' variant='secondary' disabled={!provider || missingConfiguration || settings.isPending || settings.isError || start.isPending || activeForProvider} onClick={() => start.mutate(false)}>
            Full Analysis Report
          </Button>
        </div>
        {start.isError && <p role='alert' className='mt-3 text-sm text-[#fb7185]'>{start.error.message}</p>}
        </DialogContent>
      </Dialog>
      <Dialog open={reportsOpen} onOpenChange={setReportsOpen}>
        <DialogTrigger asChild>
          <Button type='button' variant={latest?.status === 'SUCCEEDED' ? 'default' : 'outline'} size='sm' className='shrink-0'>
            View Analysis Report
            {(latest?.status === 'QUEUED' || latest?.status === 'RUNNING') && <span aria-label='Research in progress' className='size-2 animate-pulse rounded-full bg-[#fbbf24]' />}
            {latest?.status === 'FAILED' && <span aria-label='Latest research failed' className='size-2 rounded-full bg-[#fb7185]' />}
          </Button>
        </DialogTrigger>
        <DialogContent className='max-w-4xl'>
          <DialogHeader>
            <DialogTitle>{includePosition ? 'Portfolio reports' : 'Research reports'} for {symbol}</DialogTitle>
            <DialogDescription>{includePosition ? 'Position-aware reports and the status of any research in progress.' : 'Completed reports and the status of any research in progress.'}</DialogDescription>
          </DialogHeader>
        {jobs.isError && <p role='alert' className='mt-3 text-sm text-[#fb7185]'>{jobs.error.message}</p>}
        {jobs.isLoading && <p className='mt-3 text-sm text-[#8da0b3]'>Loading reports…</p>}
        {jobs.data?.length === 0 && <p className='mt-3 text-sm text-[#8da0b3]'>No reports yet. Use Generate Analysis Report to start one.</p>}
        {jobs.data && jobs.data.length > 0 && (
          <div className='mt-5 space-y-2'>
            <h3 className='text-sm font-semibold'>Research history</h3>
            {jobs.data.map((job) => {
              const expanded = selectedJobId === job.id
              const contentId = `research-report-${job.id}`
              return (
                <div key={job.id} className='rounded-lg border border-white/10 bg-[#111b27] p-3 text-sm'>
                  <div className='flex flex-wrap items-center justify-between gap-2'>
                    <div>
                      <b>{job.symbol}</b> · {job.provider === 'lm_studio' ? 'LM Studio' : job.provider === 'ollama' ? 'Ollama' : 'OpenAI'} · {new Date(job.created_at).toLocaleString()}
                      <p className='text-xs text-[#8da0b3]'>{job.status === 'SUCCEEDED' ? 'Ready' : job.status === 'FAILED' ? job.error ?? 'Failed' : 'Researching…'}</p>
                    </div>
                    {job.status === 'SUCCEEDED' && (
                      <Button type='button' variant='ghost' size='sm' aria-expanded={expanded} aria-controls={contentId} onClick={() => setSelectedJobId(expanded ? null : job.id)}>
                        {expanded ? 'Close report' : 'Open report'}
                        <ChevronDown aria-hidden='true' className={`transition-transform ${expanded ? 'rotate-180' : ''}`} />
                      </Button>
                    )}
                  </div>
                  <div id={contentId} hidden={!expanded} className='mt-3 border-t border-white/10 pt-4'>
                    {expanded && (
                      <>
                        {selectedJob.isLoading && <p className='text-[#8da0b3]'>Loading report…</p>}
                        {selectedJob.isError && <p role='alert' className='text-[#fb7185]'>{selectedJob.error.message}</p>}
                        {selectedJob.data?.id === job.id && report && (
                        <div className='space-y-3'>
                          <section aria-label='Final verdict' className='rounded-lg border border-[#2a3b4d] bg-[#111d29] p-4'>
                            <p className='text-xs font-semibold uppercase tracking-wide text-[#8da0b3]'>Final verdict</p>
                            <p className={`mt-1 text-2xl font-bold ${report.verdict === 'Buy' ? 'text-[#4ade80]' : report.verdict === 'Sell' || report.verdict === "Don't Buy" ? 'text-[#fb7185]' : report.verdict === 'Hold' ? 'text-[#fbbf24]' : 'text-[#a9b7c5]'}`}>
                              {!includePosition && report.verdict === 'Sell' ? "Don't Buy" : report.verdict ?? "Don't Buy"}
                            </p>
                          </section>
                          <p><b>{report.symbol} research</b> · analyzed {report.analysis_date} · generated {new Date(report.generated_at).toLocaleString()}</p>
                          <p className='text-xs text-[#7f91a5]'>Source: {report.data_source}. Model: {report.model}.</p>
                          {includePosition && report.position_context ? (
                            <section aria-label='Position supplied to TradingAgents' className='rounded-lg border border-[#2a3b4d] bg-[#111d29] p-4'>
                              <h3 className='font-semibold'>Your position supplied to TradingAgents</h3>
                              <dl className='mt-3 grid gap-3 text-sm sm:grid-cols-2'>
                                <div><dt className='text-[#8da0b3]'>Quantity</dt><dd>{report.position_context.positions[0]?.quantity} {report.symbol}</dd></div>
                                <div><dt className='text-[#8da0b3]'>Average entry</dt><dd>{moneyForResearch(report.position_context.positions[0]?.average_price)}</dd></div>
                                <div><dt className='text-[#8da0b3]'>Unrealized P&amp;L</dt><dd>{moneyForResearch(report.position_context.unrealized_pl)}</dd></div>
                                <div><dt className='text-[#8da0b3]'>Quote source</dt><dd>{report.position_context.quote_source}</dd></div>
                              </dl>
                              <p className='mt-3 text-xs text-[#8da0b3]'>Snapshot taken {new Date(report.position_context.captured_at).toLocaleString()}. These are inputs, not a claim made by the model.</p>
                            </section>
                          ) : includePosition && <p role='note' className='text-sm text-[#fbbf24]'>This saved report has no position snapshot. Generate a new Portfolio report to get a position-aware analysis.</p>}
                          {Object.entries(report.sections).filter(([, content]) => content).map(([title, content]) => (
                            <ResearchSection key={`${report.generated_at}-${title}`} title={title} content={content} />
                          ))}
                          <p className='text-xs text-[#7f91a5]'>{report.disclaimer}</p>
                        </div>
                        )}
                      </>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
        )}
        </DialogContent>
      </Dialog>
    </div>
  )
}
