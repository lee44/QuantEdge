import { cn } from '@/lib/utils'

export function PageLayout({ children, className }: { children: React.ReactNode; className?: string }) {
  return <div className={cn('mx-auto max-w-[1500px] p-4 md:p-[34px]', className)}>{children}</div>
}

export function PageHeader({ eyebrow, title, description, actions }: { eyebrow: string; title: string; description: string; actions?: React.ReactNode }) {
  return (
    <div className='mb-6 flex items-start justify-between gap-4 md:items-end'>
      <div>
        <span className='text-xs font-extrabold tracking-[1.8px] text-[#38d6c7]'>{eyebrow}</span>
        <h1 className='my-1.5 text-[22px] font-semibold md:text-[28px]'>{title}</h1>
        <p className='text-[#7f91a5]'>{description}</p>
      </div>
      {actions}
    </div>
  )
}

export function SectionHeading({ eyebrow, title, titleId, action }: { eyebrow?: string; title: string; titleId?: string; action?: React.ReactNode }) {
  return (
    <div className='flex w-full items-center justify-between gap-4'>
      <div>
        {eyebrow && <span className='text-xs font-extrabold tracking-[1.8px] text-[#38d6c7]'>{eyebrow}</span>}
        <h2 id={titleId} className={cn('text-[15px] font-semibold', eyebrow && 'mt-1')}>
          {title}
        </h2>
      </div>
      {action}
    </div>
  )
}

export const fieldLabelClass = 'my-3.5 block text-xs uppercase tracking-[1px] text-[#7f91a5]'
export const emptyStateClass = 'flex min-h-[150px] flex-col items-center justify-center gap-2 text-center text-[#7f91a5]'
