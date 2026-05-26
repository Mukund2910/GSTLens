import { useState } from 'react'
import { Copy, CheckCircle, AlertTriangle, Clock } from 'lucide-react'
import type { NoticeResponseResult as NoticeResponseResultType } from '@/api/types'
import { INRAmount } from '@/components/shared/INRAmount'
import { ConfidenceBadge } from '@/components/shared/ConfidenceBadge'
import { DisclaimerFooter } from '@/components/shared/DisclaimerFooter'
import { formatDate, daysUntil } from '@/utils/formatDate'

interface Props {
  result: NoticeResponseResultType
  onMarkFiled?: (reference: string, outcome: string) => void
}

export function NoticeResponseResult({ result, onMarkFiled }: Props) {
  const [copied, setCopied] = useState(false)
  const [showFiledModal, setShowFiledModal] = useState(false)
  const [filingRef, setFilingRef] = useState('')
  const [outcome, setOutcome] = useState<'Accepted' | 'Pending' | 'Rejected'>('Accepted')
  const days = daysUntil(result.response_deadline)

  function copyResponse() {
    navigator.clipboard.writeText(result.drafted_response)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  function submitFiled() {
    onMarkFiled?.(filingRef, outcome)
    setShowFiledModal(false)
  }

  const NOTICE_COLORS: Record<string, React.CSSProperties> = {
    'ASMT-10': { background: 'var(--info-bg)', color: 'var(--info-text)', border: '1px solid var(--info-border)' },
    'DRC-01': { background: 'var(--danger-bg)', color: 'var(--danger-text)', border: '1px solid var(--danger-border)' },
    'DRC-07': { background: 'var(--danger-bg)', color: 'var(--danger-text)', border: '1px solid var(--danger-border)' },
    'DRC-03': { background: 'var(--warning-bg)', color: 'var(--warning-text)', border: '1px solid var(--warning-border)' },
    'REG-03': { background: 'var(--warning-bg)', color: 'var(--warning-text)', border: '1px solid var(--warning-border)' },
    'ADJ-01': { background: 'var(--info-bg)', color: 'var(--info-text)', border: '1px solid var(--info-border)' },
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>

      {/* Section A — Notice Summary */}
      <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)' }}>
        <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', flexWrap: 'wrap', gap: '12px', marginBottom: '16px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
            <span style={{ ...(NOTICE_COLORS[result.notice_type] ?? NOTICE_COLORS['ASMT-10']), borderRadius: '100px', padding: '4px 12px', fontSize: '13px', fontWeight: 600 }}>
              {result.notice_type}
            </span>
            {result.was_ocr_processed && (
              <span style={{ background: 'var(--warning-bg)', color: 'var(--warning-text)', border: '1px solid var(--warning-border)', borderRadius: '100px', padding: '2px 8px', fontSize: '12px', fontWeight: 500 }}>
                OCR Processed
              </span>
            )}
          </div>
          <ConfidenceBadge confidence={result.confidence} />
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: '16px', marginBottom: '16px' }}>
          <div>
            <p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-tertiary)', marginBottom: '4px' }}>Reference Number</p>
            <p style={{ fontFamily: 'var(--font-mono)', fontSize: 'var(--text-sm)', color: 'var(--text-primary)', fontWeight: 500 }}>{result.reference_number}</p>
          </div>
          <div>
            <p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-tertiary)', marginBottom: '4px' }}>Notice Date</p>
            <p style={{ fontSize: 'var(--text-sm)', color: 'var(--text-primary)' }}>{formatDate(result.notice_date)}</p>
          </div>
          <div>
            <p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-tertiary)', marginBottom: '4px' }}>Response Deadline</p>
            <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
              <p style={{ fontSize: 'var(--text-sm)', color: 'var(--text-primary)' }}>{formatDate(result.response_deadline)}</p>
              {days <= 3 && <span style={{ background: 'var(--danger-bg)', color: 'var(--danger-text)', border: '1px solid var(--danger-border)', borderRadius: '100px', padding: '1px 6px', fontSize: '11px', fontWeight: 600 }}>URGENT: {days}d left</span>}
              {days > 3 && days <= 7 && <span style={{ background: 'var(--warning-bg)', color: 'var(--warning-text)', border: '1px solid var(--warning-border)', borderRadius: '100px', padding: '1px 6px', fontSize: '11px', fontWeight: 500 }}>{days}d left</span>}
            </div>
          </div>
          {result.demand_amount_inr && (
            <div>
              <p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-tertiary)', marginBottom: '4px' }}>Demand Amount</p>
              <INRAmount amount={result.demand_amount_inr} variant="risk" size="lg" />
            </div>
          )}
        </div>

        {result.was_ocr_processed && (
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', background: 'var(--warning-bg)', border: '1px solid var(--warning-border)', borderRadius: '8px', padding: '10px 14px', color: 'var(--warning-text)', fontSize: 'var(--text-sm)' }}>
            <AlertTriangle size={14} />
            Accuracy may vary for scanned documents. Verify key details (reference number, dates, demand amount) against the original notice.
          </div>
        )}
      </div>

      {/* Section B — Drafted Response */}
      <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '16px', flexWrap: 'wrap', gap: '10px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <h2 style={{ fontSize: 'var(--text-lg)', fontWeight: 600, color: 'var(--text-primary)', margin: 0 }}>Drafted Response</h2>
            <span style={{ fontSize: '11px', color: 'var(--warning-text)', background: 'var(--warning-bg)', border: '1px solid var(--warning-border)', borderRadius: '100px', padding: '2px 8px', fontWeight: 500 }}>AI-generated — review before filing</span>
          </div>
          <div style={{ display: 'flex', gap: '8px' }}>
            <button onClick={copyResponse} style={{ display: 'flex', alignItems: 'center', gap: '6px', padding: '7px 14px', borderRadius: '8px', border: '1px solid var(--border-medium)', background: 'transparent', color: 'var(--text-primary)', fontSize: 'var(--text-sm)', cursor: 'pointer', fontWeight: 500 }}>
              {copied ? <CheckCircle size={14} /> : <Copy size={14} />}
              {copied ? 'Copied' : 'Copy Response'}
            </button>
            <button onClick={() => setShowFiledModal(true)} style={{ display: 'flex', alignItems: 'center', gap: '6px', padding: '7px 14px', borderRadius: '8px', border: 'none', background: 'var(--accent-primary)', color: 'white', fontSize: 'var(--text-sm)', cursor: 'pointer', fontWeight: 500 }}>
              <Clock size={14} />
              Mark as Filed
            </button>
          </div>
        </div>

        {/* Completeness */}
        <div style={{ marginBottom: '16px', display: 'flex', flexDirection: 'column', gap: '6px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 'var(--text-xs)', color: 'var(--text-secondary)' }}>
            <span>Response completeness</span><span>{result.completeness_score}%</span>
          </div>
          <div style={{ background: 'var(--border-light)', borderRadius: '100px', height: '6px' }}>
            <div style={{ width: `${result.completeness_score}%`, background: result.completeness_score === 100 ? 'var(--success-text)' : 'var(--warning-text)', height: '100%', borderRadius: '100px', transition: 'width 0.4s ease' }} />
          </div>
          <div style={{ display: 'flex', gap: '16px', flexWrap: 'wrap' }}>
            {result.required_sections.map(s => {
              const present = result.present_sections.includes(s)
              return (
                <span key={s} style={{ display: 'flex', alignItems: 'center', gap: '4px', fontSize: '12px', color: present ? 'var(--success-text)' : 'var(--danger-text)' }}>
                  {present ? <CheckCircle size={11} /> : <span>✗</span>}
                  {s}
                </span>
              )
            })}
          </div>
        </div>

        <pre style={{ fontFamily: 'var(--font-mono)', fontSize: '13px', background: 'var(--bg-secondary)', border: '1px solid var(--border-light)', borderRadius: '8px', padding: '20px', whiteSpace: 'pre-wrap', color: 'var(--text-primary)', margin: 0, lineHeight: '1.7' }}>
          {result.drafted_response}
        </pre>
        <DisclaimerFooter />
      </div>

      {/* Section C — Supporting Documents */}
      {result.supporting_documents.length > 0 && (
        <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)' }}>
          <h2 style={{ fontSize: 'var(--text-lg)', fontWeight: 600, color: 'var(--text-primary)', marginBottom: '16px' }}>Supporting Documents Required</h2>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
            {result.supporting_documents.map((doc, i) => (
              <label key={i} style={{ display: 'flex', alignItems: 'flex-start', gap: '10px', cursor: 'pointer' }}>
                <input type="checkbox" style={{ marginTop: '3px', accentColor: 'var(--accent-primary)', flexShrink: 0 }} />
                <span style={{ fontSize: 'var(--text-sm)', color: 'var(--text-primary)' }}>{doc}</span>
              </label>
            ))}
          </div>
        </div>
      )}

      {/* Mark as Filed Modal */}
      {showFiledModal && (
        <div style={{ position: 'fixed', inset: 0, background: 'rgba(26,26,25,0.4)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 100 }} onClick={() => setShowFiledModal(false)}>
          <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-medium)', borderRadius: '12px', padding: '24px', width: '400px', boxShadow: 'var(--shadow-lg)' }} onClick={e => e.stopPropagation()}>
            <h3 style={{ fontSize: 'var(--text-lg)', fontWeight: 600, color: 'var(--text-primary)', marginBottom: '20px' }}>Mark as Filed</h3>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
              <div>
                <label style={{ fontSize: 'var(--text-sm)', fontWeight: 500, color: 'var(--text-primary)', display: 'block', marginBottom: '6px' }}>Filing Reference Number <span style={{ color: 'var(--danger-text)' }}>*</span></label>
                <input value={filingRef} onChange={e => setFilingRef(e.target.value)} placeholder="e.g. ARN-12345678" style={{ width: '100%', padding: '8px 12px', border: '1px solid var(--border-medium)', borderRadius: '8px', background: 'var(--bg-elevated)', fontSize: 'var(--text-sm)', color: 'var(--text-primary)', outline: 'none', boxSizing: 'border-box' }} />
              </div>
              <div>
                <label style={{ fontSize: 'var(--text-sm)', fontWeight: 500, color: 'var(--text-primary)', display: 'block', marginBottom: '8px' }}>Outcome</label>
                {(['Accepted', 'Pending', 'Rejected'] as const).map(o => (
                  <label key={o} style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '6px', cursor: 'pointer', fontSize: 'var(--text-sm)', color: 'var(--text-primary)' }}>
                    <input type="radio" name="outcome" value={o} checked={outcome === o} onChange={() => setOutcome(o)} style={{ accentColor: 'var(--accent-primary)' }} />
                    {o}
                  </label>
                ))}
              </div>
              <p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-tertiary)', fontStyle: 'italic' }}>Marking outcome improves future notice responses via AI learning</p>
              <div style={{ display: 'flex', gap: '8px', justifyContent: 'flex-end' }}>
                <button onClick={() => setShowFiledModal(false)} style={{ padding: '8px 16px', borderRadius: '8px', border: '1px solid var(--border-medium)', background: 'transparent', color: 'var(--text-primary)', fontSize: 'var(--text-sm)', cursor: 'pointer', fontWeight: 500 }}>Cancel</button>
                <button onClick={submitFiled} disabled={!filingRef.trim()} style={{ padding: '8px 16px', borderRadius: '8px', border: 'none', background: filingRef.trim() ? 'var(--accent-primary)' : 'var(--border-medium)', color: 'white', fontSize: 'var(--text-sm)', cursor: filingRef.trim() ? 'pointer' : 'not-allowed', fontWeight: 500 }}>Submit</button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
