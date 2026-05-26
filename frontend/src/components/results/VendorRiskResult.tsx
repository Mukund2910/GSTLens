import { useState } from 'react'
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, Cell } from 'recharts'
import { AlertTriangle } from 'lucide-react'
import type { VendorRiskResult as VendorRiskResultType } from '@/api/types'
import { INRAmount } from '@/components/shared/INRAmount'
import { ConfidenceBadge } from '@/components/shared/ConfidenceBadge'
import { DisclaimerFooter } from '@/components/shared/DisclaimerFooter'
import { formatYYYYMM } from '@/utils/formatDate'

interface Props { result: VendorRiskResultType }

const TIER_COLOR = { HIGH: 'var(--danger-text)', MEDIUM: 'var(--warning-text)', LOW: 'var(--success-text)' }
const TIER_BG = { HIGH: 'var(--danger-bg)', MEDIUM: 'var(--warning-bg)', LOW: 'var(--success-bg)' }
const TIER_BORDER = { HIGH: 'var(--danger-border)', MEDIUM: 'var(--warning-border)', LOW: 'var(--success-border)' }

type RiskFilter = 'ALL' | 'HIGH' | 'MEDIUM' | 'LOW'

export function VendorRiskResult({ result }: Props) {
  const [filter, setFilter] = useState<RiskFilter>('ALL')
  const [expandedGstin, setExpandedGstin] = useState<string | null>(null)

  const filtered = filter === 'ALL' ? result.vendor_scores : result.vendor_scores.filter(v => v.risk_tier === filter)
  const highRiskCount = result.vendor_scores.filter(v => v.risk_tier === 'HIGH').length

  const chartData = result.vendor_scores
    .slice(0, 12)
    .map(v => ({ name: v.vendor_name.split(' ')[0], rate: v.match_rate_pct, tier: v.risk_tier }))

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>

      {/* Summary counts */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '16px' }}>
        {(['HIGH', 'MEDIUM', 'LOW'] as const).map(tier => (
          <div key={tier} style={{ background: TIER_BG[tier], border: `1px solid ${TIER_BORDER[tier]}`, borderRadius: '10px', padding: '16px', textAlign: 'center' }}>
            <p style={{ fontSize: 'var(--text-3xl)', fontWeight: 700, color: TIER_COLOR[tier], margin: 0 }}>
              {tier === 'HIGH' ? result.high_risk_count : tier === 'MEDIUM' ? result.medium_risk_count : result.low_risk_count}
            </p>
            <p style={{ fontSize: 'var(--text-sm)', color: TIER_COLOR[tier], fontWeight: 500, marginTop: '4px' }}>{tier} Risk</p>
          </div>
        ))}
      </div>

      {/* High-risk recommendation */}
      {highRiskCount > 0 && (
        <div style={{ background: 'var(--warning-bg)', border: '1px solid var(--warning-border)', borderRadius: '10px', padding: '16px', display: 'flex', gap: '10px', alignItems: 'flex-start' }}>
          <AlertTriangle size={16} style={{ color: 'var(--warning-text)', flexShrink: 0, marginTop: '2px' }} />
          <div>
            <p style={{ fontWeight: 500, color: 'var(--warning-text)', fontSize: 'var(--text-sm)', marginBottom: '4px' }}>
              ⚠ {highRiskCount} high-risk vendor{highRiskCount > 1 ? 's' : ''} identified
            </p>
            <p style={{ color: 'var(--warning-text)', fontSize: 'var(--text-sm)' }}>
              Consider requiring advance GST payment with invoices or finding alternative suppliers.
            </p>
            <p style={{ color: 'var(--text-tertiary)', fontSize: 'var(--text-xs)', marginTop: '6px', fontStyle: 'italic' }}>
              AI-generated recommendation. Consult CA before making supplier decisions.
            </p>
          </div>
        </div>
      )}

      {/* Bar chart */}
      <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)' }}>
        <h2 style={{ fontSize: 'var(--text-base)', fontWeight: 600, color: 'var(--text-primary)', marginBottom: '16px' }}>Match Rate by Vendor</h2>
        <ResponsiveContainer width="100%" height={200}>
          <BarChart data={chartData} margin={{ top: 0, right: 0, bottom: 24, left: 0 }}>
            <XAxis dataKey="name" tick={{ fontSize: 11, fill: 'var(--text-tertiary)' }} angle={-30} textAnchor="end" />
            <YAxis tick={{ fontSize: 11, fill: 'var(--text-tertiary)' }} domain={[0, 100]} unit="%" />
            <Tooltip formatter={(v: number) => [`${v.toFixed(1)}%`, 'Match Rate']} contentStyle={{ fontSize: '12px', border: '1px solid var(--border-light)', background: 'var(--bg-elevated)' }} />
            <Bar dataKey="rate" radius={[4, 4, 0, 0]}>
              {chartData.map((entry, i) => (
                <Cell key={i} fill={TIER_COLOR[entry.tier as keyof typeof TIER_COLOR]} fillOpacity={0.8} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>

      {/* Vendor table */}
      <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '16px' }}>
          <h2 style={{ fontSize: 'var(--text-lg)', fontWeight: 600, color: 'var(--text-primary)', margin: 0 }}>All Vendors</h2>
          <div style={{ display: 'flex', gap: '6px' }}>
            {(['ALL', 'HIGH', 'MEDIUM', 'LOW'] as RiskFilter[]).map(t => (
              <button key={t} onClick={() => setFilter(t)} style={{ padding: '4px 10px', borderRadius: '100px', fontSize: '12px', fontWeight: 500, cursor: 'pointer', border: filter === t ? `1px solid ${t === 'ALL' ? 'var(--accent-primary)' : TIER_BORDER[t as keyof typeof TIER_BORDER]}` : '1px solid var(--border-medium)', background: filter === t ? (t === 'ALL' ? 'var(--accent-subtle)' : TIER_BG[t as keyof typeof TIER_BG]) : 'transparent', color: filter === t ? (t === 'ALL' ? 'var(--accent-primary)' : TIER_COLOR[t as keyof typeof TIER_COLOR]) : 'var(--text-secondary)', transition: 'all 150ms ease' }}>
                {t}
              </button>
            ))}
          </div>
        </div>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--text-sm)' }}>
          <thead>
            <tr style={{ background: 'var(--bg-secondary)' }}>
              {['Vendor', 'GSTIN', 'Risk Tier', 'Match Rate', 'ITC At Risk', 'Months'].map(h => (
                <th key={h} style={{ padding: '10px 12px', textAlign: 'left', fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', fontWeight: 500, textTransform: 'uppercase', letterSpacing: '0.05em' }}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {filtered.map(v => (
              <>
                <tr key={v.vendor_gstin} onClick={() => setExpandedGstin(expandedGstin === v.vendor_gstin ? null : v.vendor_gstin)} style={{ borderBottom: '1px solid var(--border-light)', cursor: 'pointer' }} onMouseEnter={e => (e.currentTarget.style.background = 'var(--bg-overlay)')} onMouseLeave={e => (e.currentTarget.style.background = '')}>
                  <td style={{ padding: '10px 12px', fontWeight: 500, color: 'var(--text-primary)' }}>{v.vendor_name}</td>
                  <td style={{ padding: '10px 12px', fontFamily: 'var(--font-mono)', fontSize: '12px', color: 'var(--text-secondary)' }}>{v.vendor_gstin}</td>
                  <td style={{ padding: '10px 12px' }}>
                    <span style={{ borderRadius: '100px', padding: '2px 8px', fontSize: '12px', fontWeight: 500, background: TIER_BG[v.risk_tier], color: TIER_COLOR[v.risk_tier], border: `1px solid ${TIER_BORDER[v.risk_tier]}` }}>{v.risk_tier}</span>
                  </td>
                  <td style={{ padding: '10px 12px' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <div style={{ background: 'var(--border-light)', borderRadius: '100px', height: '6px', width: '60px', overflow: 'hidden' }}>
                        <div style={{ width: `${v.match_rate_pct}%`, background: TIER_COLOR[v.risk_tier], height: '100%', borderRadius: '100px' }} />
                      </div>
                      <span style={{ color: 'var(--text-primary)', fontSize: '12px' }}>{v.match_rate_pct.toFixed(1)}%</span>
                    </div>
                  </td>
                  <td style={{ padding: '10px 12px' }}><INRAmount amount={v.itc_at_risk_inr} variant={parseFloat(v.itc_at_risk_inr) > 0 ? 'risk' : 'neutral'} /></td>
                  <td style={{ padding: '10px 12px', color: 'var(--text-secondary)' }}>{v.months_analysed}</td>
                </tr>
                {expandedGstin === v.vendor_gstin && (
                  <tr key={`${v.vendor_gstin}-exp`}>
                    <td colSpan={6} style={{ padding: '12px 16px', background: 'var(--bg-secondary)', borderBottom: '1px solid var(--border-light)' }}>
                      <p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', fontWeight: 500, textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: '8px' }}>Monthly Filing History</p>
                      <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                        {v.filing_history.map(h => (
                          <div key={h.period} style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '6px', padding: '8px 12px', fontSize: '12px', minWidth: '90px', textAlign: 'center' }}>
                            <p style={{ color: 'var(--text-tertiary)', marginBottom: '4px' }}>{formatYYYYMM(h.period)}</p>
                            {!h.filed ? (
                              <span style={{ color: 'var(--danger-text)', fontWeight: 500 }}>Did not file</span>
                            ) : (
                              <>
                                <p style={{ color: h.filed_on_time ? 'var(--success-text)' : 'var(--warning-text)', fontWeight: 500 }}>
                                  {h.filed_on_time ? 'On time' : 'Late'}
                                </p>
                                <p style={{ color: 'var(--text-secondary)' }}>{h.match_rate_pct}%</p>
                              </>
                            )}
                          </div>
                        ))}
                      </div>
                    </td>
                  </tr>
                )}
              </>
            ))}
          </tbody>
        </table>
      </div>

      <ConfidenceBadge confidence={result.confidence} />
      <DisclaimerFooter />
    </div>
  )
}
