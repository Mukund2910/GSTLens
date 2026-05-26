import { useState, useEffect } from 'react'
import { getJobResult } from '@/api/jobs'
import { ConfidenceBadge } from '@/components/shared/ConfidenceBadge'
import { DisclaimerFooter } from '@/components/shared/DisclaimerFooter'
import { INRAmount } from '@/components/shared/INRAmount'
import { ReconcileResult } from '@/components/results/ReconcileResult'
import { VendorRiskResult } from '@/components/results/VendorRiskResult'
import { NoticeResponseResult } from '@/components/results/NoticeResponseResult'
import { FilingConsistencyResult } from '@/components/results/FilingConsistencyResult'
import { PurchaseAuditResult } from '@/components/results/PurchaseAuditResult'
import { TrendResult } from '@/components/results/TrendResult'
import { RCMResult } from '@/components/results/RCMResult'
import { ISDResult } from '@/components/results/ISDResult'
import { TASK_LABELS } from '@/utils/constants'
import type { AnalysisResult, TaskType } from '@/api/types'
import type { FirestoreJobStatus } from '@/lib/firestore'

interface Props {
  jobStatus: FirestoreJobStatus
}

export function JobCard({ jobStatus }: Props) {
  const [result,  setResult]  = useState<AnalysisResult | null>(null)
  const [loading, setLoading] = useState(false)
  const [error,   setError]   = useState<string | null>(null)
  const [open,    setOpen]    = useState(false)

  async function loadResult() {
    if (result || loading) return
    setLoading(true)
    try {
      setResult(await getJobResult(jobStatus.job_id))
      setOpen(true)
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setLoading(false)
    }
  }

  // Auto-load when job completes
  useEffect(() => {
    if (jobStatus.status === 'complete') loadResult()
  }, [jobStatus.status])

  const statusStyle = STATUS_STYLE[jobStatus.status]

  return (
    <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', boxShadow: 'var(--shadow-sm)', overflow: 'hidden' }}>

      {/* Job header — always visible */}
      <button
        onClick={() => { if (jobStatus.status === 'complete') { setOpen((v) => !v); if (!result) loadResult() } }}
        style={{ width: '100%', padding: '16px 20px', background: 'none', border: 'none', cursor: jobStatus.status === 'complete' ? 'pointer' : 'default', textAlign: 'left', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '12px' }}
      >
        <div style={{ display: 'flex', flexDirection: 'column', gap: '4px', flex: 1, minWidth: 0 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
            <span style={{ fontWeight: 600, fontSize: 'var(--text-sm)', color: 'var(--text-primary)' }}>
              {TASK_LABELS[jobStatus.task_type as TaskType] ?? jobStatus.task_type}
            </span>
            {jobStatus.period && (
              <span style={{ fontFamily: 'var(--font-mono)', fontSize: '11px', color: 'var(--text-tertiary)', background: 'var(--bg-secondary)', padding: '1px 6px', borderRadius: '4px', border: '1px solid var(--border-light)' }}>
                {jobStatus.period}
              </span>
            )}
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
            <span style={{ ...statusStyle, borderRadius: '100px', padding: '2px 8px', fontSize: '11px', fontWeight: 500 }}>
              {jobStatus.status}
            </span>
            {jobStatus.itc_at_risk && parseFloat(jobStatus.itc_at_risk) > 0 && (
              <span style={{ fontSize: 'var(--text-xs)', color: 'var(--text-secondary)' }}>
                ITC at risk: <INRAmount amount={jobStatus.itc_at_risk} variant="risk" />
              </span>
            )}
            {jobStatus.confidence && (
              <span style={{ fontSize: '11px', fontWeight: 500, ...CONFIDENCE_STYLE[jobStatus.confidence] }}>
                {jobStatus.confidence} confidence
              </span>
            )}
          </div>
        </div>
        {jobStatus.status === 'complete' && (
          <span style={{ color: 'var(--text-tertiary)', fontSize: '12px', flexShrink: 0 }}>{open ? '▲' : '▼'}</span>
        )}
      </button>

      {/* Inline result — shown when expanded */}
      {open && result && (
        <div style={{ borderTop: '1px solid var(--border-light)', padding: '20px' }}>
          <ResultRouter result={result} />
          <DisclaimerFooter />
        </div>
      )}

      {loading && (
        <div style={{ borderTop: '1px solid var(--border-light)', padding: '16px 20px' }}>
          <p style={{ color: 'var(--text-tertiary)', fontSize: 'var(--text-sm)' }}>Loading result…</p>
        </div>
      )}

      {error && (
        <div style={{ borderTop: '1px solid var(--border-light)', padding: '16px 20px' }}>
          <p style={{ color: 'var(--danger-text)', fontSize: 'var(--text-sm)' }}>{error}</p>
        </div>
      )}
    </div>
  )
}

function ResultRouter({ result }: { result: AnalysisResult }) {
  switch (result.task_type) {
    case 'GSTR2B_RECONCILE':          return <ReconcileResult result={result} />
    case 'VENDOR_RISK_SCORE':         return <VendorRiskResult result={result} />
    case 'NOTICE_RESPONSE_DRAFT':     return <NoticeResponseResult result={result} />
    case 'FILING_CONSISTENCY_CHECK':  return <FilingConsistencyResult result={result} />
    case 'PURCHASE_REGISTER_AUDIT':   return <PurchaseAuditResult result={result} />
    case 'MULTI_PERIOD_TREND':        return <TrendResult result={result} />
    case 'RCM_LIABILITY_CHECK':       return <RCMResult result={result} />
    case 'ISD_DISTRIBUTION_CHECK':    return <ISDResult result={result} />
    case 'CASH_FLOW_IMPACT': return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3,1fr)', gap: '16px' }}>
          <Stat label="Projected ITC"    value={result.projected_itc_inr}     variant="safe" />
          <Stat label="At-Risk ITC"      value={result.at_risk_itc_inr}        variant="risk" />
          <Stat label="Net Cash Impact"  value={result.net_cash_impact_inr}    variant={parseFloat(result.net_cash_impact_inr) < 0 ? 'risk' : 'safe'} />
        </div>
        <p style={{ color: 'var(--text-secondary)', fontSize: 'var(--text-sm)', lineHeight: '1.7' }}>{result.summary}</p>
        <ConfidenceBadge confidence={result.confidence} />
      </div>
    )
    default: return <p style={{ color: 'var(--text-secondary)', fontSize: 'var(--text-sm)' }}>Result unavailable.</p>
  }
}

