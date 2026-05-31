import { useState } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { ChevronDown, ChevronUp, Copy, CheckCircle, AlertTriangle } from 'lucide-react'
import type { ReconcileResult as ReconcileResultType, MatchResult, MatchStatus } from '@/api/types'
import { INRAmount } from '@/components/shared/INRAmount'
import { ConfidenceBadge } from '@/components/shared/ConfidenceBadge'
import { MatchStatusBadge } from '@/components/shared/MatchStatusBadge'
import { DisclaimerFooter } from '@/components/shared/DisclaimerFooter'
import { formatDate } from '@/utils/formatDate'
import { formatINR } from '@/utils/formatINR'

// ── Status groupings (mirrors Claude web report sections) ──────────────────────

const SECTION_2A: MatchStatus[] = ['AMOUNT_MISMATCH', 'DATE_MISMATCH', 'DIFF_PERCENT']
const SECTION_2B: MatchStatus[] = ['FUZZY_MATCH', 'PROBABLE_MATCH']  // invoice no. differs, amounts agree
const SECTION_2C: MatchStatus[] = ['IN_PR_NOT_2B', 'GSTIN_INVALID']
const SECTION_2D: MatchStatus[] = ['IN_2B_NOT_PR']
// DUPLICATE_IN_PR is a distinct PR-quality problem, not a supplier-filing gap —
// it gets its own section rather than sitting under "Supplier Has Not Filed".
const SECTION_DUP: MatchStatus[] = ['DUPLICATE_IN_PR']
const SECTION_MATCHED: MatchStatus[] = ['MATCHED', 'ITC_BLOCKED', 'PARTIAL_ITC', 'REVERSE_CHARGE']

interface Props {
  result: ReconcileResultType
}

// ── Shared table header row ────────────────────────────────────────────────────

