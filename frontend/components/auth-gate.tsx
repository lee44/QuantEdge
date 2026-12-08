'use client'

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ShieldCheck } from 'lucide-react'
import { FormEvent, useState } from 'react'
import { api } from '@/lib/api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { PageSkeleton } from '@/components/page-skeleton'

export function AuthGate({ children }: { children: React.ReactNode }) {
  const client = useQueryClient()
  const session = useQuery({ queryKey: ['auth', 'me'], queryFn: api.me, retry: false })
  const [email, setEmail] = useState('admin@quantedge.local')
  const [password, setPassword] = useState('')
  const [setup, setSetup] = useState(false)
  const authenticate = useMutation({
    mutationFn: async () => {
      if (setup) await api.bootstrap(email, password)
      return api.login(email, password)
    },
    onSuccess: () => void client.invalidateQueries({ queryKey: ['auth'] }),
  })

  if (session.isPending)
    return (
      <div className='grid min-h-screen place-items-center bg-[radial-gradient(circle_at_50%_20%,#102523_0,transparent_38%),#070b11] p-5 text-[#7f91a5]'>
        <PageSkeleton />
      </div>
    )
  if (session.data) return children

  function submit(event: FormEvent) {
    event.preventDefault()
    if (setup && password.length < 12) return
    authenticate.mutate()
  }

  return (
    <main className='grid min-h-screen place-items-center bg-[radial-gradient(circle_at_50%_20%,#102523_0,transparent_38%),#070b11] p-5'>
      <form
        className='w-full max-w-[420px] rounded-[14px] border border-[#1d2a38] bg-gradient-to-br from-[#0d141d] to-[#080d14] p-8 text-center shadow-[0_30px_90px_#0008]'
        onSubmit={submit}
      >
        <div className='flex items-center gap-3 pb-7 text-left'>
          <span className='grid size-9 place-items-center rounded-[10px] border border-[#41e3d2] font-black text-[#38d6c7]'>Q</span>
          <div>
            <strong className='block'>QuantEdge</strong>
            <small className='text-xs tracking-[2px] text-[#7f91a5]'>LOCAL MVP</small>
          </div>
        </div>
        <ShieldCheck className='mb-4 size-8 text-[#38d6c7]' />
        <span className='block text-left text-xs font-extrabold tracking-[1.8px] text-[#38d6c7]'>SECURE TRADING WORKSPACE</span>
        <h1 className='my-2 text-left text-2xl'>{setup ? 'Create local owner' : 'Welcome back'}</h1>
        <p className='mb-6 text-left leading-6 text-[#7f91a5]'>
          {setup ? 'Provision the first administrator. This can only be completed once.' : 'Sign in to your persistent trading workspace.'}
        </p>
        <label className='mb-4 block text-left text-xs uppercase tracking-[1px] text-[#7f91a5]'>
          Email
          <Input type='email' required value={email} onChange={(event) => setEmail(event.target.value)} />
        </label>
        <label className='mb-4 block text-left text-xs uppercase tracking-[1px] text-[#7f91a5]'>
          Password
          <Input type='password' required minLength={12} value={password} onChange={(event) => setPassword(event.target.value)} />
          {setup && <small className='mt-1 block normal-case tracking-normal text-xs text-[#7f91a5]'>Use at least 12 characters.</small>}
        </label>
        <Button className='w-full' disabled={authenticate.isPending}>
          {authenticate.isPending ? 'Securing session…' : setup ? 'Create owner' : 'Sign in'}
        </Button>
        {authenticate.error && <div className='my-2 rounded-md border border-[#fb718566] bg-[#32151d] p-3 text-left text-xs text-[#fecdd3]'>{authenticate.error.message}</div>}
        <Button type='button' variant='ghost' className='w-full' onClick={() => setSetup(!setup)}>
          {setup ? 'Owner already exists? Sign in' : 'First run? Create local owner'}
        </Button>
        <small className='mt-4 block text-[#586a7c]'>HTTP-only session · CSRF protected · paper or simulation mode</small>
      </form>
    </main>
  )
}
