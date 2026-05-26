import { useState } from 'react'
import { FileUpload } from '@/components/shared/FileUpload'
import { JobStatusPoller } from '@/components/shared/JobStatusPoller'
import { ErrorMessage } from '@/components/shared/ErrorMessage'
import { FilingConsistencyResult } from '@/components/results/FilingConsistencyResult'
import { submitJob, getJobResult } from '@/api/jobs'
import type { FilingConsistencyResult as FilingConsistencyResultType, Job } from '@/api/types'

export function FilingCheck() {
  const [gstr1File, setGstr1File] = useState<File | null>(null)
  const [gstr3bFile, setGstr3bFile] = useState<File | null>(null)
  const [jobId, setJobId] = useState<string | null>(null)
  const [result, setResult] = useState<FilingConsistencyResultType | null>(null)
  const [error, setError] = useState<string | null>(null)

  const canSubmit = !!gstr1File && !!gstr3bFile

  async function handleSubmit() {
    if (!canSubmit) return
    setError(null)
    try {
      const { job_id } = await submitJob({ client_id: 'demo-client-001', task_type: 'FILING_CONSISTENCY_CHECK' })
      setJobId(job_id)
    } catch (e) { setError((e as Error).message) }
  }

  async function onComplete(job: Job) {
    try { setResult(await getJobResult(job.job_id) as FilingConsistencyResultType) }
    catch (e) { setError((e as Error).message) }
    finally { setJobId(null) }
  }

  if (result) return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
      <button onClick={() => { setResult(null); setGstr1File(null); setGstr3bFile(null) }} style={{ alignSelf: 'flex-start', padding: '6px 12px', borderRadius: '8px', border: '1px solid var(--border-medium)', background: 'transparent', color: 'var(--text-secondary)', fontSize: 'var(--text-sm)', cursor: 'pointer' }}>← New Check</button>
      <FilingConsistencyResult result={result} />
    </div>
  )

  return (
    <div style={{ maxWidth: '560px', display: 'flex', flexDirection: 'column', gap: '20px' }}>
      {error && <ErrorMessage message={error} dismissible />}
      <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)', display: 'flex', flexDirection: 'column', gap: '20px' }}>
        <FileUpload label="GSTR-1 JSON" accept={['.json']} helpText="Download from gst.gov.in → Services → Returns → GSTR-1" required onFile={setGstr1File} />
        <FileUpload label="GSTR-3B JSON" accept={['.json']} helpText="Download from gst.gov.in → Services → Returns → GSTR-3B" required onFile={setGstr3bFile} />
        <button onClick={handleSubmit} disabled={!canSubmit} style={{ padding: '10px 24px', borderRadius: '8px', border: 'none', background: canSubmit ? 'var(--accent-primary)' : 'var(--border-medium)', color: 'white', fontSize: 'var(--text-sm)', fontWeight: 500, cursor: canSubmit ? 'pointer' : 'not-allowed' }}>
          Check Filing Consistency
        </button>
      </div>
      {jobId && <JobStatusPoller jobId={jobId} onComplete={onComplete} onError={msg => { setError(msg); setJobId(null) }} />}
    </div>
  )
}
