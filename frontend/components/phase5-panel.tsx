'use client'

import { useQuery } from '@tanstack/react-query'
import { Lightbulb, ScanSearch } from 'lucide-react'
import { api } from '@/lib/api'
import { Card, CardContent, CardHeader } from '@/components/ui/card'
import { SectionHeading } from '@/components/page-layout'

export function Phase5Panel() {
  const screener = useQuery({ queryKey: ['screener'], queryFn: api.screener })
  const symbol = screener.data?.[0]?.symbol ?? 'AAPL'
  const advice = useQuery({ queryKey: ['advisory', symbol], queryFn: () => api.advisory(symbol), enabled: Boolean(symbol) })
  return (
    <Card id='strategies'>
      <CardHeader>
        <SectionHeading eyebrow='ADVISORY LAB' title='Market insights' action={<ScanSearch />} />
      </CardHeader>
      <CardContent>
        <p className='text-xs leading-5 text-[#647587]'>Deterministic simulated analysis for research only. No recommendations can submit orders.</p>
        <div className='mt-4 grid grid-cols-2 gap-2 md:grid-cols-3 xl:grid-cols-5'>
          {screener.data?.map((row) => (
            <div className='flex flex-col gap-1 rounded-lg border border-white/10 bg-[#101b24] p-3' key={row.symbol}>
              <b>{row.symbol}</b>
              <span className='text-xs capitalize text-[#7f91a5]'>{row.trend}</span>
              <strong className={Number(row.change_percent) >= 0 ? 'text-[#4ade80]' : 'text-[#fb7185]'}>{Number(row.change_percent).toFixed(2)}%</strong>
            </div>
          ))}
        </div>
        {advice.data && (
          <div className='mt-4 flex items-start gap-2.5 border-l-2 border-[#38d6c7] bg-[#0b1b1b] p-3'>
            <Lightbulb className='size-[18px] shrink-0 text-[#38d6c7]' />
            <div className='flex flex-col gap-1'>
              <b>
                {symbol}: {advice.data.analysis.action.replaceAll('_', ' ')}
              </b>
              <span className='text-xs text-[#7f91a5]'>{advice.data.analysis.reason}</span>
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  )
}
