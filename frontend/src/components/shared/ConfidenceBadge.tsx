import { useState } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { CheckCircle, XCircle, ChevronDown, ChevronUp, AlertTriangle } from 'lucide-react'
import type { ConfidenceScore } from '@/api/types'

interface Props {
  confidence: ConfidenceScore
}

function ProgressBar({ value, color }: { value: number; color: string }) {
  return (
    <div style={{ background: 'var(--border-light)', borderRadius: '100px', height: '6px', overflow: 'hidden' }}>
      <div style={{ width: `${value}%`, background: color, height: '100%', borderRadius: '100px', transition: 'width 0.4s ease' }} />
    </div>
  )
}

export function ConfidenceBadge({ confidence }: Props) {
  const [expanded, setExpanded] = useState(false)
  const { level, score, breakdown } = confidence

  const badgeStyle: React.CSSProperties =
    level === 'high'
      ? { background: 'var(--success-bg)', color: 'var(--success-text)', border: '1px solid var(--success-border)' }
      : level === 'medium'
      ? { background: 'var(--warning-bg)', color: 'var(--warning-text)', border: '1px solid var(--warning-border)' }
      : { background: 'var(--danger-bg)', color: 'var(--danger-text)', border: '1px solid var(--danger-border)' }

  const label =
    level === 'high'
      ? `Confidence: High (${score}/100)`
      : level === 'medium'
      ? `Confidence: Medium (${score}/100)`
      : `Confidence: Low (${score}/100)`

  return (
    <div>
      {level === 'low' && (
        <div
          style={{
            background: 'var(--danger-bg)',
            border: '1px solid var(--danger-border)',
            borderLeft: '3px solid var(--danger-text)',
            padding: '10px 14px',
            borderRadius: '8px',
            color: 'var(--danger-text)',
            fontWeight: 500,
            fontSize: 'var(--text-sm)',
            marginBottom: '10px',
            display: 'flex',
            alignItems: 'center',
            gap: '8px',
          }}
        >
          <AlertTriangle size={15} />
          ⚠ Low confidence result — The automated reviewer identified potential issues. Manual verification required before any filing action. See reviewer notes below.
        </div>
      )}

      <button
        onClick={() => setExpanded((v) => !v)}
        style={{
          ...badgeStyle,
          borderRadius: '100px',
          padding: '4px 12px',
          fontSize: '12px',
          fontWeight: 500,
          cursor: 'pointer',
          display: 'inline-flex',
          alignItems: 'center',
          gap: '6px',
          background: badgeStyle.background,
        }}
        aria-expanded={expanded}
      >
        {label}
        {expanded ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
      </button>

      <AnimatePresence>
        {expanded && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: 'auto', opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.2, ease: [0.4, 0, 0.2, 1] }}
            style={{ overflow: 'hidden' }}
          >
            <div
              style={{
                marginTop: '10px',
                background: 'var(--bg-elevated)',
                border: '1px solid var(--border-light)',
                borderRadius: '10px',
                padding: '16px',
                display: 'flex',
                flexDirection: 'column',
                gap: '12px',
              }}
            >
              <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 'var(--text-xs)', color: 'var(--text-secondary)' }}>
                  <span>Match rate</span>
                  <span>{breakdown.match_rate_pct.toFixed(1)}%</span>
                </div>
                <ProgressBar value={breakdown.match_rate_pct} color="var(--success-text)" />
              </div>

              {breakdown.probable_match_pct > 0 && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 'var(--text-xs)', color: 'var(--text-secondary)' }}>
                    <span>Probable match</span>
                    <span>{breakdown.probable_match_pct.toFixed(1)}%</span>
                  </div>
                  <ProgressBar value={breakdown.probable_match_pct} color="var(--warning-text)" />
                </div>
              )}

              <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', fontSize: 'var(--text-sm)' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  {breakdown.layer1_passed
                    ? <CheckCircle size={14} style={{ color: 'var(--success-text)' }} />
                    : <XCircle size={14} style={{ color: 'var(--danger-text)' }} />}
                  <span style={{ color: 'var(--text-secondary)' }}>Layer 1 structural check</span>
                </div>

                <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 'var(--text-xs)', color: 'var(--text-secondary)' }}>
                    <span>Layer 2 consistency score</span>
                    <span>{breakdown.layer2_score}/100</span>
                  </div>
                  <ProgressBar value={breakdown.layer2_score} color={breakdown.layer2_score >= 80 ? 'var(--success-text)' : breakdown.layer2_score >= 60 ? 'var(--warning-text)' : 'var(--danger-text)'} />
                </div>

                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  {breakdown.layer3_passed
                    ? <CheckCircle size={14} style={{ color: 'var(--success-text)' }} />
                    : <XCircle size={14} style={{ color: 'var(--danger-text)' }} />}
                  <span style={{ color: 'var(--text-secondary)' }}>
                    Layer 3 reviewer: {breakdown.layer3_passed ? '✓ Passed' : '✗ Issues found'}
                  </span>
                </div>
              </div>

              {breakdown.reviewer_notes && (
                <div>
                  <p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', marginBottom: '6px', fontWeight: 500 }}>Reviewer Notes</p>
                  <pre
                    style={{
                      fontFamily: 'var(--font-mono)',
                      fontSize: '12px',
                      background: 'var(--bg-secondary)',
                      border: '1px solid var(--border-light)',
                      borderRadius: '6px',
                      padding: '10px',
                      whiteSpace: 'pre-wrap',
                      color: 'var(--text-primary)',
                      margin: 0,
                    }}
                  >
                    {breakdown.reviewer_notes}
                  </pre>
                </div>
              )}

              {breakdown.requires_ca_review && (
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: '8px',
                    background: 'var(--warning-bg)',
                    border: '1px solid var(--warning-border)',
                    borderRadius: '8px',
                    padding: '10px 12px',
                    color: 'var(--warning-text)',
                    fontSize: 'var(--text-sm)',
                    fontWeight: 500,
                  }}
                >
                  <AlertTriangle size={14} />
                  ⚠ This result requires CA review before filing
                </div>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}
