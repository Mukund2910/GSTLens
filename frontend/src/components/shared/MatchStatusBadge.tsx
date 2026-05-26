import { useState } from 'react'
import type { MatchStatus } from '@/api/types'

type BadgeVariant = 'success' | 'warning' | 'danger' | 'info'

interface StatusConfig {
  label: string
  variant: BadgeVariant
  tooltip: string
}

const STATUS_CONFIG: Record<MatchStatus, StatusConfig> = {
  MATCHED: { label: 'Matched', variant: 'success', tooltip: 'Invoice matched exactly between GSTR-2B and purchase register. ITC is safe to claim.' },
  FUZZY_MATCH: { label: 'Fuzzy Match', variant: 'success', tooltip: 'Invoice matched after normalising formatting differences (e.g. slashes vs hyphens). Verify the underlying invoice is the same.' },
  PROBABLE_MATCH: { label: 'Probable Match', variant: 'warning', tooltip: 'High-probability match but below exact threshold. Manual confirmation required before claiming ITC.' },
  AMOUNT_MISMATCH: { label: 'Amount Mismatch', variant: 'danger', tooltip: 'Invoice found in both GSTR-2B and purchase register but amounts differ. ITC claim is at risk until resolved.' },
  DATE_MISMATCH: { label: 'Date Mismatch', variant: 'warning', tooltip: 'Invoice found in both registers but dates differ. Verify against original tax invoice.' },
  IN_PR_NOT_2B: { label: 'Not in GSTR-2B', variant: 'danger', tooltip: 'Invoice is in your purchase register but not in GSTR-2B. ITC cannot be claimed — chase vendor to amend their filing.' },
  IN_2B_NOT_PR: { label: 'Not in Register', variant: 'warning', tooltip: 'Invoice appears in GSTR-2B but not in your purchase register. Check if the invoice was received and recorded.' },
  GSTIN_INVALID: { label: 'Invalid GSTIN', variant: 'danger', tooltip: 'Vendor GSTIN fails checksum validation. ITC claim is at risk — obtain correct GSTIN from vendor.' },
  DUPLICATE_IN_PR: { label: 'Duplicate Entry', variant: 'warning', tooltip: 'This invoice appears more than once in your purchase register. Remove duplicates to avoid double ITC claims.' },
  REVERSE_CHARGE: { label: 'Reverse Charge', variant: 'info', tooltip: 'This invoice is subject to reverse charge mechanism (RCM). Ensure RCM tax is paid before claiming ITC.' },
  ITC_BLOCKED: { label: 'ITC Blocked', variant: 'danger', tooltip: 'ITC on this invoice is blocked under Section 17(5) or another provision. Consult CA before attempting to claim.' },
  PARTIAL_ITC: { label: 'Partial ITC', variant: 'warning', tooltip: 'Only a portion of the ITC on this invoice is claimable. Review the apportionment calculation.' },
  DIFF_PERCENT: { label: 'Differential %', variant: 'warning', tooltip: 'Tax rate applied differs between GSTR-2B and purchase register. Verify correct rate was applied.' },
}

const VARIANT_STYLES: Record<BadgeVariant, React.CSSProperties> = {
  success: { background: 'var(--success-bg)', color: 'var(--success-text)', border: '1px solid var(--success-border)' },
  warning: { background: 'var(--warning-bg)', color: 'var(--warning-text)', border: '1px solid var(--warning-border)' },
  danger: { background: 'var(--danger-bg)', color: 'var(--danger-text)', border: '1px solid var(--danger-border)' },
  info: { background: 'var(--info-bg)', color: 'var(--info-text)', border: '1px solid var(--info-border)' },
}

interface Props {
  status: MatchStatus
}

export function MatchStatusBadge({ status }: Props) {
  const [showTooltip, setShowTooltip] = useState(false)
  const config = STATUS_CONFIG[status]

  return (
    <span style={{ position: 'relative', display: 'inline-block' }}>
      <span
        onMouseEnter={() => setShowTooltip(true)}
        onMouseLeave={() => setShowTooltip(false)}
        style={{
          ...VARIANT_STYLES[config.variant],
          borderRadius: '100px',
          padding: '2px 8px',
          fontSize: '12px',
          fontWeight: 500,
          whiteSpace: 'nowrap',
          cursor: 'default',
        }}
      >
        {config.label}
      </span>
      {showTooltip && (
        <span
          style={{
            position: 'absolute',
            bottom: '100%',
            left: '50%',
            transform: 'translateX(-50%)',
            marginBottom: '6px',
            background: 'var(--text-primary)',
            color: 'var(--text-inverse)',
            fontSize: '12px',
            padding: '6px 10px',
            borderRadius: '6px',
            width: '240px',
            whiteSpace: 'normal',
            zIndex: 50,
            lineHeight: '1.5',
            pointerEvents: 'none',
          }}
        >
          {config.tooltip}
        </span>
      )}
    </span>
  )
}
