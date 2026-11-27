'use client'
import { FormEvent, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ShieldCheck, UserRound, UserRoundPlus } from 'lucide-react'
import { api, User } from '@/lib/api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Card, CardContent, CardHeader } from '@/components/ui/card'
import { SectionHeading, fieldLabelClass } from '@/components/page-layout'

const roles: User['role'][] = ['ADMIN', 'TRADER', 'ANALYST', 'VIEWER']

export function UserManagement({ currentUserId }: { currentUserId: string }) {
  const client = useQueryClient()
  const users = useQuery({ queryKey: ['users'], queryFn: api.users })
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [role, setRole] = useState<User['role']>('TRADER')
  const [message, setMessage] = useState('')
  const create = useMutation({
    mutationFn: api.createUser,
    onSuccess: () => {
      setEmail('')
      setPassword('')
      setMessage('User created.')
      void client.invalidateQueries({ queryKey: ['users'] })
    },
    onError: (error: Error) => setMessage(error.message),
  })
  const update = useMutation({
    mutationFn: ({ id, payload }: { id: string; payload: { role?: User['role']; active?: boolean } }) => api.updateUser(id, payload),
    onSuccess: () => void client.invalidateQueries({ queryKey: ['users'] }),
    onError: (error: Error) => setMessage(error.message),
  })
  const revoke = useMutation({ mutationFn: api.revokeUserSessions, onSuccess: () => setMessage('Sessions revoked.'), onError: (error: Error) => setMessage(error.message) })
  const submit = (event: FormEvent) => {
    event.preventDefault()
    setMessage('')
    create.mutate({ email, password, role })
  }
  const roleSelect = (value: User['role'], onChange: (value: User['role']) => void, label?: string) => (
    <Select value={value} onValueChange={(next) => onChange(next as User['role'])}>
      <SelectTrigger aria-label={label}>
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {roles.map((item) => (
          <SelectItem key={item} value={item}>
            {item}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
  return (
    <Card className='mt-[13px]' id='settings'>
      <CardHeader>
        <SectionHeading eyebrow='ADMINISTRATION' title='User and role management' action={<ShieldCheck />} />
      </CardHeader>
      <CardContent>
        <p className='text-xs text-[#7f91a5]'>Manage workspace access. Changes apply to new requests immediately.</p>
        <form className='grid items-end gap-3 md:grid-cols-2 xl:grid-cols-[1.2fr_1.2fr_.7fr_auto]' onSubmit={submit}>
          <label className={fieldLabelClass}>
            Email
            <Input className='mt-2' type='email' value={email} onChange={(event) => setEmail(event.target.value)} required />
          </label>
          <label className={fieldLabelClass}>
            Temporary password
            <Input className='mt-2' type='password' minLength={12} value={password} onChange={(event) => setPassword(event.target.value)} required />
          </label>
          <label className={fieldLabelClass}>
            Role<div className='mt-2'>{roleSelect(role, setRole)}</div>
          </label>
          <Button className='md:col-span-2 xl:col-span-1' disabled={create.isPending}>
            <UserRoundPlus /> {create.isPending ? 'Creating…' : 'Create user'}
          </Button>
        </form>
        {message && (
          <div className='my-2 rounded-md border border-[#38d6c744] bg-[#102421] p-3 text-xs text-[#b9fff7]' role='status'>
            {message}
          </div>
        )}
        {users.isLoading && <p className='text-xs text-[#7f91a5]'>Loading users…</p>}
        {users.isError && <div className='my-2 rounded-md border border-[#fb718566] bg-[#32151d] p-3 text-[#fecdd3]'>Unable to load workspace users.</div>}
        <div className='mt-4'>
          {users.data?.map((user) => (
            <div className={`flex flex-wrap items-center gap-3 border-t border-[#17222e] py-3 ${user.is_active ? '' : 'opacity-60'}`} key={user.id}>
              <UserRound className='size-[17px] text-[#38d6c7]' />
              <div className='min-w-[calc(100%-35px)] flex-1'>
                <b className='block'>{user.email}</b>
                <small className='mt-0.5 block text-xs text-[#7f91a5]'>
                  {user.id === currentUserId ? 'You' : 'Workspace user'} · {user.is_active ? 'Active' : 'Inactive'}
                </small>
              </div>
              <div className='w-[125px]'>{roleSelect(user.role, (next) => update.mutate({ id: user.id, payload: { role: next } }), `Role for ${user.email}`)}</div>
              <Button
                variant='secondary'
                size='sm'
                disabled={user.id === currentUserId || update.isPending}
                onClick={() => update.mutate({ id: user.id, payload: { active: !user.is_active } })}
              >
                {user.is_active ? 'Deactivate' : 'Reactivate'}
              </Button>
              <Button variant='ghost' size='sm' disabled={revoke.isPending} onClick={() => revoke.mutate(user.id)}>
                Revoke sessions
              </Button>
            </div>
          ))}
        </div>
      </CardContent>
    </Card>
  )
}
