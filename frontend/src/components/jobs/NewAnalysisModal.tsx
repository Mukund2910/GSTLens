import { useState, useEffect, useRef } from 'react'
import { X } from 'lucide-react'
import { FileUpload } from '@/components/shared/FileUpload'
import { submitJob, uploadFile } from '@/api/jobs'
import { TASK_LABELS, TASK_DESCRIPTIONS, TASK_FILES } from '@/utils/constants'
import { useAuthStore } from '@/stores/authStore'
import type { TaskType } from '@/api/types'

interface Props {
  clientId: string
  clientName: string
  onClose: () => void
  onJobSubmitted: (jobId: string, taskType: TaskType) => void
}

const ALL_TASKS = Object.keys(TASK_LABELS) as TaskType[]

const GSTR_FORMATS = ['.json', '.xlsx', '.xls', '.csv']

const FILE_ACCEPT: Record<string, string[]> = {
  'GSTR-2B Data':                          GSTR_FORMATS,
  'GSTR-2B Data (up to 12 months)':        GSTR_FORMATS,
  'Purchase Register':                     ['.xlsx', '.xls', '.csv'],
  'Purchase Register (up to 12 months)':   ['.xlsx', '.xls', '.csv'],
  'GSTR-1 Data':                           GSTR_FORMATS,
  'GSTR-3B Data':                          GSTR_FORMATS,
  'Notice PDF':                            ['.pdf'],
}

const FILE_KEY_MAP: Record<string, 'gstr2b_key' | 'pr_key' | 'notice_key'> = {
  'GSTR-2B Data':                        'gstr2b_key',
  'GSTR-2B Data (up to 12 months)':      'gstr2b_key',
  'Purchase Register':                   'pr_key',
  'Purchase Register (up to 12 months)': 'pr_key',
  'Notice PDF':                          'notice_key',
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const CUR_YEAR = new Date().getFullYear()
const YEARS = [CUR_YEAR - 2, CUR_YEAR - 1, CUR_YEAR, CUR_YEAR + 1, CUR_YEAR + 2]

// ── Custom Month/Year picker ───────────────────────────────────────────────────

function MonthYearPicker({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const [open, setOpen]               = useState(false)
  const [step, setStep]               = useState<'month' | 'year'>('month')
  const [pickedMonth, setPickedMonth] = useState<number | null>(null)
  const ref = useRef<HTMLDivElement>(null)

  const parsedYear  = value ? parseInt(value.split('-')[0]) : CUR_YEAR
  const parsedMonth = value ? parseInt(value.split('-')[1]) : null
  const displayMonth = pickedMonth ?? parsedMonth

  useEffect(() => {
    function handler(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        setOpen(false); setStep('month'); setPickedMonth(null)
      }
    }
    document.addEventListener('mousedown', handler)
    return () => document.removeEventListener('mousedown', handler)
  }, [])

  function selectMonth(m: number) { setPickedMonth(m); setStep('year') }

  function selectYear(y: number) {
    const m = pickedMonth ?? parsedMonth ?? (new Date().getMonth() + 1)
    onChange(`${y}-${String(m).padStart(2, '0')}`)
    setOpen(false); setStep('month'); setPickedMonth(null)
  }

  const displayValue = value
    ? `${MONTHS[parseInt(value.split('-')[1]) - 1]} ${value.split('-')[0]}`
    : ''

  const cellStyle = (active: boolean): React.CSSProperties => ({
    padding: '7px 4px', borderRadius: '6px', border: 'none',
    background: active ? 'var(--accent-primary)' : 'transparent',
    color: active ? 'white' : 'var(--text-primary)',
    fontSize: 'var(--text-sm)', cursor: 'pointer', transition: 'background 100ms',
  })

  return (
    <div ref={ref} style={{ position: 'relative' }}>
      <div
        onClick={() => { setOpen(v => !v); setStep('month'); setPickedMonth(null) }}
        style={{ padding: '9px 12px', borderRadius: '8px', border: '1px solid var(--border-medium)', background: 'var(--bg-primary)', fontSize: 'var(--text-sm)', color: displayValue ? 'var(--text-primary)' : 'var(--text-tertiary)', cursor: 'pointer', userSelect: 'none', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}
      >
        <span>{displayValue || 'Select period'}</span>
        <span style={{ color: 'var(--text-tertiary)', fontSize: '10px' }}>▾</span>
      </div>

      {open && (
        <div style={{ position: 'absolute', top: 'calc(100% + 4px)', left: 0, right: 0, background: 'var(--bg-elevated)', border: '1px solid var(--border-medium)', borderRadius: '10px', boxShadow: 'var(--shadow-lg)', zIndex: 200, padding: '12px' }}>
          {step === 'month' ? (
            <>
              <p style={{ fontSize: '11px', color: 'var(--text-tertiary)', marginBottom: '10px', textAlign: 'center' }}>Select month</p>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '4px' }}>
                {MONTHS.map((label, i) => (
                  <button key={label} type="button" onClick={() => selectMonth(i + 1)}
                    style={cellStyle(parsedMonth === i + 1)}
                    onMouseEnter={e => { if (parsedMonth !== i + 1) (e.currentTarget as HTMLElement).style.background = 'var(--bg-secondary)' }}
                    onMouseLeave={e => { if (parsedMonth !== i + 1) (e.currentTarget as HTMLElement).style.background = 'transparent' }}
                  >{label}</button>
                ))}
              </div>
            </>
          ) : (
            <>
              <div style={{ display: 'flex', alignItems: 'center', marginBottom: '10px', gap: '8px' }}>
                <button type="button" onClick={() => setStep('month')} style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--accent-primary)', fontSize: 'var(--text-sm)', padding: 0 }}>← Back</button>
                <p style={{ fontSize: '11px', color: 'var(--text-tertiary)', flex: 1, textAlign: 'center', margin: 0 }}>
                  {displayMonth ? MONTHS[displayMonth - 1] : ''} — select year
                </p>
              </div>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '4px' }}>
                {YEARS.map(y => (
                  <button key={y} type="button" onClick={() => selectYear(y)}
                    style={cellStyle(parsedYear === y)}
                    onMouseEnter={e => { if (parsedYear !== y) (e.currentTarget as HTMLElement).style.background = 'var(--bg-secondary)' }}
                    onMouseLeave={e => { if (parsedYear !== y) (e.currentTarget as HTMLElement).style.background = 'transparent' }}
                  >{y}</button>
                ))}
              </div>
            </>
          )}
          {value && (
            <button type="button" onClick={() => { onChange(''); setOpen(false); setStep('month') }}
              style={{ width: '100%', marginTop: '8px', padding: '5px', border: 'none', background: 'transparent', color: 'var(--text-tertiary)', fontSize: '11px', cursor: 'pointer' }}
            >Clear</button>
          )}
        </div>
      )}
    </div>
  )
}

