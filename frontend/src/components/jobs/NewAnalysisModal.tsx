import { useState } from 'react'
import { X } from 'lucide-react'
import { FileUpload } from '@/components/shared/FileUpload'
import { submitJob } from '@/api/jobs'
import { TASK_LABELS, TASK_DESCRIPTIONS, TASK_FILES } from '@/utils/constants'
import type { TaskType } from '@/api/types'

interface Props {
  clientId: string
  clientName: string
  onClose: () => void
  onJobSubmitted: (jobId: string, taskType: TaskType) => void
}

const ALL_TASKS = Object.keys(TASK_LABELS) as TaskType[]

const FILE_ACCEPT: Record<string, string[]> = {
  'GSTR-2B JSON':          ['.json'],
  'Purchase Register':     ['.xlsx', '.xls', '.csv'],
  'GSTR-1 JSON':           ['.json'],
  'GSTR-3B JSON':          ['.json'],
  'Notice PDF':            ['.pdf'],
}

export function NewAnalysisModal({ clientId, clientName, onClose, onJobSubmitted }: Props) {
  const [taskType,  setTaskType]  = useState<TaskType>('GSTR2B_RECONCILE')
  const [period,    setPeriod]    = useState('')
  const [files,     setFiles]     = useState<Record<string, File | null>>({})
  const [error,     setError]     = useState<string | null>(null)
  const [loading,   setLoading]   = useState(false)

  const requiredFiles = TASK_FILES[taskType] ?? []
  const allFilesReady = requiredFiles.every((f) => !!files[f])
  const canSubmit = allFilesReady && !loading

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    setError(null)
    setLoading(true)
    try {
      const { job_id } = await submitJob({
        client_id: clientId,
        task_type:  taskType,
        period:     period || undefined,
      })
      onJobSubmitted(job_id, taskType)
      onClose()
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div
      style={{ position: 'fixed', inset: 0, background: 'rgba(26,26,25,0.55)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 100, padding: '24px', overflowY: 'auto' }}
      onClick={(e) => { if (e.target === e.currentTarget) onClose() }}
    >
      <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '12px', padding: '28px', width: '100%', maxWidth: '520px', boxShadow: 'var(--shadow-lg)', display: 'flex', flexDirection: 'column', gap: '20px' }}>

        {/* Header */}
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <div>
            <h2 style={{ fontSize: 'var(--text-lg)', fontWeight: 600, color: 'var(--text-primary)', marginBottom: '2px' }}>New Analysis</h2>
            <p style={{ fontSize: 'var(--text-sm)', color: 'var(--text-secondary)' }}>{clientName}</p>
          </div>
          <button onClick={onClose} style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text-tertiary)', display: 'flex', padding: '4px' }}>
            <X size={18} />
          </button>
        </div>

        {error && (
          <div role="alert" style={{ background: 'var(--danger-bg)', border: '1px solid var(--danger-border)', borderRadius: '8px', padding: '10px 14px', color: 'var(--danger-text)', fontSize: 'var(--text-sm)' }}>
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>

          {/* Task selector */}
          <div>
            <label style={labelStyle}>Analysis type</label>
            <select
              value={taskType}
              onChange={(e) => { setTaskType(e.target.value as TaskType); setFiles({}) }}
              style={{ width: '100%', padding: '9px 12px', borderRadius: '8px', border: '1px solid var(--border-medium)', background: 'var(--bg-primary)', fontSize: 'var(--text-sm)', color: 'var(--text-primary)', outline: 'none', cursor: 'pointer' }}
            >
              {ALL_TASKS.map((t) => (
                <option key={t} value={t}>{TASK_LABELS[t]}</option>
              ))}
            </select>
            <p style={{ fontSize: '11px', color: 'var(--text-secondary)', marginTop: '4px' }}>{TASK_DESCRIPTIONS[taskType]}</p>
          </div>

          {/* Period picker */}
          <div>
            <label style={labelStyle}>Period <span style={{ fontWeight: 400, color: 'var(--text-tertiary)' }}>(optional)</span></label>
            <input
              type="month"
              value={period}
              onChange={(e) => setPeriod(e.target.value)}
              style={{ width: '100%', padding: '9px 12px', borderRadius: '8px', border: '1px solid var(--border-medium)', background: 'var(--bg-primary)', fontSize: 'var(--text-sm)', color: 'var(--text-primary)', outline: 'none', boxSizing: 'border-box' }}
            />
          </div>

          {/* File uploads — one per required file */}
          {requiredFiles.map((fileLabel) => (
            <FileUpload
              key={fileLabel}
              label={fileLabel}
              accept={FILE_ACCEPT[fileLabel] ?? ['.json', '.xlsx', '.csv', '.pdf']}
              required
              onFile={(f) => setFiles((prev) => ({ ...prev, [fileLabel]: f }))}
            />
          ))}

          <div style={{ display: 'flex', gap: '10px' }}>
            <button type="button" onClick={onClose} style={{ flex: 1, padding: '9px', borderRadius: '8px', border: '1px solid var(--border-medium)', background: 'transparent', color: 'var(--text-secondary)', fontSize: 'var(--text-sm)', cursor: 'pointer' }}>
              Cancel
            </button>
            <button type="submit" disabled={!canSubmit} style={{ flex: 2, padding: '9px', borderRadius: '8px', border: 'none', background: canSubmit ? 'var(--accent-primary)' : 'var(--border-medium)', color: 'white', fontSize: 'var(--text-sm)', fontWeight: 500, cursor: canSubmit ? 'pointer' : 'not-allowed' }}>
              {loading ? 'Submitting…' : 'Run analysis'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

const labelStyle: React.CSSProperties = { display: 'block', fontSize: 'var(--text-sm)', fontWeight: 500, color: 'var(--text-primary)', marginBottom: '6px' }
