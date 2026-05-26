import { useState } from 'react'
import { FileUpload } from '@/components/shared/FileUpload'
import { JobStatusPoller } from '@/components/shared/JobStatusPoller'
import { ErrorMessage } from '@/components/shared/ErrorMessage'
import { PurchaseAuditResult } from '@/components/results/PurchaseAuditResult'
import { submitJob, getJobResult } from '@/api/jobs'
import type { PurchaseAuditResult as PurchaseAuditResultType, Job } from '@/api/types'

export function PurchaseAudit() {
  const [file, setFile] = useState<File | null>(null)
  const [jobId, setJobId] = useState<string | null>(null)
  const [result, setResult] = useState<PurchaseAuditResultType | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function handleSubmit() {
    if (!file) return
    setError(null)
    try {
      const { job_id } = await submitJob({ client_id: 'demo-client-001', task_type: 'PURCHASE_REGISTER_AUDIT' })
      setJobId(job_id)
    } catch (e) { setError((e as Error).message) }
  }

  async function onComplete(job: Job) {
    try { setResult(await getJobResult(job.job_id) as PurchaseAuditResultType) }
    catch (e) { setError((e as Error).message) }
    finally { setJobId(null) }
  }

  if (result) return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
      <button onClick={() => { setResult(null); setFile(null) }} style={{ alignSelf: 'flex-start', padding: '6px 12px', borderRadius: '8px', border: '1px solid var(--border-medium)', background: 'transparent', color: 'var(--text-secondary)', fontSize: 'var(--text-sm)', cursor: 'pointer' }}>← New Audit</button>
      <PurchaseAuditResult result={result} />
    </div>
  )

  return (
    <div style={{ maxWidth: '560px', display: 'flex', flexDirection: 'column', gap: '20px' }}>
      {error && <ErrorMessage message={error} dismissible />}
      <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)', display: 'flex', flexDirection: 'column', gap: '20px' }}>
        <FileUpload label="Purchase Register" accept={['.xlsx', '.xls', '.csv']} helpText="Upload your purchase register Excel or CSV. Supported formats: Tally, Busy, Zoho Books, manual Excel." required onFile={setFile} />
        <button onClick={handleSubmit} disabled={!file} style={{ padding: '10px 24px', borderRadius: '8px', border: 'none', background: file ? 'var(--accent-primary)' : 'var(--border-medium)', color: 'white', fontSize: 'var(--text-sm)', fontWeight: 500, cursor: file ? 'pointer' : 'not-allowed' }}>
          Audit Register
        </button>
      </div>
      {jobId && <JobStatusPoller jobId={jobId} onComplete={onComplete} onError={msg => { setError(msg); setJobId(null) }} />}
    </div>
  )
}