// ── Modal ─────────────────────────────────────────────────────────────────────

export function NewAnalysisModal({ clientId, clientName, onClose, onJobSubmitted }: Props) {
  const { user } = useAuthStore()
  const [taskType,  setTaskType]  = useState<TaskType>('GSTR2B_RECONCILE')
  const [period,    setPeriod]    = useState('')
  const [files,     setFiles]     = useState<Record<string, File | null>>({})
  const [error,     setError]     = useState<string | null>(null)
  const [loading,   setLoading]   = useState(false)
  const [uploadMsg, setUploadMsg] = useState('')

  const requiredFiles = TASK_FILES[taskType] ?? []
  const allFilesReady = requiredFiles.every((f) => !!files[f])
  const canSubmit = allFilesReady && !loading

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    setError(null)
    setLoading(true)
    try {
      const uploadId = crypto.randomUUID()
      const fileKeys: Partial<Record<'gstr2b_key' | 'pr_key' | 'notice_key', string>> = {}

      for (const label of requiredFiles) {
        const file = files[label]
        if (!file) continue
        setUploadMsg(`Uploading ${label}…`)
        const { s3_key } = await uploadFile(file, label, user?.uid ?? 'anon', clientId, uploadId)
        const jobKey = FILE_KEY_MAP[label]
        if (jobKey) fileKeys[jobKey] = s3_key
      }

      setUploadMsg('Submitting…')
      const { job_id } = await submitJob({
        client_id: clientId,
        task_type:  taskType,
        period:     period || undefined,
        ...fileKeys,
      })
      onJobSubmitted(job_id, taskType)
      onClose()
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setLoading(false)
      setUploadMsg('')
    }
  }

  return (
    <div
      style={{ position: 'fixed', inset: 0, background: 'rgba(26,26,25,0.55)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 100, padding: '24px', overflowY: 'auto' }}
      onClick={(e) => { if (e.target === e.currentTarget) onClose() }}
    >
      <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '12px', padding: '28px', width: '100%', maxWidth: '520px', boxShadow: 'var(--shadow-lg)', display: 'flex', flexDirection: 'column', gap: '20px' }}>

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

          <div>
            <label style={labelStyle}>Period <span style={{ fontWeight: 400, color: 'var(--text-tertiary)' }}>(optional)</span></label>
            <MonthYearPicker value={period} onChange={setPeriod} />
          </div>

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
            <button type="submit" disabled={!canSubmit}
              style={{ flex: 2, padding: '9px', borderRadius: '8px', border: 'none', background: canSubmit ? 'var(--accent-primary)' : 'var(--border-medium)', color: 'white', fontSize: 'var(--text-sm)', fontWeight: 500, cursor: canSubmit ? 'pointer' : 'not-allowed' }}
            >
              {loading ? (uploadMsg || 'Submitting…') : 'Run analysis'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

const labelStyle: React.CSSProperties = { display: 'block', fontSize: 'var(--text-sm)', fontWeight: 500, color: 'var(--text-primary)', marginBottom: '6px' }
