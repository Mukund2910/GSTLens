import { useState, useEffect } from 'react'
import { getJobHistory } from '@/api/jobs'
import { INRAmount } from '@/components/shared/INRAmount'
import { TASK_LABELS } from '@/utils/constants'
import { formatDateTime } from '@/utils/formatDate'
import type { Job, TaskType, JobStatus } from '@/api/types'

const STATUS_STYLE: Record<JobStatus, React.CSSProperties> = {
  complete: { background: 'var(--success-bg)', color: 'var(--success-text)', border: '1px solid var(--success-border)' },
  processing: { background: 'var(--accent-subtle)', color: 'var(--accent-primary)', border: '1px solid var(--accent-border)' },
  queued: { background: 'var(--bg-secondary)', color: 'var(--text-secondary)', border: '1px solid var(--border-medium)' },
  failed: { background: 'var(--danger-bg)', color: 'var(--danger-text)', border: '1px solid var(--danger-border)' },
}

export function JobHistory() {
  const [jobs, setJobs] = useState<Job[]>([])
  const [taskFilter, setTaskFilter] = useState<TaskType | 'ALL'>('ALL')
  const [statusFilter, setStatusFilter] = useState<JobStatus | 'ALL'>('ALL')

  useEffect(() => {
    getJobHistory().then(setJobs).catch(() => {})
  }, [])

  const filtered = jobs.filter(j => {
    if (taskFilter !== 'ALL' && j.task_type !== taskFilter) return false
    if (statusFilter !== 'ALL' && j.status !== statusFilter) return false
    return true
  })

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
      <div style={{ display: 'flex', gap: '12px', flexWrap: 'wrap' }}>
        <select value={taskFilter} onChange={e => setTaskFilter(e.target.value as TaskType | 'ALL')} style={{ padding: '7px 10px', border: '1px solid var(--border-medium)', borderRadius: '8px', background: 'var(--bg-elevated)', fontSize: 'var(--text-sm)', color: 'var(--text-primary)', outline: 'none' }}>
          <option value="ALL">All task types</option>
          {(Object.keys(TASK_LABELS) as TaskType[]).map(t => <option key={t} value={t}>{TASK_LABELS[t]}</option>)}
        </select>
        <select value={statusFilter} onChange={e => setStatusFilter(e.target.value as JobStatus | 'ALL')} style={{ padding: '7px 10px', border: '1px solid var(--border-medium)', borderRadius: '8px', background: 'var(--bg-elevated)', fontSize: 'var(--text-sm)', color: 'var(--text-primary)', outline: 'none' }}>
          <option value="ALL">All statuses</option>
          {(['complete', 'processing', 'queued', 'failed'] as JobStatus[]).map(s => <option key={s} value={s}>{s}</option>)}
        </select>
      </div>

      <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)' }}>
        {filtered.length === 0 ? (
          <p style={{ color: 'var(--text-tertiary)', fontSize: 'var(--text-sm)', textAlign: 'center', padding: '40px 0' }}>No jobs yet. Run an analysis from the Dashboard to get started.</p>
        ) : (
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--text-sm)' }}>
            <thead>
              <tr style={{ background: 'var(--bg-secondary)' }}>
                {['Task', 'Client', 'Period', 'Status', 'Created', 'Actions'].map(h => (
                  <th key={h} style={{ padding: '10px 12px', textAlign: 'left', fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', fontWeight: 500, textTransform: 'uppercase', letterSpacing: '0.05em', whiteSpace: 'nowrap' }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {filtered.map(j => (
                <tr key={j.job_id} style={{ borderBottom: '1px solid var(--border-light)' }} onMouseEnter={e => (e.currentTarget.style.background = 'var(--bg-overlay)')} onMouseLeave={e => (e.currentTarget.style.background = '')}>
                  <td style={{ padding: '10px 12px', color: 'var(--text-primary)', fontWeight: 500 }}>{TASK_LABELS[j.task_type]}</td>
                  <td style={{ padding: '10px 12px', color: 'var(--text-secondary)' }}>{j.client_name ?? j.client_id.slice(0, 8)}</td>
                  <td style={{ padding: '10px 12px', fontFamily: 'var(--font-mono)', fontSize: '12px', color: 'var(--text-secondary)' }}>{j.period ?? '—'}</td>
                  <td style={{ padding: '10px 12px' }}>
                    <span style={{ ...STATUS_STYLE[j.status], borderRadius: '100px', padding: '2px 8px', fontSize: '12px', fontWeight: 500 }}>{j.status}</span>
                  </td>
                  <td style={{ padding: '10px 12px', color: 'var(--text-tertiary)', fontSize: 'var(--text-xs)', whiteSpace: 'nowrap' }}>{formatDateTime(j.created_at)}</td>
                  <td style={{ padding: '10px 12px' }}>
                    {j.status === 'complete' && <span style={{ fontSize: '12px', color: 'var(--accent-primary)', cursor: 'pointer', fontWeight: 500 }}>View Result</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}
