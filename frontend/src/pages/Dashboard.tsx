import { useNavigate } from 'react-router-dom'
import {
  GitMerge, ShieldAlert, TrendingDown, FileText,
  CheckSquare, ClipboardCheck, BarChart2, RefreshCw, Share2,
} from 'lucide-react'
import { INRAmount } from '@/components/shared/INRAmount'
import { TASK_LABELS, TASK_DESCRIPTIONS, TASK_FILES } from '@/utils/constants'
import type { TaskType } from '@/api/types'

const TASK_ICONS: Record<TaskType, React.ReactNode> = {
  GSTR2B_RECONCILE: <GitMerge size={22} />,
  VENDOR_RISK_SCORE: <ShieldAlert size={22} />,
  CASH_FLOW_IMPACT: <TrendingDown size={22} />,
  NOTICE_RESPONSE_DRAFT: <FileText size={22} />,
  FILING_CONSISTENCY_CHECK: <CheckSquare size={22} />,
  PURCHASE_REGISTER_AUDIT: <ClipboardCheck size={22} />,
  MULTI_PERIOD_TREND: <BarChart2 size={22} />,
  RCM_LIABILITY_CHECK: <RefreshCw size={22} />,
  ISD_DISTRIBUTION_CHECK: <Share2 size={22} />,
}

const TASK_ROUTES: Record<TaskType, string> = {
  GSTR2B_RECONCILE: '/reconcile',
  VENDOR_RISK_SCORE: '/vendor-risk',
  CASH_FLOW_IMPACT: '/cash-flow',
  NOTICE_RESPONSE_DRAFT: '/notice-response',
  FILING_CONSISTENCY_CHECK: '/filing-check',
  PURCHASE_REGISTER_AUDIT: '/purchase-audit',
  MULTI_PERIOD_TREND: '/trend',
  RCM_LIABILITY_CHECK: '/rcm',
  ISD_DISTRIBUTION_CHECK: '/isd',
}

const ALL_TASKS = Object.keys(TASK_LABELS) as TaskType[]

// Mock dashboard stats
const STATS = [
  { label: 'ITC Safe This Month', value: '284120.00', variant: 'safe' as const },
  { label: 'ITC At Risk This Month', value: '84320.00', variant: 'risk' as const },
  { label: 'Pending Confirmation', value: '12450.00', variant: 'pending' as const },
]

const RECENT_JOBS = [
  { client: 'Patel & Associates', task: 'GSTR2B_RECONCILE' as TaskType, period: 'Mar 2024', status: 'complete', itc_at_risk: '84320.00', confidence: 'HIGH', time: '2 hours ago' },
  { client: 'Sharma Enterprises', task: 'VENDOR_RISK_SCORE' as TaskType, period: 'Q4 2023', status: 'complete', itc_at_risk: '0.00', confidence: 'HIGH', time: '5 hours ago' },
  { client: 'Kumar & Co', task: 'NOTICE_RESPONSE_DRAFT' as TaskType, period: '—', status: 'processing', itc_at_risk: '42800.00', confidence: '—', time: '12 min ago' },
  { client: 'Verma Industries', task: 'FILING_CONSISTENCY_CHECK' as TaskType, period: 'Mar 2024', status: 'failed', itc_at_risk: '—', confidence: '—', time: 'Yesterday' },
]

const STATUS_STYLE: Record<string, React.CSSProperties> = {
  complete: { background: 'var(--success-bg)', color: 'var(--success-text)', border: '1px solid var(--success-border)' },
  processing: { background: 'var(--accent-subtle)', color: 'var(--accent-primary)', border: '1px solid var(--accent-border)' },
  queued: { background: 'var(--bg-secondary)', color: 'var(--text-secondary)', border: '1px solid var(--border-medium)' },
  failed: { background: 'var(--danger-bg)', color: 'var(--danger-text)', border: '1px solid var(--danger-border)' },
}

