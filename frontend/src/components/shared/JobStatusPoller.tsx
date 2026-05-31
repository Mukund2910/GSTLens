import { useEffect, useState, useRef } from 'react'
import { CheckCircle, AlertCircle, Loader } from 'lucide-react'
import { pollJobStatus, cancelJob } from '@/api/jobs'
import { POLL_INTERVAL_MS, POLL_TIMEOUT_MS } from '@/utils/constants'
import type { Job } from '@/api/types'

const STAGES = [
  'Validating files...',
  'Parsing documents...',
  'Matching invoices...',
  'Generating analysis...',
  'Complete',
]

interface Props {
  jobId: string
  onComplete: (job: Job) => void
  onError: (message: string) => void
  onCancel?: () => void
}

export function JobStatusPoller({ jobId, onComplete, onError, onCancel }: Props) {
  const [stage,      setStage]      = useState(0)
  const [timedOut,   setTimedOut]   = useState(false)
  const [cancelling, setCancelling] = useState(false)
  const startTime  = useRef(Date.now())
  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null)

  useEffect(() => {
    intervalRef.current = setInterval(async () => {
      if (Date.now() - startTime.current > POLL_TIMEOUT_MS) {
        clearInterval(intervalRef.current!)
        setTimedOut(true)
        return
      }

      try {
        const job = await pollJobStatus(jobId)

        if (job.status === 'processing') {
          setStage((s) => Math.min(s + 1, 3))
        }

        if (job.status === 'complete') {
          clearInterval(intervalRef.current!)
          setStage(4)
          onComplete(job)
        }

        if (job.status === 'failed') {
          clearInterval(intervalRef.current!)
          onComplete(job)  // routes through handleJobPolled so error_message is saved to Firestore
        }

        if (job.status === 'cancelled') {
          clearInterval(intervalRef.current!)
          onCancel?.()
        }
      } catch (err) {
        // Keep polling on transient errors
      }
    }, POLL_INTERVAL_MS)

    return () => { if (intervalRef.current) clearInterval(intervalRef.current) }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobId, onComplete, onError])

  if (timedOut) {
    return (
      <div
        style={{
          background: 'var(--warning-bg)',
          border: '1px solid var(--warning-border)',
          borderRadius: '10px',
          padding: '20px',
          color: 'var(--warning-text)',
          fontSize: 'var(--text-sm)',
        }}
      >
        <AlertCircle size={16} style={{ display: 'inline', marginRight: '8px' }} />
        This job is taking longer than expected. You will be notified when it completes.
      </div>
    )
  }

  return (
    <div
      style={{
        background: 'var(--bg-elevated)',
        border: '1px solid var(--border-light)',
        borderRadius: '10px',
        padding: '24px',
      }}
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
        {STAGES.map((label, i) => {
          const isDone = i < stage
          const isActive = i === stage
          const isPending = i > stage

          return (
            <div key={label} style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
              <div style={{ width: '22px', height: '22px', flexShrink: 0, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                {isDone && <CheckCircle size={18} style={{ color: 'var(--success-text)' }} />}
                {isActive && <Loader size={18} style={{ color: 'var(--accent-primary)', animation: 'spin 1s linear infinite' }} />}
                {isPending && <div style={{ width: '10px', height: '10px', borderRadius: '50%', background: 'var(--border-medium)' }} />}
              </div>
              <span
                style={{
                  fontSize: 'var(--text-sm)',
                  color: isDone ? 'var(--success-text)' : isActive ? 'var(--text-primary)' : 'var(--text-tertiary)',
                  fontWeight: isActive ? 500 : 400,
                }}
              >
                {label}
              </span>
            </div>
          )
        })}
      </div>

      {stage < 4 && (
        <div style={{ marginTop: '16px' }}>
          <div style={{ background: 'var(--border-light)', borderRadius: '100px', height: '4px', overflow: 'hidden' }}>
            <div
              style={{
                width: `${(stage / 4) * 100}%`,
                background: 'var(--accent-primary)',
                height: '100%',
                borderRadius: '100px',
                transition: 'width 0.5s ease',
              }}
            />
          </div>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginTop: '8px' }}>
            <p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-tertiary)' }}>
              Results are typically ready in 20–45 seconds
            </p>
            {onCancel && (
              <button
                disabled={cancelling}
                onClick={async () => {
                  setCancelling(true)
                  try {
                    clearInterval(intervalRef.current!)
                    await cancelJob(jobId)
                    onCancel()
                  } catch {
                    setCancelling(false)
                  }
                }}
                style={{ fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', background: 'none', border: 'none', cursor: cancelling ? 'default' : 'pointer', textDecoration: 'underline', opacity: cancelling ? 0.5 : 1 }}
              >
                {cancelling ? 'Cancelling…' : 'Cancel analysis'}
              </button>
            )}
          </div>
        </div>
      )}

      <style>{`@keyframes spin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }`}</style>
    </div>
  )
}
