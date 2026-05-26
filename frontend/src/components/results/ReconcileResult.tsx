import { useState } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { ChevronDown, ChevronUp, Copy, CheckCircle, AlertTriangle } from 'lucide-react'
import type { ReconcileResult as ReconcileResultType, MatchStatus } from '@/api/types'
import { INRAmount } from '@/components/shared/INRAmount'
import { ConfidenceBadge } from '@/components/shared/ConfidenceBadge'
import { MatchStatusBadge } from '@/components/shared/MatchStatusBadge'
import { DisclaimerFooter } from '@/components/shared/DisclaimerFooter'
import { formatDate } from '@/utils/formatDate'
import { formatINR } from '@/utils/formatINR'

const RISK_STATUSES: MatchStatus[] = ['IN_PR_NOT_2B', 'AMOUNT_MISMATCH', 'GSTIN_INVALID', 'ITC_BLOCKED']
const PENDING_STATUSES: MatchStatus[] = ['PROBABLE_MATCH', 'FUZZY_MATCH', 'PARTIAL_ITC', 'DIFF_PERCENT']

interface Props {
  result: ReconcileResultType
}

export function ReconcileResult({ result }: Props) {
  const [statusFilter, setStatusFilter] = useState<string>('all')
  const [expandedRow, setExpandedRow] = useState<string | null>(null)
  const [copiedVendor, setCopiedVendor] = useState<string | null>(null)

  const matchPct = result.total_invoices > 0 ? (result.matched_count / result.total_invoices) * 100 : 0

  const filteredResults = result.match_results.filter((mr) => {
    if (statusFilter === 'all') return true
    if (statusFilter === 'matched') return mr.match_status === 'MATCHED' || mr.match_status === 'FUZZY_MATCH'
    if (statusFilter === 'at_risk') return RISK_STATUSES.includes(mr.match_status)
    if (statusFilter === 'pending') return PENDING_STATUSES.includes(mr.match_status)
    return mr.match_status === statusFilter
  })

  function copyText(text: string, vendorGstin: string) {
    navigator.clipboard.writeText(text)
    setCopiedVendor(vendorGstin)
    setTimeout(() => setCopiedVendor(null), 2000)
  }

  const FILTER_OPTIONS = [
    { value: 'all', label: 'All' },
    { value: 'matched', label: 'Matched' },
    { value: 'at_risk', label: 'At Risk' },
    { value: 'pending', label: 'Pending' },
    { value: 'AMOUNT_MISMATCH', label: 'Mismatch' },
    { value: 'REVERSE_CHARGE', label: 'Reverse Charge' },
  ]

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>

      {/* Section A — Financial Summary */}
      <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)' }}>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '24px', marginBottom: '20px' }}>
          <div>
            <p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: '6px' }}>ITC Safe to Claim</p>
            <INRAmount amount={result.itc_safe_inr} variant="safe" size="xl" />
          </div>
          <div>
            <p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: '6px' }}>ITC At Risk</p>
            <INRAmount amount={result.itc_at_risk_inr} variant="risk" size="xl" />
          </div>
          <div>
            <p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: '6px' }}>Pending Confirmation</p>
            <INRAmount amount={result.itc_pending_confirmation_inr} variant="pending" size="xl" />
          </div>
        </div>

        <div style={{ marginBottom: '12px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '6px', fontSize: 'var(--text-sm)', color: 'var(--text-secondary)' }}>
            <span>{result.matched_count} of {result.total_invoices} invoices matched ({matchPct.toFixed(1)}%)</span>
          </div>
          <div style={{ background: 'var(--border-light)', borderRadius: '100px', height: '6px' }}>
            <div style={{ width: `${matchPct}%`, background: 'var(--success-text)', height: '100%', borderRadius: '100px', transition: 'width 0.4s ease' }} />
          </div>
        </div>

        <ConfidenceBadge confidence={result.confidence} />
      </div>

      {/* Section B — AI Summary */}
      <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '16px' }}>
          <h2 style={{ fontSize: 'var(--text-lg)', fontWeight: 600, color: 'var(--text-primary)', margin: 0 }}>Analysis Summary</h2>
          <span style={{ fontSize: '11px', color: 'var(--warning-text)', background: 'var(--warning-bg)', border: '1px solid var(--warning-border)', borderRadius: '100px', padding: '2px 8px', fontWeight: 500 }}>AI-generated</span>
        </div>
        <p style={{ color: 'var(--text-secondary)', lineHeight: '1.7', fontSize: 'var(--text-base)', marginBottom: '16px' }}>{result.summary}</p>
        {result.action_items.length > 0 && (
          <ol style={{ paddingLeft: '20px', display: 'flex', flexDirection: 'column', gap: '8px' }}>
            {result.action_items.map((item, i) => (
              <li key={i} style={{ color: 'var(--text-primary)', fontSize: 'var(--text-sm)' }}>{item}</li>
            ))}
          </ol>
        )}
        {result.requires_ca_review && (
          <div style={{ marginTop: '16px', display: 'flex', alignItems: 'center', gap: '8px', background: 'var(--danger-bg)', border: '1px solid var(--danger-border)', borderRadius: '8px', padding: '10px 14px', color: 'var(--danger-text)', fontSize: 'var(--text-sm)', fontWeight: 500 }}>
            <AlertTriangle size={14} /> ⚠ Manual review required before filing
          </div>
        )}
        <DisclaimerFooter />
      </div>

      {/* Section C — Match Results Table */}
      <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '16px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <h2 style={{ fontSize: 'var(--text-lg)', fontWeight: 600, color: 'var(--text-primary)', margin: 0 }}>Invoice-Level Results</h2>
            <span style={{ fontSize: '12px', color: 'var(--text-secondary)', background: 'var(--bg-secondary)', border: '1px solid var(--border-light)', borderRadius: '100px', padding: '2px 8px' }}>{result.match_results.length}</span>
          </div>
          <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
            {FILTER_OPTIONS.map(({ value, label }) => (
              <button
                key={value}
                onClick={() => setStatusFilter(value)}
                style={{
                  padding: '4px 12px',
                  borderRadius: '100px',
                  fontSize: '12px',
                  fontWeight: 500,
                  cursor: 'pointer',
                  border: statusFilter === value ? '1px solid var(--accent-primary)' : '1px solid var(--border-medium)',
                  background: statusFilter === value ? 'var(--accent-subtle)' : 'transparent',
                  color: statusFilter === value ? 'var(--accent-primary)' : 'var(--text-secondary)',
                  transition: 'all 150ms ease',
                }}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--text-sm)' }}>
            <thead>
              <tr style={{ background: 'var(--bg-secondary)' }}>
                {['Vendor', 'Invoice No', 'Date', 'Amount', 'GST', 'Status', 'ITC Impact', 'Action'].map((h) => (
                  <th key={h} style={{ padding: '10px 12px', textAlign: 'left', fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', fontWeight: 500, textTransform: 'uppercase', letterSpacing: '0.05em', whiteSpace: 'nowrap' }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {filteredResults.map((mr, idx) => {
                const key = `${mr.invoice_number}-${idx}`
                const isExpanded = expandedRow === key
                const isAtRisk = RISK_STATUSES.includes(mr.match_status)
                const isPending = PENDING_STATUSES.includes(mr.match_status)

                return (
                  <>
                    <tr
                      key={key}
                      onClick={() => setExpandedRow(isExpanded ? null : key)}
                      style={{ borderBottom: '1px solid var(--border-light)', cursor: 'pointer', transition: 'background 150ms ease' }}
                      onMouseEnter={(e) => (e.currentTarget.style.background = 'var(--bg-overlay)')}
                      onMouseLeave={(e) => (e.currentTarget.style.background = '')}
                    >
                      <td style={{ padding: '10px 12px', color: 'var(--text-primary)', fontWeight: 500 }}>{mr.vendor_name}</td>
                      <td style={{ padding: '10px 12px', fontFamily: 'var(--font-mono)', fontSize: '12px', color: 'var(--text-secondary)' }}>{mr.invoice_number}</td>
                      <td style={{ padding: '10px 12px', color: 'var(--text-secondary)', whiteSpace: 'nowrap' }}>{formatDate(mr.invoice_date)}</td>
                      <td style={{ padding: '10px 12px', fontFamily: 'var(--font-mono)', color: 'var(--text-primary)' }}>{formatINR(mr.taxable_value)}</td>
                      <td style={{ padding: '10px 12px', fontFamily: 'var(--font-mono)', color: 'var(--text-secondary)' }}>{formatINR(mr.total_tax)}</td>
                      <td style={{ padding: '10px 12px' }}><MatchStatusBadge status={mr.match_status} /></td>
                      <td style={{ padding: '10px 12px' }}>
                        <INRAmount amount={mr.itc_impact} variant={isAtRisk ? 'risk' : isPending ? 'pending' : 'safe'} />
                      </td>
                      <td style={{ padding: '10px 12px' }}>
                        {mr.match_status === 'IN_PR_NOT_2B' && <span style={{ fontSize: '11px', color: 'var(--accent-primary)', fontWeight: 500, cursor: 'pointer' }}>Chase Vendor</span>}
                        {mr.match_status === 'PROBABLE_MATCH' && <span style={{ fontSize: '11px', color: 'var(--warning-text)', fontWeight: 500, cursor: 'pointer' }}>Confirm</span>}
                        {mr.match_status === 'AMOUNT_MISMATCH' && <span style={{ fontSize: '11px', color: 'var(--danger-text)', fontWeight: 500, cursor: 'pointer' }}>View Diff</span>}
                        {isExpanded ? <ChevronUp size={12} style={{ color: 'var(--text-tertiary)', marginLeft: '4px' }} /> : <ChevronDown size={12} style={{ color: 'var(--text-tertiary)', marginLeft: '4px' }} />}
                      </td>
                    </tr>
                    {isExpanded && (
                      <tr key={`${key}-expanded`}>
                        <td colSpan={8} style={{ padding: 0 }}>
                          <AnimatePresence>
                            <motion.div
                              initial={{ height: 0, opacity: 0 }}
                              animate={{ height: 'auto', opacity: 1 }}
                              exit={{ height: 0, opacity: 0 }}
                              transition={{ duration: 0.2, ease: [0.4, 0, 0.2, 1] }}
                              style={{ overflow: 'hidden' }}
                            >
                              <div style={{ padding: '16px', background: 'var(--bg-secondary)', borderBottom: '1px solid var(--border-light)' }}>
                                {mr.mismatch_explanation && (
                                  <div style={{ marginBottom: '12px', padding: '12px', background: 'var(--bg-elevated)', borderRadius: '8px', border: '1px solid var(--border-light)' }}>
                                    <p style={{ fontWeight: 500, fontSize: 'var(--text-sm)', marginBottom: '6px', color: 'var(--text-primary)' }}>Why this mismatch?</p>
                                    <p style={{ fontSize: 'var(--text-sm)', color: 'var(--text-secondary)', marginBottom: '8px' }}>{mr.mismatch_explanation.plain_english_reason}</p>
                                    <p style={{ fontSize: 'var(--text-sm)', color: 'var(--text-primary)', fontWeight: 500 }}>Recommended action: <span style={{ fontWeight: 400, color: 'var(--text-secondary)' }}>{mr.mismatch_explanation.recommended_action}</span></p>
                                  </div>
                                )}
                                {mr.mismatch_details.length > 0 && (
                                  <div>
                                    <p style={{ fontWeight: 500, fontSize: 'var(--text-sm)', marginBottom: '8px', color: 'var(--text-secondary)' }}>Field-level diff</p>
                                    <table style={{ width: '100%', fontSize: '12px', borderCollapse: 'collapse' }}>
                                      <thead>
                                        <tr>
                                          {['Field', 'Purchase Register', 'GSTR-2B', 'Difference'].map((h) => (
                                            <th key={h} style={{ textAlign: 'left', padding: '4px 8px', color: 'var(--text-tertiary)', fontWeight: 500 }}>{h}</th>
                                          ))}
                                        </tr>
                                      </thead>
                                      <tbody>
                                        {mr.mismatch_details.map((d, i) => (
                                          <tr key={i} style={{ borderTop: '1px solid var(--border-light)' }}>
                                            <td style={{ padding: '6px 8px', fontFamily: 'var(--font-mono)', color: 'var(--text-primary)' }}>{d.field}</td>
                                            <td style={{ padding: '6px 8px', fontFamily: 'var(--font-mono)', color: 'var(--text-primary)' }}>{d.pr_value}</td>
                                            <td style={{ padding: '6px 8px', fontFamily: 'var(--font-mono)', color: 'var(--text-primary)' }}>{d.gstr2b_value}</td>
                                            <td style={{ padding: '6px 8px', fontFamily: 'var(--font-mono)', color: d.difference ? 'var(--danger-text)' : 'var(--text-tertiary)' }}>{d.difference ?? '—'}</td>
                                          </tr>
                                        ))}
                                      </tbody>
                                    </table>
                                  </div>
                                )}
                              </div>
                            </motion.div>
                          </AnimatePresence>
                        </td>
                      </tr>
                    )}
                  </>
                )
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* Section D — Vendor Risk Summary */}
      {result.vendor_risk_scores.length > 0 && (
        <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)' }}>
          <h2 style={{ fontSize: 'var(--text-lg)', fontWeight: 600, color: 'var(--text-primary)', marginBottom: '16px' }}>Vendor Risk Scores</h2>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--text-sm)' }}>
            <thead>
              <tr style={{ background: 'var(--bg-secondary)' }}>
                {['Vendor', 'GSTIN', 'Risk Tier', 'Match Rate', 'ITC At Risk', 'Months'].map((h) => (
                  <th key={h} style={{ padding: '10px 12px', textAlign: 'left', fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', fontWeight: 500, textTransform: 'uppercase', letterSpacing: '0.05em' }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {result.vendor_risk_scores.map((v) => (
                <tr key={v.vendor_gstin} style={{ borderBottom: '1px solid var(--border-light)' }}>
                  <td style={{ padding: '10px 12px', fontWeight: 500, color: 'var(--text-primary)' }}>{v.vendor_name}</td>
                  <td style={{ padding: '10px 12px', fontFamily: 'var(--font-mono)', fontSize: '12px', color: 'var(--text-secondary)' }}>{v.vendor_gstin}</td>
                  <td style={{ padding: '10px 12px' }}>
                    <span style={{
                      borderRadius: '100px', padding: '2px 8px', fontSize: '12px', fontWeight: 500,
                      background: v.risk_tier === 'HIGH' ? 'var(--danger-bg)' : v.risk_tier === 'MEDIUM' ? 'var(--warning-bg)' : 'var(--success-bg)',
                      color: v.risk_tier === 'HIGH' ? 'var(--danger-text)' : v.risk_tier === 'MEDIUM' ? 'var(--warning-text)' : 'var(--success-text)',
                      border: `1px solid ${v.risk_tier === 'HIGH' ? 'var(--danger-border)' : v.risk_tier === 'MEDIUM' ? 'var(--warning-border)' : 'var(--success-border)'}`,
                    }}>
                      {v.risk_tier}
                    </span>
                  </td>
                  <td style={{ padding: '10px 12px', color: 'var(--text-primary)' }}>{v.match_rate_pct.toFixed(1)}%</td>
                  <td style={{ padding: '10px 12px' }}><INRAmount amount={v.itc_at_risk_inr} variant={parseFloat(v.itc_at_risk_inr) > 0 ? 'risk' : 'neutral'} /></td>
                  <td style={{ padding: '10px 12px', color: 'var(--text-secondary)' }}>{v.months_analysed}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Vendor Chase Messages */}
      {result.vendor_messages.length > 0 && (
        <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)' }}>
          <h2 style={{ fontSize: 'var(--text-lg)', fontWeight: 600, color: 'var(--text-primary)', marginBottom: '16px' }}>Vendor Chase Messages</h2>
          {result.vendor_messages.map((vm) => (
            <div key={vm.vendor_gstin} style={{ marginBottom: '16px', border: '1px solid var(--border-light)', borderRadius: '8px', overflow: 'hidden' }}>
              <div style={{ padding: '12px 16px', background: 'var(--bg-secondary)', fontWeight: 500, fontSize: 'var(--text-sm)', color: 'var(--text-primary)' }}>{vm.vendor_name} <span style={{ fontFamily: 'var(--font-mono)', fontSize: '11px', color: 'var(--text-tertiary)', fontWeight: 400 }}>({vm.vendor_gstin})</span></div>
              <div style={{ padding: '16px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '8px' }}>
                    <p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', fontWeight: 500, textTransform: 'uppercase', letterSpacing: '0.05em' }}>Email</p>
                    <button onClick={() => copyText(`Subject: ${vm.email_subject}\n\n${vm.email_body}`, `${vm.vendor_gstin}-email`)} style={{ display: 'flex', alignItems: 'center', gap: '4px', fontSize: '11px', color: 'var(--accent-primary)', background: 'none', border: 'none', cursor: 'pointer' }}>
                      {copiedVendor === `${vm.vendor_gstin}-email` ? <CheckCircle size={11} /> : <Copy size={11} />}
                      {copiedVendor === `${vm.vendor_gstin}-email` ? 'Copied' : 'Copy Email'}
                    </button>
                  </div>
                  <pre style={{ fontFamily: 'var(--font-mono)', fontSize: '12px', background: 'var(--bg-secondary)', border: '1px solid var(--border-light)', borderRadius: '6px', padding: '12px', whiteSpace: 'pre-wrap', color: 'var(--text-primary)', margin: 0, lineHeight: '1.6' }}>{vm.email_body}</pre>
                </div>
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '8px' }}>
                    <p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', fontWeight: 500, textTransform: 'uppercase', letterSpacing: '0.05em' }}>WhatsApp</p>
                    <button onClick={() => copyText(vm.whatsapp_message, `${vm.vendor_gstin}-wa`)} style={{ display: 'flex', alignItems: 'center', gap: '4px', fontSize: '11px', color: 'var(--accent-primary)', background: 'none', border: 'none', cursor: 'pointer' }}>
                      {copiedVendor === `${vm.vendor_gstin}-wa` ? <CheckCircle size={11} /> : <Copy size={11} />}
                      {copiedVendor === `${vm.vendor_gstin}-wa` ? 'Copied' : 'Copy Message'}
                    </button>
                  </div>
                  <p style={{ fontFamily: 'var(--font-mono)', fontSize: '12px', background: 'var(--bg-secondary)', border: '1px solid var(--border-light)', borderRadius: '6px', padding: '12px', color: 'var(--text-primary)', margin: 0, lineHeight: '1.6' }}>{vm.whatsapp_message}</p>
                </div>
                <p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-tertiary)', fontStyle: 'italic' }}>Review before sending. AI-generated.</p>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