function Stat({ label, value, variant }: { label: string; value: string; variant: 'safe' | 'risk' }) {
  return (
    <div>
      <p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: '6px' }}>{label}</p>
      <INRAmount amount={value} variant={variant} size="xl" />
    </div>
  )
}

const STATUS_STYLE: Record<string, React.CSSProperties> = {
  complete:   { background: 'var(--success-bg)',  color: 'var(--success-text)',  border: '1px solid var(--success-border)' },
  processing: { background: 'var(--accent-subtle)', color: 'var(--accent-primary)', border: '1px solid var(--accent-border)' },
  queued:     { background: 'var(--bg-secondary)', color: 'var(--text-secondary)', border: '1px solid var(--border-medium)' },
  failed:     { background: 'var(--danger-bg)',   color: 'var(--danger-text)',   border: '1px solid var(--danger-border)' },
}

const CONFIDENCE_STYLE: Record<string, React.CSSProperties> = {
  HIGH:   { background: 'var(--success-bg)', color: 'var(--success-text)', border: '1px solid var(--success-border)', borderRadius: '100px', padding: '1px 8px' },
  MEDIUM: { background: 'var(--warning-bg)', color: 'var(--warning-text)', border: '1px solid var(--warning-border)', borderRadius: '100px', padding: '1px 8px' },
  LOW:    { background: 'var(--danger-bg)',  color: 'var(--danger-text)',  border: '1px solid var(--danger-border)',  borderRadius: '100px', padding: '1px 8px' },
}
