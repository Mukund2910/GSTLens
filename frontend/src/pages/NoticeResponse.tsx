import { useState } from 'react'
import { FileUpload } from '@/components/shared/FileUpload'
import { JobStatusPoller } from '@/components/shared/JobStatusPoller'
import { ErrorMessage } from '@/components/shared/ErrorMessage'
import { NoticeResponseResult } from '@/components/results/NoticeResponseResult'
import { submitJob, getJobResult, markNoticeOutcome } from '@/api/jobs'
import type { NoticeResponseResult as NoticeResponseResultType, Job } from '@/api/types'

export function NoticeResponse() {
  const [pdfFile, setPdfFile] = useState<File | null>(null)
  const [gstin, setGstin] = useState('')
  const [jobId, setJobId] = useState<string | null>(null)
  const [result, setResult] = useState<NoticeResponseResultType | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [currentJobId, setCurrentJobId] = useState<string | null>(null)

  async function handleSubmit() {
    if (!pdfFile) return
    setError(null)
    try {
      const { job_id } = await submitJob({ client_id: 'demo-client-001', task_type: 'NOTICE_RESPONSE_DRAFT' })
      setJobId(job_id)
      setCurrentJobId(job_id)
    } catch (e) { setError((e as Error).message) }
  }

  async function onComplete(job: Job) {
    try { setResult(await getJobResult(job.job_id) as NoticeResponseResultType) }
    catch (e) { setError((e as Error).message) }
    finally { setJobId(null) }
  }

  async function handleMarkFiled(reference: string, outcome: string) {
    if (!currentJobId) return
    await markNoticeOutcome(currentJobId, outcome as 'Accepted' | 'Pending' | 'Rejected', reference)
  }

  if (result) return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
      <button onClick={() => { setResult(null); setPdfFile(null) }} style={{ alignSelf: 'flex-start', padding: '6px 12px', borderRadius: '8px', border: '1px solid var(--border-medium)', background: 'transparent', color: 'var(--text-secondary)', fontSize: 'var(--text-sm)', cursor: 'pointer' }}>← New Notice</button>
      <NoticeResponseResult result={result} onMarkFiled={handleMarkFiled} />
    </div>
  )

  return (
    <div style={{ maxWidth: '560px', display: 'flex', flexDirection: 'column', gap: '20px' }}>
      {error && <ErrorMessage message={error} dismissible />}
      <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)', display: 'flex', flexDirection: 'column', gap: '20px' }}>
        <FileUpload label="Notice PDF" accept={['.pdf']} helpText="Upload the GST notice PDF received from the department. Digital PDFs work best. Scanned PDFs are supported via OCR." required onFile={setPdfFile} />
        <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
          <label style={{ fontSize: 'var(--text-sm)', fontWeight: 500, color: 'var(--text-primary)' }}>Client GSTIN</label>
          <input value={gstin} onChange={e => setGstin(e.target.value.toUpperCase())} placeholder="e.g. 27AABCP1234A1ZB" maxLength={15} style={{ padding: '8px 12px', border: '1px solid var(--border-medium)', borderRadius: '8px', background: 'var(--bg-elevated)', fontSize: 'var(--text-sm)', fontFamily: 'var(--font-mono)', color: 'var(--text-primary)', outline: 'none', width: '220px', boxSizing: 'border-box', letterSpacing: '0.05em' }} />
        </div>
        <button onClick={handleSubmit} disabled={!pdfFile} style={{ padding: '10px 24px', borderRadius: '8px', border: 'none', background: pdfFile ? 'var(--accent-primary)' : 'var(--border-medium)', color: 'white', fontSize: 'var(--text-sm)', fontWeight: 500, cursor: pdfFile ? 'pointer' : 'not-allowed' }}>
          Draft Response
        </button>
      </div>
      {jobId && <JobStatusPoller jobId={jobId} onComplete={onComplete} onError={msg => { setError(msg); setJobId(null) }} />}
    </div>
  )
}
