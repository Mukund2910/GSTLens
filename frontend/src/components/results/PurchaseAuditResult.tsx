import { useState } from 'react'
import type { PurchaseAuditResult as PurchaseAuditResultType, AuditIssueType } from '@/api/types'
import { ConfidenceBadge } from '@/components/shared/ConfidenceBadge'
import { DisclaimerFooter } from '@/components/shared/DisclaimerFooter'

interface Props { result: PurchaseAuditResultType }

const ISSUE_STYLE: Record<AuditIssueType, React.CSSProperties> = {
  INVALID_GSTIN: { background: 'var(--danger-bg)', color: 'var(--danger-text)', border: '1px solid var(--danger-border)' },
  DUPLICATE: { background: 'var(--warning-bg)', color: 'var(--warning-text)', border: '1px solid var(--warning-border)' },
  MISSING_FIELD: { background: 'var(--warning-bg)', color: 'var(--warning-text)', border: '1px solid var(--warning-border)' },
  AMOUNT_ERROR: { background: 'var(--danger-bg)', color: 'var(--danger-text)', border: '1px solid var(--danger-border)' },
}
const ISSUE_LABELS: Record<AuditIssueType, string> = {
  INVALID_GSTIN: 'Invalid GSTIN',
  DUPLICATE: 'Duplicate',
  MISSING_FIELD: 'Missing Field',
  AMOUNT_ERROR: 'Amount Error',
}

export function PurchaseAuditResult({ result }: Props) {
  const [fixModal, setFixModal] = useState<{ title: string; guidance: string } | null>(null)

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '16px' }}>
        {[
          { label: 'Invoices Checked', value: result.total_invoices, color: 'var(--text-primary)' },
          { label: 'Errors Found', value: result.error_count, color: result.error_count > 0 ? 'var(--danger-text)' : 'var(--success-text)' },
          { label: 'Duplicates', value: result.duplicate_count, color: result.duplicate_count > 0 ? 'var(--warning-text)' : 'var(--success-text)' },
          { label: 'Invalid GSTINs', value: result.invalid_gstin_count, color: result.invalid_gstin_count > 0 ? 'var(--danger-text)' : 'var(--success-text)' },
        ].map(s => (
          <div key={s.label} style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '16px', textAlign: 'center', boxShadow: 'var(--shadow-sm)' }}>
            <p style={{ fontSize: 'var(--text-2xl)', fontWeight: 700, color: s.color, margin: 0 }}>{s.value}</p>
            <p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', marginTop: '4px' }}>{s.label}</p>
          </div>
        ))}
      </div>

      <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '20px', boxShadow: 'var(--shadow-sm)' }}>
        <p style={{ color: 'var(--text-secondary)', fontSize: 'var(--text-sm)', lineHeight: '1.7', marginBottom: '12px' }}>{result.summary}</p>
        <ConfidenceBadge confidence={result.confidence} />
      </div>

      {result.issues.length > 0 && (
        <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)' }}>
          <h2 style={{ fontSize: 'var(--text-lg)', fontWeight: 600, color: 'var(--text-primary)', marginBottom: '16px' }}>Issues</h2>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--text-sm)' }}>
            <thead>
              <tr style={{ background: 'var(--bg-secondary)' }}>
                {['Invoice No', 'Vendor', 'Issue Type', 'Description', 'Action'].map(h => (
                  <th key={h} style={{ padding: '10px 12px', textAlign: 'left', fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', fontWeight: 500, textTransform: 'uppercase', letterSpacing: '0.05em' }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {result.issues.map((issue, i) => (
                <tr key={i} style={{ borderBottom: '1px solid var(--border-light)' }}>
                  <td style={{ padding: '10px 12px', fontFamily: 'var(--font-mono)', fontSize: '12px', color: 'var(--text-primary)' }}>{issue.invoice_number}</td>
                  <td style={{ padding: '10px 12px', color: 'var(--text-primary)', fontWeight: 500 }}>{issue.vendor_name}</td>
                  <td style={{ padding: '10px 12px' }}>
                    <span style={{ ...ISSUE_STYLE[issue.issue_type], borderRadius: '100px', padding: '2px 8px', fontSize: '12px', fontWeight: 500 }}>{ISSUE_LABELS[issue.issue_type]}</span>
                  </td>
                  <td style={{ padding: '10px 12px', color: 'var(--text-secondary)', maxWidth: '280px' }}>{issue.description}</td>
                  <td style={{ padding: '10px 12px' }}>
                    <button onClick={() => setFixModal({ title: `Fix — ${ISSUE_LABELS[issue.issue_type]}`, guidance: issue.fix_guidance })} style={{ padding: '4px 10px', borderRadius: '6px', border: '1px solid var(--accent-border)', background: 'var(--accent-subtle)', color: 'var(--accent-primary)', fontSize: '12px', fontWeight: 500, cursor: 'pointer' }}>Fix</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {fixModal && (
        <div style={{ position: 'fixed', inset: 0, background: 'rgba(26,26,25,0.4)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 100 }} onClick={() => setFixModal(null)}>
          <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-medium)', borderRadius: '12px', padding: '24px', width: '440px', boxShadow: 'var(--shadow-lg)' }} onClick={e => e.stopPropagation()}>
            <h3 style={{ fontSize: 'var(--text-base)', fontWeight: 600, color: 'var(--text-primary)', marginBottom: '12px' }}>{fixModal.title}</h3>
            <p style={{ fontSize: 'var(--text-sm)', color: 'var(--text-secondary)', lineHeight: '1.7', marginBottom: '16px' }}>{fixModal.guidance}</p>
            <button onClick={() => setFixModal(null)} style={{ padding: '8px 16px', borderRadius: '8px', border: 'none', background: 'var(--accent-primary)', color: 'white', fontSize: 'var(--text-sm)', cursor: 'pointer', fontWeight: 500 }}>Got it</button>
          </div>
        </div>
      )}

      <DisclaimerFooter />
    </div>
  )
}
