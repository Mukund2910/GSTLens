import { formatINR } from '@/utils/formatINR'

type Variant = 'safe' | 'risk' | 'pending' | 'neutral'

const VARIANT_COLORS: Record<Variant, string> = {
  safe: 'var(--success-text)',
  risk: 'var(--danger-text)',
  pending: 'var(--warning-text)',
  neutral: 'var(--text-primary)',
}

interface Props {
  amount: string
  variant?: Variant
  size?: 'sm' | 'base' | 'lg' | 'xl'
}

const SIZE_MAP = {
  sm: 'var(--text-sm)',
  base: 'var(--text-base)',
  lg: 'var(--text-lg)',
  xl: 'var(--text-xl)',
}

export function INRAmount({ amount, variant = 'neutral', size = 'base' }: Props) {
  return (
    <span
      style={{
        fontFamily: 'var(--font-mono)',
        color: VARIANT_COLORS[variant],
        fontSize: SIZE_MAP[size],
        fontWeight: 500,
      }}
    >
      {formatINR(amount)}
    </span>
  )
}
