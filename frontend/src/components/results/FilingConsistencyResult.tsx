import type { FilingConsistencyResult as FilingConsistencyResultType } from '@/api/types'
import { INRAmount } from '@/components/shared/INRAmount'
import { ConfidenceBadge } from '@/components/shared/ConfidenceBadge'
import { DisclaimerFooter } from '@/components/shared/DisclaimerFooter'

interface Props { result: FilingConsistencyResultType }

export function FilingConsistencyResult({ result }: Props) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
      <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '16px', marginBottom: '20px' }}>
          <div>
            <p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: '6px' }}>Total Discrepancy</p>
            <INRAmount amount={result.total_discrepancy_inr} variant={parseFloat(result.total_discrepancy_inr) > 0 ? 'risk' : 'safe'} size="xl" />
          </div>
          <div>
            <p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: '6px' }}>Discrepancies Found</p>
            <span style={{ fontSize: 'var(--text-2xl)', fontWeight: 700, color: result.discrepancies.length > 0 ? 'var(--danger-text)' : 'var(--success-text)' }}>{result.discrepancies.length}</span>
          </div>
        </div>
        <p style={{ color: 'var(--text-secondary)', fontSize: 'var(--text-sm)', lineHeight: '1.7' }}>{result.summary}</p>
        <div style={{ marginTop: '12px' }}><ConfidenceBadge confidence={result.confidence} /></div>
      </div>

      {result.discrepancies.length > 0 && (
        <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)' }}>
          <h2 style={{ fontSize: 'var(--text-lg)', fontWeight: 600, color: 'var(--text-primary)', marginBottom: '16px' }}>Discrepancies</h2>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--text-sm)' }}>
            <thead>
              <tr style={{ background: 'var(--bg-secondary)' }}>
                {['Field', 'GSTR-1 Value', 'GSTR-3B Value', 'Difference', 'Severity'].map(h => (
                  <th key={h} style={{ padding: '10px 12px', textAlign: 'left', fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', fontWeight: 500, textTransform: 'uppercase', letterSpacing: '0.05em' }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {result.discrepancies.map((d, i) => (
                <tr key={i} style={{ borderBottom: '1px solid var(--border-light)' }}>
                  <td style={{ padding: '12px', color: 'var(--text-primary)', fontWeight: 500 }}>{d.field}</td>
                  <td style={{ padding: '12px', fontFamily: 'var(--font-mono)', fontSize: '13px', color: 'var(--text-primary)' }}><INRAmount amount={d.gstr1_value} variant="neutral" /></td>
                  <td style={{ padding: '12px', fontFamily: 'var(--font-mono)', fontSize: '13px', color: 'var(--text-primary)' }}><INRAmount amount={d.gstr3b_value} variant="neutral" /></td>
                  <td style={{ padding: '12px' }}><INRAmount amount={d.difference} variant={d.severity === 'MAJOR' ? 'risk' : 'pending'} /></td>
                  <td style={{ padding: '12px' }}>
                    <span style={{ borderRadius: '100px', padding: '2px 8px', fontSize: '12px', fontWeight: 500, background: d.severity === 'MAJOR' ? 'var(--danger-bg)' : 'var(--warning-bg)', color: d.severity === 'MAJOR' ? 'var(--danger-text)' : 'var(--warning-text)', border: `1px solid ${d.severity === 'MAJOR' ? 'var(--danger-border)' : 'var(--warning-border)'}` }}>{d.severity}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <DisclaimerFooter />
    </div>
  )
}
