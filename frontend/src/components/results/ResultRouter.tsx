import { ReconcileResult } from '@/components/results/ReconcileResult'
import { VendorRiskResult } from '@/components/results/VendorRiskResult'
import { NoticeResponseResult } from '@/components/results/NoticeResponseResult'
import { FilingConsistencyResult } from '@/components/results/FilingConsistencyResult'
import { PurchaseAuditResult } from '@/components/results/PurchaseAuditResult'
import { TrendResult } from '@/components/results/TrendResult'
import { RCMResult } from '@/components/results/RCMResult'
import { ISDResult } from '@/components/results/ISDResult'
import { ConfidenceBadge } from '@/components/shared/ConfidenceBadge'
import { INRAmount } from '@/components/shared/INRAmount'
import type { AnalysisResult } from '@/api/types'

interface Props {
  result: AnalysisResult
}

export function ResultRouter({ result }: Props) {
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
          <Stat label="Projected ITC"   value={result.projected_itc_inr}  variant="safe" />
          <Stat label="At-Risk ITC"     value={result.at_risk_itc_inr}    variant="risk" />
          <Stat label="Net Cash Impact" value={result.net_cash_impact_inr} variant={parseFloat(result.net_cash_impact_inr) < 0 ? 'risk' : 'safe'} />
        </div>
        <p style={{ color: 'var(--text-secondary)', fontSize: 'var(--text-sm)', lineHeight: '1.7' }}>{result.summary}</p>
        {result.confidence && <ConfidenceBadge confidence={result.confidence} />}
      </div>
    )
    default: return (
      <p style={{ color: 'var(--text-secondary)', fontSize: 'var(--text-sm)' }}>
        Result unavailable.{' '}
        {(result as unknown as Record<string, unknown>)?.task_type
          ? `(Unsupported analysis type: ${(result as unknown as Record<string, unknown>).task_type})`
          : '(Result data is missing or in an unrecognised format — please re-run the analysis.)'}
      </p>
    )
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
