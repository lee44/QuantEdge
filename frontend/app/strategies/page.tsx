import { AppShell } from '@/components/app-shell'
import { Phase5Panel } from '@/components/phase5-panel'
import { Phase5Activity } from '@/components/phase5-activity'
export default function StrategiesPage() {
  return (
    <AppShell>
      <div className='workspace'>
        <div className='title-row'>
          <div>
            <span className='eyebrow'>RESEARCH</span>
            <h1>Strategies</h1>
            <p>Research and advisory tools are isolated from execution.</p>
          </div>
        </div>
        <Phase5Panel />
        <Phase5Activity />
      </div>
    </AppShell>
  )
}
