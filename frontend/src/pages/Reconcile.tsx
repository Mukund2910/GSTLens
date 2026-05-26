import { useState } from 'react'
import { FileUpload } from '@/components/shared/FileUpload'
import { JobStatusPoller } from '@/components/shared/JobStatusPoller'
import { ErrorMessage } from '@/components/shared/ErrorMessage'
import { ReconcileResult } from '@/components/results/ReconcileResult'
import { submitJob, getJobResult } from '@/api/jobs'
import type { ReconcileResult as ReconcileResultType, Job } from '@/api/types'

export function Reconcile() {
  const [gstr2bFile, setGstr2bFile] = useState<File | null>(null)
  const [prFile, setPrFile] = useState<File | null>(null)
  const [clientName, setClientName] = useState('')
  const [period, setPeriod] = useState('')
  const [jobId, setJobId] = useState<string | null>(null)
  const [result, setResult] = useState<ReconcileResultType | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  const canSubmit = !!gstr2bFile && !!prFile && !submitting && !jobId

  async function handleSubmit() {
    if (!canSubmit) return
    setSubmitting(true)
    setError(null)
    try {
      const { job_id } = await submitJob({
        client_id: 'demo-client-001',
        task_type: 'GSTR2B_RECONCILE',
        period: period || undefined,
      })
      setJobId(job_id)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setSubmitting(false)
    }
  }

  async function onJobComplete(job: Job) {
    try {
      const r = await getJobResult(job.job_id)
      setResult(r as ReconcileResultType)
      setJobId(null)
    } catch (e) {
      setError((e as Error).message)
      setJobId(null)
    }
  }

  if (result) {
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          <button onClick={() => { setResult(null); setGstr2bFile(null); setPrFile(null) }} style={{ padding: '6px 12px', borderRadius: '8px', border: '1px solid var(--border-medium)', background: 'transparent', color: 'var(--text-secondary)', fontSize: 'var(--text-sm)', cursor: 'pointer' }}>← New Reconciliation</button>
          {clientName && <span style={{ fontSize: 'var(--text-sm)', color: 'var(--text-secondary)' }}>Client: <strong style={{ color: 'var(--text-primary)' }}>{clientName}</strong></span>}
          {period && <span style={{ fontSize: 'var(--text-sm)', color: 'var(--text-secondary)' }}>Period: <strong style={{ color: 'var(--text-primary)', fontFamily: 'var(--font-mono)' }}>{period}</strong></span>}
        </div>
        <ReconcileResult result={result} />
      </div>
    )
  }

  return (
    <div style={{ maxWidth: '640px', display: 'flex', flexDirection: 'column', gap: '20px' }}>
      {error && <ErrorMessage message={error} dismissible />}

      <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)', display: 'flex', flexDirection: 'column', gap: '20px' }}>

        <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
          <label style={{ fontSize: 'var(--text-sm)', fontWeight: 500, color: 'var(--text-primary)' }}>Client Name or GSTIN</label>
          <input value={clientName} onChange={e => setClientName(e.target.value)} placeholder="e.g. Patel & Associates or 27AABCP1234A1ZB" style={{ padding: '8px 12px', border: '1px solid var(--border-medium)', borderRadius: '8px', background: 'var(--bg-elevated)', fontSize: 'var(--text-sm)', color: 'var(--text-primary)', outline: 'none', width: '100%', boxSizing: 'border-box' }} />
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
          <label style={{ fontSize: 'var(--text-sm)', fontWeight: 500, color: 'var(--text-primary)' }}>Period (MMYYYY)</label>
          <input value={period} onChange={e => setPeriod(e.target.value)} placeholder="e.g. 032024" maxLength={6} style={{ padding: '8px 12px', border: '1px solid var(--border-medium)', borderRadius: '8px', background: 'var(--bg-elevated)', fontSize: 'var(--text-sm)', fontFamily: 'var(--font-mono)', color: 'var(--text-primary)', outline: 'none', width: '200px', boxSizing: 'border-box' }} />
        </div>

        <FileUpload
          label="GSTR-2B JSON"
          accept={['.json']}
          helpText="Download from gst.gov.in → Services → Returns → GSTR-2B"
          required
          onFile={setGstr2bFile}
        />

        <FileUpload
          label="Purchase Register"
          accept={['.xlsx', '.xls', '.csv']}
          helpText="Export from Tally / Zoho Books / Busy / your accounting software"
          required
          onFile={setPrFile}
        />

        <div>
          <button
            onClick={handleSubmit}
            disabled={!canSubmit}
            style={{
              padding: '10px 24px',
              borderRadius: '8px',
              border: 'none',
              background: canSubmit ? 'var(--accent-primary)' : 'var(--border-medium)',
              color: 'white',
              fontSize: 'var(--text-sm)',
              fontWeight: 500,
              cursor: canSubmit ? 'pointer' : 'not-allowed',
              transition: 'background 150ms ease',
            }}
            onMouseEnter={e => { if (canSubmit) (e.target as HTMLButtonElement).style.background = 'var(--accent-hover)' }}
            onMouseLeave={e => { if (canSubmit) (e.target as HTMLButtonElement).style.background = 'var(--accent-primary)' }}
          >
            {submitting ? 'Submitting…' : 'Run Reconciliation'}
          </button>
          <p style={{ marginTop: '8px', fontSize: 'var(--text-xs)', color: 'var(--text-tertiary)' }}>
            Results are typically ready in 20–45 seconds
          </p>
        </div>
      </div>

      {jobId && (
        <JobStatusPoller
          jobId={jobId}
          onComplete={onJobComplete}
          onError={msg => { setError(msg); setJobId(null) }}
        />
      )}
    </div>
  )
}
