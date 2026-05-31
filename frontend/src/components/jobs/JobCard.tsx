import { useState, useEffect } from 'react'
import { getJobResult, cancelJob } from '@/api/jobs'
import { DisclaimerFooter } from '@/components/shared/DisclaimerFooter'
import { INRAmount } from '@/components/shared/INRAmount'
import { ResultRouter } from '@/components/results/ResultRouter'
import { TASK_LABELS } from '@/utils/constants'
import type { AnalysisResult, TaskType } from '@/api/types'
import type { FirestoreJobStatus } from '@/lib/firestore'

interface Props {
  jobStatus: FirestoreJobStatus
  onCancel?: (jobId: string) => void
  onDelete?: (jobId: string) => void
}

export function JobCard({ jobStatus, onCancel, onDelete }: Props) {
  const [result,        setResult]        = useState<AnalysisResult | null>(null)
  const [loading,       setLoading]       = useState(false)
  const [error,         setError]         = useState<string | null>(null)
  const [open,          setOpen]          = useState(false)
  const [cancelling,    setCancelling]    = useState(false)
  const [deleteConfirm, setDeleteConfirm] = useState(false)
  const [deleting,      setDeleting]      = useState(false)

  async function loadResult() {
    if (result || loading) return
    setLoading(true)
    try {
      setResult(await getJobResult(jobStatus.job_id))
      setOpen(true)
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setLoading(false)
    }
  }

  // Auto-load when job completes
  useEffect(() => {
    if (jobStatus.status === 'complete') loadResult()
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobStatus.status, jobStatus.result])

  const statusStyle = STATUS_STYLE[jobStatus.status]

  return (
    <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', boxShadow: 'var(--shadow-sm)', overflow: 'hidden' }}>

      {/* Job header — always visible */}
      <button
        onClick={() => { if (jobStatus.status === 'complete') { setOpen((v) => !v); if (!result) loadResult() } }}
        style={{ width: '100%', padding: '16px 20px', background: 'none', border: 'none', cursor: jobStatus.status === 'complete' ? 'pointer' : 'default', textAlign: 'left', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '12px' }}
      >
        <div style={{ display: 'flex', flexDirection: 'column', gap: '4px', flex: 1, minWidth: 0 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
            <span style={{ fontWeight: 600, fontSize: 'var(--text-sm)', color: 'var(--text-primary)' }}>
              {TASK_LABELS[jobStatus.task_type as TaskType] ?? jobStatus.task_type}
            </span>
            {jobStatus.period && (
              <span style={{ fontFamily: 'var(--font-mono)', fontSize: '11px', color: 'var(--text-tertiary)', background: 'var(--bg-secondary)', padding: '1px 6px', borderRadius: '4px', border: '1px solid var(--border-light)' }}>
                {jobStatus.period}
              </span>
            )}
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
            <span style={{ ...statusStyle, borderRadius: '100px', padding: '2px 8px', fontSize: '11px', fontWeight: 500 }}>
              {jobStatus.status}
            </span>
            {jobStatus.created_at && (
              <span style={{ fontSize: '11px', color: 'var(--text-tertiary)' }}>
                {new Date(jobStatus.created_at).toLocaleString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })}
              </span>
            )}
            {jobStatus.itc_at_risk && parseFloat(jobStatus.itc_at_risk) > 0 && (
              <span style={{ fontSize: 'var(--text-xs)', color: 'var(--text-secondary)' }}>
                ITC at risk: <INRAmount amount={jobStatus.itc_at_risk} variant="risk" />
              </span>
            )}
            {jobStatus.confidence && (
              <span style={{ fontSize: '11px', fontWeight: 500, ...CONFIDENCE_STYLE[jobStatus.confidence] }}>
                {jobStatus.confidence} confidence
              </span>
            )}
          </div>
        </div>
        {jobStatus.status === 'complete' && (
          <span style={{ color: 'var(--text-tertiary)', fontSize: '12px', flexShrink: 0 }}>{open ? '▲' : '▼'}</span>
        )}
        {(jobStatus.status === 'queued' || jobStatus.status === 'processing') && onCancel && (
          <button
            disabled={cancelling}
            onClick={async (e) => {
              e.stopPropagation()
              setCancelling(true)
              try {
                await cancelJob(jobStatus.job_id)
                onCancel(jobStatus.job_id)
              } catch {
                setCancelling(false)
              }
            }}
            style={{ fontSize: '11px', color: 'var(--text-tertiary)', background: 'none', border: '1px solid var(--border-medium)', borderRadius: '6px', padding: '4px 10px', cursor: cancelling ? 'default' : 'pointer', opacity: cancelling ? 0.5 : 1, flexShrink: 0 }}
          >
            {cancelling ? 'Cancelling…' : 'Cancel'}
          </button>
        )}
        {['complete', 'failed', 'cancelled'].includes(jobStatus.status) && onDelete && (
          deleteConfirm ? (
            <div onClick={(e) => e.stopPropagation()} style={{ display: 'flex', alignItems: 'center', gap: '6px', flexShrink: 0 }}>
              <span style={{ fontSize: '11px', color: 'var(--text-secondary)' }}>Delete?</span>
              <button
                disabled={deleting}
                onClick={async () => {
                  setDeleting(true)
                  await onDelete(jobStatus.job_id)
                }}
                style={{ fontSize: '11px', color: 'white', background: 'var(--danger-text)', border: 'none', borderRadius: '6px', padding: '3px 8px', cursor: deleting ? 'default' : 'pointer', opacity: deleting ? 0.5 : 1 }}
              >
                {deleting ? '…' : 'Yes'}
              </button>
              <button
                onClick={() => setDeleteConfirm(false)}
                style={{ fontSize: '11px', color: 'var(--text-secondary)', background: 'none', border: '1px solid var(--border-medium)', borderRadius: '6px', padding: '3px 8px', cursor: 'pointer' }}
              >
                No
              </button>
            </div>
          ) : (
            <button
              onClick={(e) => { e.stopPropagation(); setDeleteConfirm(true) }}
              title="Delete this analysis"
              style={{ fontSize: '13px', color: 'var(--text-tertiary)', background: 'none', border: 'none', cursor: 'pointer', padding: '2px 6px', flexShrink: 0, lineHeight: 1 }}
            >
              ✕
            </button>
          )
        )}
      </button>

      {/* Inline result — shown when expanded */}
      {open && result && (
        <div style={{ borderTop: '1px solid var(--border-light)', padding: '20px' }}>
          <ResultRouter result={result} />
          <DisclaimerFooter />
        </div>
      )}

      {loading && (
        <div style={{ borderTop: '1px solid var(--border-light)', padding: '16px 20px' }}>
          <p style={{ color: 'var(--text-tertiary)', fontSize: 'var(--text-sm)' }}>Loading result…</p>
        </div>
      )}

      {error && (
        <div style={{ borderTop: '1px solid var(--border-light)', padding: '16px 20px' }}>
          <p style={{ color: 'var(--danger-text)', fontSize: 'var(--text-sm)' }}>{error}</p>
        </div>
      )}

      {jobStatus.status === 'failed' && jobStatus.error_message && (
        <div style={{ borderTop: '1px solid var(--border-light)', padding: '12px 20px', background: 'var(--danger-bg)' }}>
          <p style={{ color: 'var(--danger-text)', fontSize: '11px', fontFamily: 'var(--font-mono)' }}>{jobStatus.error_message}</p>
        </div>
      )}
    </div>
  )
}

