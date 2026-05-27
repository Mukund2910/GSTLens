import { useState, useEffect } from 'react'
import { X } from 'lucide-react'
import { getJobHistory, getJobResult } from '@/api/jobs'
import { ResultRouter } from '@/components/results/ResultRouter'
import { DisclaimerFooter } from '@/components/shared/DisclaimerFooter'
import { TASK_LABELS } from '@/utils/constants'
import { formatDateTime } from '@/utils/formatDate'
import type { Job, TaskType, JobStatus, AnalysisResult } from '@/api/types'

const STATUS_STYLE: Record<string, React.CSSProperties> = {
  complete:   { background: 'var(--success-bg)',    color: 'var(--success-text)',  border: '1px solid var(--success-border)' },
  processing: { background: 'var(--accent-subtle)', color: 'var(--accent-primary)', border: '1px solid var(--accent-border)' },
  queued:     { background: 'var(--bg-secondary)',  color: 'var(--text-secondary)', border: '1px solid var(--border-medium)' },
  failed:     { background: 'var(--danger-bg)',     color: 'var(--danger-text)',   border: '1px solid var(--danger-border)' },
  cancelled:  { background: 'var(--bg-secondary)',  color: 'var(--text-tertiary)', border: '1px solid var(--border-light)' },
}

export function JobHistory() {
  const [jobs, setJobs] = useState<Job[]>([])
  const [taskFilter,   setTaskFilter]   = useState<TaskType | 'ALL'>('ALL')
  const [statusFilter, setStatusFilter] = useState<JobStatus | 'ALL'>('ALL')

  // Result modal state
  const [modalJob,     setModalJob]     = useState<Job | null>(null)
  const [modalResult,  setModalResult]  = useState<AnalysisResult | null>(null)
  const [modalLoading, setModalLoading] = useState(false)
  const [modalError,   setModalError]   = useState<string | null>(null)

  useEffect(() => {
    getJobHistory().then(setJobs).catch(() => {})
  }, [])

  const filtered = jobs.filter(j => {
    if (taskFilter   !== 'ALL' && j.task_type !== taskFilter)   return false
    if (statusFilter !== 'ALL' && j.status    !== statusFilter) return false
    return true
  })

  async function openResult(job: Job) {
    setModalJob(job)
    setModalResult(null)
    setModalError(null)
    setModalLoading(true)
    try {
      setModalResult(await getJobResult(job.job_id))
    } catch (err) {
      setModalError((err as Error).message)
    } finally {
      setModalLoading(false)
    }
  }

  function closeModal() {
    setModalJob(null)
    setModalResult(null)
    setModalError(null)
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
      <div style={{ display: 'flex', gap: '12px', flexWrap: 'wrap' }}>
        <select
          value={taskFilter}
          onChange={e => setTaskFilter(e.target.value as TaskType | 'ALL')}
          style={{ padding: '7px 10px', border: '1px solid var(--border-medium)', borderRadius: '8px', background: 'var(--bg-elevated)', fontSize: 'var(--text-sm)', color: 'var(--text-primary)', outline: 'none' }}
        >
          <option value="ALL">All task types</option>
          {(Object.keys(TASK_LABELS) as TaskType[]).map(t => <option key={t} value={t}>{TASK_LABELS[t]}</option>)}
        </select>
        <select
          value={statusFilter}
          onChange={e => setStatusFilter(e.target.value as JobStatus | 'ALL')}
          style={{ padding: '7px 10px', border: '1px solid var(--border-medium)', borderRadius: '8px', background: 'var(--bg-elevated)', fontSize: 'var(--text-sm)', color: 'var(--text-primary)', outline: 'none' }}
        >
          <option value="ALL">All statuses</option>
          {(['complete', 'processing', 'queued', 'failed', 'cancelled'] as const).map(s => (
            <option key={s} value={s}>{s}</option>
          ))}
        </select>
      </div>

      <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)' }}>
        {filtered.length === 0 ? (
          <p style={{ color: 'var(--text-tertiary)', fontSize: 'var(--text-sm)', textAlign: 'center', padding: '40px 0' }}>
            No jobs yet. Run an analysis from the Dashboard to get started.
          </p>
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
                <tr
                  key={j.job_id}
                  style={{ borderBottom: '1px solid var(--border-light)' }}
                  onMouseEnter={e => (e.currentTarget.style.background = 'var(--bg-overlay)')}
                  onMouseLeave={e => (e.currentTarget.style.background = '')}
                >
                  <td style={{ padding: '10px 12px', color: 'var(--text-primary)', fontWeight: 500 }}>
                    {TASK_LABELS[j.task_type] ?? j.task_type}
                  </td>
                  <td style={{ padding: '10px 12px', color: 'var(--text-secondary)', fontFamily: 'var(--font-mono)', fontSize: '12px' }}>
                    {j.client_name ?? j.client_id.slice(0, 8)}
                  </td>
                  <td style={{ padding: '10px 12px', fontFamily: 'var(--font-mono)', fontSize: '12px', color: 'var(--text-secondary)' }}>
                    {j.period ?? '—'}
                  </td>
                  <td style={{ padding: '10px 12px' }}>
                    <span style={{ ...(STATUS_STYLE[j.status] ?? {}), borderRadius: '100px', padding: '2px 8px', fontSize: '12px', fontWeight: 500 }}>
                      {j.status}
                    </span>
                  </td>
                  <td style={{ padding: '10px 12px', color: 'var(--text-tertiary)', fontSize: 'var(--text-xs)', whiteSpace: 'nowrap' }}>
                    {formatDateTime(j.created_at)}
                  </td>
                  <td style={{ padding: '10px 12px' }}>
                    {j.status === 'complete' && (
                      <button
                        onClick={() => openResult(j)}
                        style={{ fontSize: '12px', color: 'var(--accent-primary)', background: 'none', border: 'none', cursor: 'pointer', fontWeight: 500, padding: 0 }}
                      >
                        View Result
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* Result modal */}
      {modalJob && (
        <div
          style={{ position: 'fixed', inset: 0, background: 'rgba(26,26,25,0.6)', display: 'flex', alignItems: 'flex-start', justifyContent: 'center', zIndex: 200, overflowY: 'auto', padding: '40px 16px' }}
          onClick={e => { if (e.target === e.currentTarget) closeModal() }}
        >
          <div style={{ background: 'var(--bg-primary)', borderRadius: '12px', width: '100%', maxWidth: '960px', boxShadow: 'var(--shadow-lg)', display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
            {/* Modal header */}
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '20px 24px', borderBottom: '1px solid var(--border-light)' }}>
              <div>
                <h2 style={{ fontWeight: 600, fontSize: 'var(--text-lg)', color: 'var(--text-primary)', margin: 0 }}>
                  {TASK_LABELS[modalJob.task_type] ?? modalJob.task_type}
                </h2>
                <p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-tertiary)', marginTop: '4px' }}>
                  {formatDateTime(modalJob.created_at)}{modalJob.period ? ` · ${modalJob.period}` : ''}
                </p>
              </div>
              <button
                onClick={closeModal}
                style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text-tertiary)', padding: '4px', borderRadius: '6px', display: 'flex', alignItems: 'center' }}
              >
                <X size={18} />
              </button>
            </div>

            {/* Modal body */}
            <div style={{ padding: '24px', overflowY: 'auto' }}>
              {modalLoading && (
                <p style={{ color: 'var(--text-tertiary)', fontSize: 'var(--text-sm)', textAlign: 'center', padding: '40px 0' }}>Loading result…</p>
              )}
              {modalError && (
                <p style={{ color: 'var(--danger-text)', fontSize: 'var(--text-sm)' }}>{modalError}</p>
              )}
              {modalResult && (
                <>
                  <ResultRouter result={modalResult} />
                  <DisclaimerFooter />
                </>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
