import { useState } from 'react'
import { FileUpload } from '@/components/shared/FileUpload'
import { JobStatusPoller } from '@/components/shared/JobStatusPoller'
import { ErrorMessage } from '@/components/shared/ErrorMessage'
import { DisclaimerFooter } from '@/components/shared/DisclaimerFooter'
import { ConfidenceBadge } from '@/components/shared/ConfidenceBadge'
import { INRAmount } from '@/components/shared/INRAmount'
import { submitJob, getJobResult } from '@/api/jobs'
import type { CashFlowResult, Job } from '@/api/types'

export function CashFlow() {
  const [gstr2bFile, setGstr2bFile] = useState<File | null>(null)
  const [prFile, setPrFile] = useState<File | null>(null)
  const [jobId, setJobId] = useState<string | null>(null)
  const [result, setResult] = useState<CashFlowResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  const canSubmit = !!gstr2bFile && !!prFile

  async function handleSubmit() {
    if (!canSubmit) return
    setError(null)
    try {
      const { job_id } = await submitJob({ client_id: 'demo-client-001', task_type: 'CASH_FLOW_IMPACT' })
      setJobId(job_id)
    } catch (e) { setError((e as Error).message) }
  }

  async function onComplete(job: Job) {
    try { setResult(await getJobResult(job.job_id) as CashFlowResult) }
    catch (e) { setError((e as Error).message) }
    finally { setJobId(null) }
  }

  if (result) return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
      <button onClick={() => { setResult(null); setGstr2bFile(null); setPrFile(null) }} style={{ alignSelf: 'flex-start', padding: '6px 12px', borderRadius: '8px', border: '1px solid var(--border-medium)', background: 'transparent', color: 'var(--text-secondary)', fontSize: 'var(--text-sm)', cursor: 'pointer' }}>← New Analysis</button>
      <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)', display: 'flex', flexDirection: 'column', gap: '20px' }}>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '20px' }}>
          <div><p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: '6px' }}>Projected ITC</p><INRAmount amount={result.projected_itc_inr} variant="safe" size="xl" /></div>
          <div><p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: '6px' }}>At-Risk ITC</p><INRAmount amount={result.at_risk_itc_inr} variant="risk" size="xl" /></div>
          <div><p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: '6px' }}>Net Cash Impact</p><INRAmount amount={result.net_cash_impact_inr} variant={parseFloat(result.net_cash_impact_inr) < 0 ? 'risk' : 'safe'} size="xl" /></div>
        </div>
        <p style={{ color: 'var(--text-secondary)', fontSize: 'var(--text-sm)', lineHeight: '1.7' }}>{result.summary}</p>
        <ConfidenceBadge confidence={result.confidence} />
        <DisclaimerFooter />
      </div>
    </div>
  )

  return (
    <div style={{ maxWidth: '560px', display: 'flex', flexDirection: 'column', gap: '20px' }}>
      {error && <ErrorMessage message={error} dismissible />}
      <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)', display: 'flex', flexDirection: 'column', gap: '20px' }}>
        <FileUpload label="GSTR-2B JSON" accept={['.json']} helpText="Download from gst.gov.in → Services → Returns → GSTR-2B" required onFile={setGstr2bFile} />
        <FileUpload label="Purchase Register" accept={['.xlsx', '.xls', '.csv']} helpText="Export from your accounting software" required onFile={setPrFile} />
        <button onClick={handleSubmit} disabled={!canSubmit} style={{ padding: '10px 24px', borderRadius: '8px', border: 'none', background: canSubmit ? 'var(--accent-primary)' : 'var(--border-medium)', color: 'white', fontSize: 'var(--text-sm)', fontWeight: 500, cursor: canSubmit ? 'pointer' : 'not-allowed' }}>
          Compute Cash Flow Impact
        </button>
      </div>
      {jobId && <JobStatusPoller jobId={jobId} onComplete={onComplete} onError={msg => { setError(msg); setJobId(null) }} />}
    </div>
  )
}