const STATUS_STYLE: Record<string, React.CSSProperties> = {
  complete:   { background: 'var(--success-bg)',  color: 'var(--success-text)',  border: '1px solid var(--success-border)' },
  processing: { background: 'var(--accent-subtle)', color: 'var(--accent-primary)', border: '1px solid var(--accent-border)' },
  queued:     { background: 'var(--bg-secondary)', color: 'var(--text-secondary)', border: '1px solid var(--border-medium)' },
  failed:     { background: 'var(--danger-bg)',   color: 'var(--danger-text)',   border: '1px solid var(--danger-border)' },
  cancelled:  { background: 'var(--bg-secondary)', color: 'var(--text-tertiary)', border: '1px solid var(--border-light)' },
}

const CONFIDENCE_STYLE: Record<string, React.CSSProperties> = {
  HIGH:   { background: 'var(--success-bg)', color: 'var(--success-text)', border: '1px solid var(--success-border)', borderRadius: '100px', padding: '1px 8px' },
  MEDIUM: { background: 'var(--warning-bg)', color: 'var(--warning-text)', border: '1px solid var(--warning-border)', borderRadius: '100px', padding: '1px 8px' },
  LOW:    { background: 'var(--danger-bg)',  color: 'var(--danger-text)',  border: '1px solid var(--danger-border)',  borderRadius: '100px', padding: '1px 8px' },
}
