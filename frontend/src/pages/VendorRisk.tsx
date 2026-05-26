import { useState } from 'react'
import { FileUpload } from '@/components/shared/FileUpload'
import { JobStatusPoller } from '@/components/shared/JobStatusPoller'
import { ErrorMessage } from '@/components/shared/ErrorMessage'
import { VendorRiskResult } from '@/components/results/VendorRiskResult'
import { submitJob, getJobResult } from '@/api/jobs'
import type { VendorRiskResult as VendorRiskResultType, Job } from '@/api/types'

export function VendorRisk() {
  const [file, setFile] = useState<File | null>(null)
  const [jobId, setJobId] = useState<string | null>(null)
  const [result, setResult] = useState<VendorRiskResultType | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function handleSubmit() {
    if (!file) return
    setError(null)
    try {
      const { job_id } = await submitJob({ client_id: 'demo-client-001', task_type: 'VENDOR_RISK_SCORE' })
      setJobId(job_id)
    } catch (e) { setError((e as Error).message) }
  }

  async function onComplete(job: Job) {
    try { setResult(await getJobResult(job.job_id) as VendorRiskResultType) }
    catch (e) { setError((e as Error).message) }
    finally { setJobId(null) }
  }

  if (result) return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
      <button onClick={() => { setResult(null); setFile(null) }} style={{ alignSelf: 'flex-start', padding: '6px 12px', borderRadius: '8px', border: '1px solid var(--border-medium)', background: 'transparent', color: 'var(--text-secondary)', fontSize: 'var(--text-sm)', cursor: 'pointer' }}>← New Analysis</button>
      <VendorRiskResult result={result} />
    </div>
  )

  return (
    <div style={{ maxWidth: '560px', display: 'flex', flexDirection: 'column', gap: '20px' }}>
      {error && <ErrorMessage message={error} dismissible />}
      <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)', display: 'flex', flexDirection: 'column', gap: '20px' }}>
        <FileUpload label="GSTR-2B JSON (up to 12 months)" accept={['.json']} helpText="Upload one GSTR-2B file per month. Multiple uploads are stacked for trend analysis." required onFile={setFile} />
        <button onClick={handleSubmit} disabled={!file} style={{ padding: '10px 24px', borderRadius: '8px', border: 'none', background: file ? 'var(--accent-primary)' : 'var(--border-medium)', color: 'white', fontSize: 'var(--text-sm)', fontWeight: 500, cursor: file ? 'pointer' : 'not-allowed' }}>
          Score Vendors
        </button>
      </div>
      {jobId && <JobStatusPoller jobId={jobId} onComplete={onComplete} onError={msg => { setError(msg); setJobId(null) }} />}
    </div>
  )
}
