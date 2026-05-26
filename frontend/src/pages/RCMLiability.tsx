import { useState } from 'react'
import { FileUpload } from '@/components/shared/FileUpload'
import { JobStatusPoller } from '@/components/shared/JobStatusPoller'
import { ErrorMessage } from '@/components/shared/ErrorMessage'
import { RCMResult } from '@/components/results/RCMResult'
import { submitJob, getJobResult } from '@/api/jobs'
import type { RCMResult as RCMResultType, Job } from '@/api/types'

export function RCMLiability() {
  const [gstr2bFile, setGstr2bFile] = useState<File | null>(null)
  const [prFile, setPrFile] = useState<File | null>(null)
  const [jobId, setJobId] = useState<string | null>(null)
  const [result, setResult] = useState<RCMResultType | null>(null)
  const [error, setError] = useState<string | null>(null)
  const canSubmit = !!gstr2bFile && !!prFile

  async function handleSubmit() {
    if (!canSubmit) return
    setError(null)
    try {
      const { job_id } = await submitJob({ client_id: 'demo-client-001', task_type: 'RCM_LIABILITY_CHECK' })
      setJobId(job_id)
    } catch (e) { setError((e as Error).message) }
  }

  async function onComplete(job: Job) {
    try { setResult(await getJobResult(job.job_id) as RCMResultType) }
    catch (e) { setError((e as Error).message) }
    finally { setJobId(null) }
  }

  if (result) return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
      <button onClick={() => { setResult(null); setGstr2bFile(null); setPrFile(null) }} style={{ alignSelf: 'flex-start', padding: '6px 12px', borderRadius: '8px', border: '1px solid var(--border-medium)', background: 'transparent', color: 'var(--text-secondary)', fontSize: 'var(--text-sm)', cursor: 'pointer' }}>← New Check</button>
      <RCMResult result={result} />
    </div>
  )

  return (
    <div style={{ maxWidth: '560px', display: 'flex', flexDirection: 'column', gap: '20px' }}>
      {error && <ErrorMessage message={error} dismissible />}
      <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)', display: 'flex', flexDirection: 'column', gap: '20px' }}>
        <FileUpload label="GSTR-2B JSON" accept={['.json']} helpText="Download from gst.gov.in → Services → Returns → GSTR-2B" required onFile={setGstr2bFile} />
        <FileUpload label="Purchase Register" accept={['.xlsx', '.xls', '.csv']} helpText="Export from your accounting software" required onFile={setPrFile} />
        <button onClick={handleSubmit} disabled={!canSubmit} style={{ padding: '10px 24px', borderRadius: '8px', border: 'none', background: canSubmit ? 'var(--accent-primary)' : 'var(--border-medium)', color: 'white', fontSize: 'var(--text-sm)', fontWeight: 500, cursor: canSubmit ? 'pointer' : 'not-allowed' }}>
          Check RCM Liability
        </button>
      </div>
      {jobId && <JobStatusPoller jobId={jobId} onComplete={onComplete} onError={msg => { setError(msg); setJobId(null) }} />}
    </div>
  )
}
