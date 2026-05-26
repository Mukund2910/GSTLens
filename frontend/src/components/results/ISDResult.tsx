import type { ISDResult as ISDResultType } from '@/api/types'
import { INRAmount } from '@/components/shared/INRAmount'
import { ConfidenceBadge } from '@/components/shared/ConfidenceBadge'
import { DisclaimerFooter } from '@/components/shared/DisclaimerFooter'

interface Props { result: ISDResultType }

export function ISDResult({ result }: Props) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
      <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)' }}>
        <p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: '8px' }}>Total Variance</p>
        <INRAmount amount={result.total_variance_inr} variant={parseFloat(result.total_variance_inr) !== 0 ? 'risk' : 'safe'} size="xl" />
        <p style={{ color: 'var(--text-secondary)', fontSize: 'var(--text-sm)', lineHeight: '1.7', marginTop: '16px', marginBottom: '12px' }}>{result.summary}</p>
        <ConfidenceBadge confidence={result.confidence} />
      </div>

      {result.distributions.length > 0 && (
        <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)' }}>
          <h2 style={{ fontSize: 'var(--text-lg)', fontWeight: 600, color: 'var(--text-primary)', marginBottom: '16px' }}>Distribution Table</h2>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--text-sm)' }}>
            <thead>
              <tr style={{ background: 'var(--bg-secondary)' }}>
                {['Branch GSTIN', 'Branch Name', 'Allocated ITC', 'Eligible ITC', 'Variance'].map(h => (
                  <th key={h} style={{ padding: '10px 12px', textAlign: 'left', fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', fontWeight: 500, textTransform: 'uppercase', letterSpacing: '0.05em' }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {result.distributions.map((d, i) => {
                const variance = parseFloat(d.variance_inr)
                return (
                  <tr key={i} style={{ borderBottom: '1px solid var(--border-light)' }}>
                    <td style={{ padding: '10px 12px', fontFamily: 'var(--font-mono)', fontSize: '12px', color: 'var(--text-secondary)' }}>{d.branch_gstin}</td>
                    <td style={{ padding: '10px 12px', color: 'var(--text-primary)', fontWeight: 500 }}>{d.branch_name}</td>
                    <td style={{ padding: '10px 12px' }}><INRAmount amount={d.allocated_itc_inr} variant="neutral" /></td>
                    <td style={{ padding: '10px 12px' }}><INRAmount amount={d.eligible_itc_inr} variant="neutral" /></td>
                    <td style={{ padding: '10px 12px' }}><INRAmount amount={d.variance_inr} variant={variance !== 0 ? 'risk' : 'safe'} /></td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
      <DisclaimerFooter />
    </div>
  )
}