function TableHead({ cols }: { cols: string[] }) {
  return (
    <thead>
      <tr style={{ background: 'var(--bg-secondary)' }}>
        {cols.map((h) => (
          <th key={h} style={{ padding: '8px 12px', textAlign: 'left', fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', fontWeight: 500, textTransform: 'uppercase', letterSpacing: '0.05em', whiteSpace: 'nowrap' }}>{h}</th>
        ))}
      </tr>
    </thead>
  )
}

// ── Expandable invoice row ─────────────────────────────────────────────────────

function InvoiceRow({ mr, idx, expandedRow, setExpandedRow }: {
  mr: MatchResult & { vendor_name?: string; vendor_gstin?: string; invoice_date?: string; total_value?: string; itc_impact?: string }
  idx: number
  expandedRow: string | null
  setExpandedRow: (k: string | null) => void
}) {
  const key = `${mr.invoice_number}-${idx}`
  const isExpanded = expandedRow === key
  const isAtRisk = SECTION_2C.includes(mr.match_status) || SECTION_DUP.includes(mr.match_status)
  const isPending = SECTION_2B.includes(mr.match_status)

  const actionLabel = () => {
    if (mr.match_status === 'IN_PR_NOT_2B') return 'Chase Vendor'
    if (mr.match_status === 'IN_2B_NOT_PR') return 'Book Entry'
    if (mr.match_status === 'DUPLICATE_IN_PR') return 'Remove Duplicate'
    if (isPending) return 'Confirm'
    if (mr.match_status === 'AMOUNT_MISMATCH') return 'View Diff'
    return null
  }

  return (
    <>
      <tr
        onClick={() => setExpandedRow(isExpanded ? null : key)}
        style={{ borderBottom: '1px solid var(--border-light)', cursor: 'pointer', transition: 'background 150ms ease' }}
        onMouseEnter={(e) => (e.currentTarget.style.background = 'var(--bg-overlay)')}
        onMouseLeave={(e) => (e.currentTarget.style.background = '')}
      >
        <td style={{ padding: '10px 12px', color: 'var(--text-primary)', fontWeight: 500, maxWidth: '180px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
          {mr.vendor_name || mr.vendor_gstin || '—'}
        </td>
        <td style={{ padding: '10px 12px', fontFamily: 'var(--font-mono)', fontSize: '12px', color: 'var(--text-secondary)' }}>{mr.invoice_number}</td>
        <td style={{ padding: '10px 12px', color: 'var(--text-secondary)', whiteSpace: 'nowrap' }}>{mr.invoice_date ? formatDate(mr.invoice_date) : '—'}</td>
        <td style={{ padding: '10px 12px', fontFamily: 'var(--font-mono)', color: 'var(--text-primary)' }}>
          {mr.total_value && mr.total_value !== '0' ? formatINR(mr.total_value) : '—'}
        </td>
        <td style={{ padding: '10px 12px' }}><MatchStatusBadge status={mr.match_status} /></td>
        <td style={{ padding: '10px 12px' }}>
          <INRAmount amount={mr.itc_impact ?? '0'} variant={isAtRisk ? 'risk' : isPending ? 'pending' : 'safe'} />
        </td>
        <td style={{ padding: '10px 12px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
            {actionLabel() && (
              <span style={{ fontSize: '11px', color: isAtRisk ? 'var(--danger-text)' : 'var(--accent-primary)', fontWeight: 500 }}>
                {actionLabel()}
              </span>
            )}
            {isExpanded ? <ChevronUp size={12} style={{ color: 'var(--text-tertiary)' }} /> : <ChevronDown size={12} style={{ color: 'var(--text-tertiary)' }} />}
          </div>
        </td>
      </tr>
      {isExpanded && (
        <tr>
          <td colSpan={7} style={{ padding: 0 }}>
            <AnimatePresence>
              <motion.div
                initial={{ height: 0, opacity: 0 }}
                animate={{ height: 'auto', opacity: 1 }}
                exit={{ height: 0, opacity: 0 }}
                transition={{ duration: 0.2, ease: [0.4, 0, 0.2, 1] }}
                style={{ overflow: 'hidden' }}
              >
                <div style={{ padding: '16px', background: 'var(--bg-secondary)', borderBottom: '1px solid var(--border-light)' }}>
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '12px', marginBottom: mr.mismatch_explanation ? '12px' : 0 }}>
                    <div>
                      <p style={{ fontSize: '11px', color: 'var(--text-tertiary)', marginBottom: '2px' }}>GSTIN</p>
                      <p style={{ fontSize: '12px', fontFamily: 'var(--font-mono)', color: 'var(--text-primary)' }}>{mr.vendor_gstin || '—'}</p>
                    </div>
                    {(mr as unknown as Record<string,string>).gstr2b_invoice && (
                      <div>
                        <p style={{ fontSize: '11px', color: 'var(--text-tertiary)', marginBottom: '2px' }}>GSTR-2B Invoice No</p>
                        <p style={{ fontSize: '12px', fontFamily: 'var(--font-mono)', color: 'var(--text-primary)' }}>{(mr as unknown as Record<string,string>).gstr2b_invoice}</p>
                      </div>
                    )}
                    <div>
                      <p style={{ fontSize: '11px', color: 'var(--text-tertiary)', marginBottom: '2px' }}>Match Basis</p>
                      <p style={{ fontSize: '12px', fontFamily: 'var(--font-mono)', color: 'var(--text-secondary)' }}>{(mr as unknown as Record<string,string>).match_basis || '—'}</p>
                    </div>
                  </div>
                  {mr.mismatch_explanation && (
                    <div style={{ padding: '12px', background: 'var(--bg-elevated)', borderRadius: '8px', border: '1px solid var(--border-light)' }}>
                      <p style={{ fontWeight: 500, fontSize: 'var(--text-sm)', marginBottom: '6px', color: 'var(--text-primary)' }}>Root cause</p>
                      <p style={{ fontSize: 'var(--text-sm)', color: 'var(--text-secondary)', marginBottom: '8px' }}>{mr.mismatch_explanation.plain_english_reason}</p>
                      <p style={{ fontSize: 'var(--text-sm)', color: 'var(--text-primary)', fontWeight: 500 }}>Action: <span style={{ fontWeight: 400, color: 'var(--text-secondary)' }}>{mr.mismatch_explanation.recommended_action}</span></p>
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
}

// ── Section wrapper ────────────────────────────────────────────────────────────

function Section({ title, badge, badgeColor, children }: {
  title: string
  badge?: string | number
  badgeColor?: 'risk' | 'warning' | 'safe' | 'neutral'
  children: React.ReactNode
}) {
  const bgMap = { risk: 'var(--danger-bg)', warning: 'var(--warning-bg)', safe: 'var(--success-bg)', neutral: 'var(--bg-secondary)' }
  const colorMap = { risk: 'var(--danger-text)', warning: 'var(--warning-text)', safe: 'var(--success-text)', neutral: 'var(--text-secondary)' }
  return (
    <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '16px' }}>
        <h2 style={{ fontSize: 'var(--text-lg)', fontWeight: 600, color: 'var(--text-primary)', margin: 0 }}>{title}</h2>
        {badge !== undefined && (
          <span style={{
            fontSize: '12px', fontWeight: 500, borderRadius: '100px', padding: '2px 8px',
            background: badgeColor ? bgMap[badgeColor] : 'var(--bg-secondary)',
            color: badgeColor ? colorMap[badgeColor] : 'var(--text-secondary)',
            border: `1px solid ${badgeColor === 'risk' ? 'var(--danger-border)' : badgeColor === 'warning' ? 'var(--warning-border)' : badgeColor === 'safe' ? 'var(--success-border)' : 'var(--border-medium)'}`,
          }}>
            {badge}
          </span>
        )}
      </div>
      {children}
    </div>
  )
}

// ── Invoice table section ──────────────────────────────────────────────────────

function InvoiceTable({ rows, expandedRow, setExpandedRow }: {
  rows: MatchResult[]
  expandedRow: string | null
  setExpandedRow: (k: string | null) => void
}) {
  if (rows.length === 0) return <p style={{ color: 'var(--text-tertiary)', fontSize: 'var(--text-sm)', textAlign: 'center', padding: '16px 0' }}>None this period</p>
  return (
    <div style={{ overflowX: 'auto' }}>
      <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--text-sm)' }}>
        <TableHead cols={['Vendor', 'Invoice No', 'Date', 'Amount', 'Status', 'ITC Impact', 'Action']} />
        <tbody>
          {rows.map((mr, idx) => (
            <InvoiceRow key={`${mr.invoice_number}-${idx}`} mr={mr} idx={idx} expandedRow={expandedRow} setExpandedRow={setExpandedRow} />
          ))}
        </tbody>
      </table>
    </div>
  )
}

// ── Main component ─────────────────────────────────────────────────────────────

export function ReconcileResult({ result }: Props) {
  const [expandedRow, setExpandedRow] = useState<string | null>(null)
  const [copiedVendor, setCopiedVendor] = useState<string | null>(null)

  const totalInvoices = result.total_invoices ?? (result as unknown as Record<string, number>).total_pr_invoices ?? 0

  // Effective match = exact + fuzzy + probable (all represent some form of reconciled invoice)
  const confirmedCount = result.matched_count + (result.fuzzy_match_count ?? 0)
  const probableCount  = result.probable_match_count ?? 0
  const effectiveMatchPct = totalInvoices > 0 ? (confirmedCount / totalInvoices) * 100 : 0

  const matchResults = result.match_results ?? []

  const section2a = matchResults.filter((mr) => SECTION_2A.includes(mr.match_status))
  const section2b = matchResults.filter((mr) => SECTION_2B.includes(mr.match_status))
  const section2c = matchResults.filter((mr) => SECTION_2C.includes(mr.match_status))
  const section2d = matchResults.filter((mr) => SECTION_2D.includes(mr.match_status))
  const sectionDup = matchResults.filter((mr) => SECTION_DUP.includes(mr.match_status))
  const sectionMatched = matchResults.filter((mr) => SECTION_MATCHED.includes(mr.match_status))

  const cdnrNotes = (result as unknown as Record<string, unknown[]>).cdnr_notes as Array<Record<string, unknown>> | undefined ?? []

  // Validation layers (Layer 1 structural + Layer 3 reviewer) — surfaced to the CA
  const breakdown = result.confidence?.breakdown
  const layer1Issues = breakdown?.layer1_issues ?? []
  const layer2Issues = breakdown?.layer2_issues ?? []
  const reviewerNotes = breakdown?.reviewer_notes ?? ''
  const reviewerBullets = reviewerNotes
    ? reviewerNotes.split(/\n+/).map((s) => s.replace(/^[-•*]\s*/, '').trim()).filter(Boolean)
    : []

  // Issue 6: GSTINs that appear only in GSTR-2B (unbooked) — used to annotate HIGH-risk
  // vendors whose ITC at risk is ₹0 because nothing was claimed yet.
  const unbookedGstins = new Set(
    matchResults
      .filter((mr) => mr.match_status === 'IN_2B_NOT_PR')
      .map((mr) => mr.vendor_gstin)
      .filter(Boolean),
  )

  function copyText(text: string, key: string) {
    navigator.clipboard.writeText(text)
    setCopiedVendor(key)
    setTimeout(() => setCopiedVendor(null), 2000)
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>

      {/* Section 1 — ITC Summary */}
      <Section title="Section 1 — Overall ITC Summary">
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
            <p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: '6px' }}>Pending Confirmation ({probableCount} invoices)</p>
            <INRAmount amount={result.itc_pending_confirmation_inr} variant="pending" size="xl" />
          </div>
        </div>

        {/* Match progress bar */}
        <div style={{ marginBottom: '16px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '6px', fontSize: 'var(--text-sm)', color: 'var(--text-secondary)' }}>
            <span>
              {confirmedCount} confirmed + {probableCount} probable of {totalInvoices} invoices
              {' '}({effectiveMatchPct.toFixed(1)}% confirmed)
            </span>
          </div>
          <div style={{ background: 'var(--border-light)', borderRadius: '100px', height: '6px', display: 'flex' }}>
            <div style={{ width: `${effectiveMatchPct}%`, background: 'var(--success-text)', height: '100%', borderRadius: '100px', transition: 'width 0.4s ease' }} />
            <div style={{ width: `${totalInvoices > 0 ? (probableCount / totalInvoices) * 100 : 0}%`, background: 'var(--warning-text)', height: '100%', opacity: 0.5, borderRadius: '100px', transition: 'width 0.4s ease' }} />
          </div>
          <div style={{ display: 'flex', gap: '16px', marginTop: '6px', fontSize: '11px', color: 'var(--text-tertiary)' }}>
            <span style={{ display: 'flex', alignItems: 'center', gap: '4px' }}><span style={{ width: '8px', height: '8px', borderRadius: '50%', background: 'var(--success-text)', display: 'inline-block' }} /> Confirmed match</span>
            <span style={{ display: 'flex', alignItems: 'center', gap: '4px' }}><span style={{ width: '8px', height: '8px', borderRadius: '50%', background: 'var(--warning-text)', display: 'inline-block', opacity: 0.6 }} /> Probable match (needs verification)</span>
          </div>
        </div>

        {result.confidence && <ConfidenceBadge confidence={result.confidence} />}
      </Section>

      {/* AI Summary */}
      <Section title="Analysis Summary" badge="AI-generated">
        <p style={{ color: 'var(--text-secondary)', lineHeight: '1.7', fontSize: 'var(--text-base)', marginBottom: '16px' }}>{result.summary}</p>
        {(result.action_items?.length ?? 0) > 0 && (
          <ol style={{ paddingLeft: '20px', display: 'flex', flexDirection: 'column', gap: '8px' }}>
            {result.action_items.map((item, i) => (
              <li key={i} style={{ color: 'var(--text-primary)', fontSize: 'var(--text-sm)' }}>{item}</li>
            ))}
          </ol>
        )}
        {result.requires_ca_review && (
          <div style={{ marginTop: '16px', display: 'flex', alignItems: 'center', gap: '8px', background: 'var(--danger-bg)', border: '1px solid var(--danger-border)', borderRadius: '8px', padding: '10px 14px', color: 'var(--danger-text)', fontSize: 'var(--text-sm)', fontWeight: 500 }}>
            <AlertTriangle size={14} /> Manual review required before filing
          </div>
        )}
        <DisclaimerFooter />
      </Section>

      {/* Validation & Review — all three layers always shown (Passed or Issues) */}
      {breakdown && (
        <Section title="Validation & Review">
          {/* Layer 1 — structural checks */}
          <div style={{ marginBottom: '20px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              {breakdown.layer1_passed
                ? <CheckCircle size={16} style={{ color: 'var(--success-text)' }} />
                : <AlertTriangle size={16} style={{ color: 'var(--warning-text)' }} />}
              <span style={{ fontSize: 'var(--text-sm)', fontWeight: 600, color: 'var(--text-primary)' }}>
                Layer 1 — Structural checks: {breakdown.layer1_passed ? 'Passed' : 'Issues found'}
              </span>
            </div>
            {!breakdown.layer1_passed && layer1Issues.length > 0 && (
              <ul style={{ margin: '8px 0 0', paddingLeft: '32px', display: 'flex', flexDirection: 'column', gap: '4px' }}>
                {layer1Issues.map((issue, i) => (
                  <li key={i} style={{ fontSize: 'var(--text-sm)', color: 'var(--warning-text)' }}>{issue}</li>
                ))}
              </ul>
            )}
          </div>

          {/* Layer 2 — data consistency & language calibration (always shown) */}
          <div style={{ marginBottom: '20px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              {layer2Issues.length === 0
                ? <CheckCircle size={16} style={{ color: 'var(--success-text)' }} />
                : <AlertTriangle size={16} style={{ color: 'var(--warning-text)' }} />}
              <span style={{ fontSize: 'var(--text-sm)', fontWeight: 600, color: 'var(--text-primary)' }}>
                Layer 2 — Data consistency: {layer2Issues.length === 0 ? 'Passed' : 'Issues found'}
              </span>
            </div>
            {layer2Issues.length > 0 && (
              <ul style={{ margin: '8px 0 0', paddingLeft: '32px', display: 'flex', flexDirection: 'column', gap: '4px' }}>
                {layer2Issues.map((issue, i) => (
                  <li key={i} style={{ fontSize: 'var(--text-sm)', color: 'var(--warning-text)' }}>{issue}</li>
                ))}
              </ul>
            )}
          </div>

          {/* Layer 3 — independent AI reviewer */}
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              {breakdown.layer3_passed
                ? <CheckCircle size={16} style={{ color: 'var(--success-text)' }} />
                : <AlertTriangle size={16} style={{ color: 'var(--warning-text)' }} />}
              <span style={{ fontSize: 'var(--text-sm)', fontWeight: 600, color: 'var(--text-primary)' }}>
                Layer 3 — Independent AI reviewer: {breakdown.layer3_passed ? 'Passed' : 'Concerns raised'}
              </span>
            </div>
            {reviewerBullets.length > 0 && (
              <div style={{ marginTop: '10px', background: 'var(--warning-bg)', border: '1px solid var(--warning-border)', borderRadius: '8px', padding: '12px 14px' }}>
                <ul style={{ margin: 0, paddingLeft: '20px', display: 'flex', flexDirection: 'column', gap: '6px' }}>
                  {reviewerBullets.map((note, i) => (
                    <li key={i} style={{ fontSize: 'var(--text-sm)', color: 'var(--warning-text)', lineHeight: '1.5' }}>{note}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        </Section>
      )}

      {/* Section 2A — Amount Mismatches */}
      {section2a.length > 0 && (
        <Section title="Section 2A — Amount Mismatches" badge={section2a.length} badgeColor="risk">
          <p style={{ fontSize: 'var(--text-sm)', color: 'var(--text-secondary)', marginBottom: '16px' }}>
            Invoice present in both GSTR-2B and Purchase Register — amounts differ. Correct the PR before filing.
          </p>
          <InvoiceTable rows={section2a} expandedRow={expandedRow} setExpandedRow={setExpandedRow} />
        </Section>
      )}

      {/* Section 2B — Fuzzy / Probable Matches */}
      {section2b.length > 0 && (
        <Section title="Section 2B — Fuzzy Matches (Pending Confirmation)" badge={section2b.length} badgeColor="warning">
          <p style={{ fontSize: 'var(--text-sm)', color: 'var(--text-secondary)', marginBottom: '16px' }}>
            Invoice in both GSTR-2B and PR — amounts agree but invoice numbers differ (e.g. Tally voucher no. vs supplier invoice no.). Confirm with physical invoice before claiming ITC.
          </p>
          <InvoiceTable rows={section2b} expandedRow={expandedRow} setExpandedRow={setExpandedRow} />
        </Section>
      )}

      {/* Section 2C — PR Not in GSTR-2B */}
      {section2c.length > 0 && (
        <Section title="Section 2C — In PR, Not in GSTR-2B (Supplier Has Not Filed)" badge={section2c.length} badgeColor="risk">
          <p style={{ fontSize: 'var(--text-sm)', color: 'var(--text-secondary)', marginBottom: '16px' }}>
            These invoices are in your Purchase Register but absent from GSTR-2B. ITC cannot be claimed until the supplier files GSTR-1.
          </p>
          <InvoiceTable rows={section2c} expandedRow={expandedRow} setExpandedRow={setExpandedRow} />
        </Section>
      )}

      {/* Duplicate entries in the Purchase Register (distinct from supplier-filing gaps) */}
      {sectionDup.length > 0 && (
        <Section title="Duplicate Entries in Purchase Register" badge={sectionDup.length} badgeColor="risk">
          <p style={{ fontSize: 'var(--text-sm)', color: 'var(--text-secondary)', marginBottom: '16px' }}>
            The same invoice number appears more than once under the same vendor in your Purchase Register.
            Remove the duplicate before filing — claiming ITC twice on one invoice is a compliance risk.
          </p>
          <InvoiceTable rows={sectionDup} expandedRow={expandedRow} setExpandedRow={setExpandedRow} />
        </Section>
      )}

      {/* Section 2D — In 2B, Not in PR (Unbooked) */}
      {section2d.length > 0 && (
        <Section title="Section 2D — In GSTR-2B, Not in PR (Unbooked ITC)" badge={section2d.length} badgeColor="warning">
          <p style={{ fontSize: 'var(--text-sm)', color: 'var(--text-secondary)', marginBottom: '16px' }}>
            Supplier has filed these invoices in GSTR-1 — they appear in your GSTR-2B but are not in the Purchase Register. Book these immediately to claim ITC.
          </p>
          <InvoiceTable rows={section2d} expandedRow={expandedRow} setExpandedRow={setExpandedRow} />
        </Section>
      )}

      {/* Section 2E — Confirmed Matched Invoices */}
      {sectionMatched.length > 0 && (
        <Section title="Section 2E — Matched Invoices" badge={`${sectionMatched.length} matched`} badgeColor="safe">
          <InvoiceTable rows={sectionMatched} expandedRow={expandedRow} setExpandedRow={setExpandedRow} />
        </Section>
      )}

      {/* Section 3 — CDNR (Credit / Debit Notes) */}
      {cdnrNotes.length > 0 && (
        <Section title="Section 3 — Credit & Debit Notes (CDNR)" badge={cdnrNotes.length} badgeColor="warning">
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--text-sm)' }}>
              <TableHead cols={['Supplier', 'GSTIN', 'Note No', 'Date', 'Type', 'Taxable', 'IGST', 'ITC Impact']} />
              <tbody>
                {cdnrNotes.map((n, i) => (
                  <tr key={i} style={{ borderBottom: '1px solid var(--border-light)' }}>
                    <td style={{ padding: '10px 12px', fontWeight: 500, color: 'var(--text-primary)' }}>{String(n.supplier_name || '—')}</td>
                    <td style={{ padding: '10px 12px', fontFamily: 'var(--font-mono)', fontSize: '12px', color: 'var(--text-secondary)' }}>{String(n.supplier_gstin || '—')}</td>
                    <td style={{ padding: '10px 12px', fontFamily: 'var(--font-mono)', fontSize: '12px', color: 'var(--text-secondary)' }}>{String(n.note_number || '—')}</td>
                    <td style={{ padding: '10px 12px', color: 'var(--text-secondary)', whiteSpace: 'nowrap' }}>{n.note_date ? formatDate(String(n.note_date)) : '—'}</td>
                    <td style={{ padding: '10px 12px' }}>
                      <span style={{ fontSize: '11px', fontWeight: 500, padding: '2px 8px', borderRadius: '100px', background: n.note_type === 'CREDIT' ? 'var(--danger-bg)' : 'var(--success-bg)', color: n.note_type === 'CREDIT' ? 'var(--danger-text)' : 'var(--success-text)', border: `1px solid ${n.note_type === 'CREDIT' ? 'var(--danger-border)' : 'var(--success-border)'}` }}>
                        {String(n.note_type || 'CREDIT')}
                      </span>
                    </td>
                    <td style={{ padding: '10px 12px', fontFamily: 'var(--font-mono)', color: 'var(--text-primary)' }}>{n.taxable_value ? formatINR(String(n.taxable_value)) : '—'}</td>
                    <td style={{ padding: '10px 12px', fontFamily: 'var(--font-mono)', color: 'var(--text-secondary)' }}>{n.igst ? formatINR(String(n.igst)) : '—'}</td>
                    <td style={{ padding: '10px 12px' }}>
                      <INRAmount amount={String(n.itc_impact ?? '0')} variant={parseFloat(String(n.itc_impact ?? 0)) < 0 ? 'risk' : 'safe'} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p style={{ marginTop: '12px', fontSize: 'var(--text-xs)', color: 'var(--text-tertiary)' }}>
            Net CDNR ITC impact: <INRAmount amount={String(result.cdnr_net_inr ?? '0')} variant={parseFloat(String(result.cdnr_net_inr ?? 0)) < 0 ? 'risk' : 'safe'} />
          </p>
        </Section>
      )}

      {/* Section 4 — Vendor Risk Scores */}
      {(result.vendor_risk_scores?.length ?? 0) > 0 && (
        <Section title="Section 4 — Vendor Risk Summary">
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--text-sm)' }}>
              <TableHead cols={['Vendor', 'GSTIN', 'Risk Tier', 'Match Rate', 'ITC At Risk', 'Invoices']} />
              <tbody>
                {result.vendor_risk_scores.map((v) => {
                  const isUnbooked =
                    v.risk_tier === 'HIGH' &&
                    parseFloat(String(v.itc_at_risk_inr || '0')) === 0 &&
                    unbookedGstins.has(v.vendor_gstin)
                  return (
                  <tr key={v.vendor_gstin} style={{ borderBottom: '1px solid var(--border-light)' }}>
                    <td style={{ padding: '10px 12px', fontWeight: 500, color: 'var(--text-primary)' }}>
                      {v.vendor_name || '—'}
                      {isUnbooked && (
                        <span style={{ display: 'block', marginTop: '4px', fontWeight: 400, fontSize: '11px', color: 'var(--text-tertiary)', lineHeight: '1.4', maxWidth: '260px' }}>
                          Unbooked — invoice in GSTR-2B but not in your Purchase Register. Book this entry to claim ITC.
                        </span>
                      )}
                    </td>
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
                    <td style={{ padding: '10px 12px', color: 'var(--text-primary)' }}>{parseFloat(String(v.match_rate_pct)).toFixed(1)}%</td>
                    <td style={{ padding: '10px 12px' }}><INRAmount amount={v.itc_at_risk_inr} variant={parseFloat(String(v.itc_at_risk_inr)) > 0 ? 'risk' : 'neutral'} /></td>
                    <td style={{ padding: '10px 12px', color: 'var(--text-secondary)' }}>{v.months_analysed ?? '—'}</td>
                  </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </Section>
      )}

      {/* Vendor Chase Messages */}
      {(result.vendor_messages?.length ?? 0) > 0 && (
        <Section title="Vendor Chase Messages">
          {result.vendor_messages.map((vm) => (
            <div key={vm.vendor_gstin} style={{ marginBottom: '16px', border: '1px solid var(--border-light)', borderRadius: '8px', overflow: 'hidden' }}>
              <div style={{ padding: '12px 16px', background: 'var(--bg-secondary)', fontWeight: 500, fontSize: 'var(--text-sm)', color: 'var(--text-primary)' }}>
                {vm.vendor_name} <span style={{ fontFamily: 'var(--font-mono)', fontSize: '11px', color: 'var(--text-tertiary)', fontWeight: 400 }}>({vm.vendor_gstin})</span>
              </div>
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
        </Section>
      )}
    </div>
  )
}