export function Dashboard() {
  const navigate = useNavigate()

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>

      {/* Stat cards */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '16px' }}>
        {STATS.map(s => (
          <div key={s.label} style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '20px', boxShadow: 'var(--shadow-sm)' }}>
            <p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: '8px' }}>{s.label}</p>
            <INRAmount amount={s.value} variant={s.variant} size="xl" />
          </div>
        ))}
        <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '20px', boxShadow: 'var(--shadow-sm)' }}>
          <p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: '8px' }}>Jobs This Month</p>
          <span style={{ fontFamily: 'var(--font-mono)', fontSize: 'var(--text-2xl)', fontWeight: 700, color: 'var(--text-primary)' }}>12</span>
        </div>
      </div>

      {/* Task cards grid */}
      <div>
        <h2 style={{ fontSize: 'var(--text-base)', fontWeight: 600, color: 'var(--text-primary)', marginBottom: '16px' }}>Run an Analysis</h2>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))', gap: '16px' }}>
          {ALL_TASKS.map(task => (
            <div
              key={task}
              style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '20px', boxShadow: 'var(--shadow-sm)', display: 'flex', flexDirection: 'column', gap: '12px', cursor: 'pointer', transition: 'border-color 150ms ease, box-shadow 200ms ease' }}
              onMouseEnter={e => { (e.currentTarget as HTMLDivElement).style.borderColor = 'var(--border-medium)'; (e.currentTarget as HTMLDivElement).style.boxShadow = 'var(--shadow-md)' }}
              onMouseLeave={e => { (e.currentTarget as HTMLDivElement).style.borderColor = 'var(--border-light)'; (e.currentTarget as HTMLDivElement).style.boxShadow = 'var(--shadow-sm)' }}
              onClick={() => navigate(TASK_ROUTES[task])}
            >
              <div style={{ color: 'var(--accent-primary)', width: '36px', height: '36px', background: 'var(--accent-subtle)', borderRadius: '8px', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                {TASK_ICONS[task]}
              </div>
              <div>
                <p style={{ fontWeight: 600, fontSize: 'var(--text-sm)', color: 'var(--text-primary)', marginBottom: '4px' }}>{TASK_LABELS[task]}</p>
                <p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', lineHeight: '1.5' }}>{TASK_DESCRIPTIONS[task]}</p>
              </div>
              <div style={{ display: 'flex', gap: '4px', flexWrap: 'wrap' }}>
                {TASK_FILES[task].map(f => (
                  <span key={f} style={{ fontSize: '11px', background: 'var(--bg-secondary)', border: '1px solid var(--border-light)', borderRadius: '4px', padding: '2px 6px', color: 'var(--text-tertiary)' }}>{f}</span>
                ))}
              </div>
              <button
                onClick={e => { e.stopPropagation(); navigate(TASK_ROUTES[task]) }}
                style={{ padding: '7px 14px', borderRadius: '8px', border: 'none', background: 'var(--accent-primary)', color: 'white', fontSize: 'var(--text-sm)', cursor: 'pointer', fontWeight: 500, alignSelf: 'flex-start', transition: 'background 150ms ease' }}
                onMouseEnter={e => ((e.target as HTMLButtonElement).style.background = 'var(--accent-hover)')}
                onMouseLeave={e => ((e.target as HTMLButtonElement).style.background = 'var(--accent-primary)')}
              >
                Run Analysis
              </button>
            </div>
          ))}
        </div>
      </div>

      {/* Recent jobs */}
      <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)' }}>
        <h2 style={{ fontSize: 'var(--text-base)', fontWeight: 600, color: 'var(--text-primary)', marginBottom: '16px' }}>Recent Jobs</h2>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--text-sm)' }}>
          <thead>
            <tr style={{ background: 'var(--bg-secondary)' }}>
              {['Client', 'Task', 'Period', 'Status', 'ITC At Risk', 'Confidence', 'When'].map(h => (
                <th key={h} style={{ padding: '10px 12px', textAlign: 'left', fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', fontWeight: 500, textTransform: 'uppercase', letterSpacing: '0.05em', whiteSpace: 'nowrap' }}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {RECENT_JOBS.map((j, i) => (
              <tr key={i} style={{ borderBottom: '1px solid var(--border-light)' }} onMouseEnter={e => (e.currentTarget.style.background = 'var(--bg-overlay)')} onMouseLeave={e => (e.currentTarget.style.background = '')}>
                <td style={{ padding: '10px 12px', fontWeight: 500, color: 'var(--text-primary)' }}>{j.client}</td>
                <td style={{ padding: '10px 12px', color: 'var(--text-secondary)' }}>{TASK_LABELS[j.task]}</td>
                <td style={{ padding: '10px 12px', color: 'var(--text-secondary)', fontFamily: 'var(--font-mono)', fontSize: '12px' }}>{j.period}</td>
                <td style={{ padding: '10px 12px' }}>
                  <span style={{ ...STATUS_STYLE[j.status], borderRadius: '100px', padding: '2px 8px', fontSize: '12px', fontWeight: 500 }}>{j.status}</span>
                </td>
                <td style={{ padding: '10px 12px' }}>
                  {j.itc_at_risk !== '—' ? <INRAmount amount={j.itc_at_risk} variant={parseFloat(j.itc_at_risk) > 0 ? 'risk' : 'safe'} /> : <span style={{ color: 'var(--text-tertiary)' }}>—</span>}
                </td>
                <td style={{ padding: '10px 12px' }}>
                  {j.confidence !== '—' ? (
                    <span style={{ borderRadius: '100px', padding: '2px 8px', fontSize: '12px', fontWeight: 500, background: j.confidence === 'HIGH' ? 'var(--success-bg)' : 'var(--warning-bg)', color: j.confidence === 'HIGH' ? 'var(--success-text)' : 'var(--warning-text)', border: `1px solid ${j.confidence === 'HIGH' ? 'var(--success-border)' : 'var(--warning-border)'}` }}>{j.confidence}</span>
                  ) : <span style={{ color: 'var(--text-tertiary)' }}>—</span>}
                </td>
                <td style={{ padding: '10px 12px', color: 'var(--text-tertiary)', fontSize: 'var(--text-xs)', whiteSpace: 'nowrap' }}>{j.time}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
