import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from 'recharts'
import type { TrendResult as TrendResultType } from '@/api/types'
import { INRAmount } from '@/components/shared/INRAmount'
import { ConfidenceBadge } from '@/components/shared/ConfidenceBadge'
import { DisclaimerFooter } from '@/components/shared/DisclaimerFooter'
import { formatYYYYMM } from '@/utils/formatDate'

interface Props { result: TrendResultType }

const TREND_STYLE = {
  IMPROVING: { color: 'var(--success-text)', bg: 'var(--success-bg)', border: 'var(--success-border)', label: '↑ Improving' },
  STABLE: { color: 'var(--warning-text)', bg: 'var(--warning-bg)', border: 'var(--warning-border)', label: '→ Stable' },
  DETERIORATING: { color: 'var(--danger-text)', bg: 'var(--danger-bg)', border: 'var(--danger-border)', label: '↓ Deteriorating' },
}

export function TrendResult({ result }: Props) {
  const ts = TREND_STYLE[result.trend_direction]
  const chartData = result.periods.map(p => ({ name: formatYYYYMM(p.period), rate: p.itc_recovery_rate_pct, safe: parseFloat(p.itc_safe_inr), risk: parseFloat(p.itc_at_risk_inr) }))

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
      <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px', marginBottom: '16px' }}>
          <span style={{ background: ts.bg, color: ts.color, border: `1px solid ${ts.border}`, borderRadius: '100px', padding: '4px 14px', fontSize: 'var(--text-sm)', fontWeight: 600 }}>{ts.label}</span>
          <span style={{ fontSize: 'var(--text-sm)', color: 'var(--text-secondary)' }}>{result.periods.length} months analysed</span>
        </div>
        <p style={{ color: 'var(--text-secondary)', fontSize: 'var(--text-sm)', lineHeight: '1.7', marginBottom: '12px' }}>{result.narrative}</p>
        <ConfidenceBadge confidence={result.confidence} />
      </div>

      <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)' }}>
        <h2 style={{ fontSize: 'var(--text-base)', fontWeight: 600, color: 'var(--text-primary)', marginBottom: '16px' }}>ITC Recovery Rate Trend</h2>
        <ResponsiveContainer width="100%" height={220}>
          <LineChart data={chartData} margin={{ top: 4, right: 4, bottom: 0, left: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--border-light)" />
            <XAxis dataKey="name" tick={{ fontSize: 11, fill: 'var(--text-tertiary)' }} />
            <YAxis tick={{ fontSize: 11, fill: 'var(--text-tertiary)' }} domain={[0, 100]} unit="%" />
            <Tooltip formatter={(v: number) => [`${v.toFixed(1)}%`, 'Recovery Rate']} contentStyle={{ fontSize: '12px', border: '1px solid var(--border-light)', background: 'var(--bg-elevated)' }} />
            <Line type="monotone" dataKey="rate" stroke="var(--accent-primary)" strokeWidth={2} dot={{ r: 4, fill: 'var(--accent-primary)' }} activeDot={{ r: 6 }} />
          </LineChart>
        </ResponsiveContainer>
      </div>

      <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)' }}>
        <h2 style={{ fontSize: 'var(--text-base)', fontWeight: 600, color: 'var(--text-primary)', marginBottom: '16px' }}>Period Breakdown</h2>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--text-sm)' }}>
          <thead>
            <tr style={{ background: 'var(--bg-secondary)' }}>
              {['Period', 'Recovery Rate', 'ITC Safe', 'ITC At Risk', 'Matched'].map(h => (
                <th key={h} style={{ padding: '10px 12px', textAlign: 'left', fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', fontWeight: 500, textTransform: 'uppercase', letterSpacing: '0.05em' }}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {result.periods.map(p => (
              <tr key={p.period} style={{ borderBottom: '1px solid var(--border-light)' }}>
                <td style={{ padding: '10px 12px', color: 'var(--text-primary)', fontWeight: 500 }}>{formatYYYYMM(p.period)}</td>
                <td style={{ padding: '10px 12px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <div style={{ background: 'var(--border-light)', borderRadius: '100px', height: '6px', width: '60px', overflow: 'hidden' }}>
                      <div style={{ width: `${p.itc_recovery_rate_pct}%`, background: p.itc_recovery_rate_pct >= 90 ? 'var(--success-text)' : p.itc_recovery_rate_pct >= 75 ? 'var(--warning-text)' : 'var(--danger-text)', height: '100%', borderRadius: '100px' }} />
                    </div>
                    <span style={{ fontSize: '12px', color: 'var(--text-primary)' }}>{p.itc_recovery_rate_pct.toFixed(1)}%</span>
                  </div>
                </td>
                <td style={{ padding: '10px 12px' }}><INRAmount amount={p.itc_safe_inr} variant="safe" /></td>
                <td style={{ padding: '10px 12px' }}><INRAmount amount={p.itc_at_risk_inr} variant={parseFloat(p.itc_at_risk_inr) > 0 ? 'risk' : 'neutral'} /></td>
                <td style={{ padding: '10px 12px', color: 'var(--text-secondary)' }}>{p.matched_count}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <DisclaimerFooter />
    </div>
  )
}
