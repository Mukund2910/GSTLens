import { AlertCircle, X } from 'lucide-react'
import { useState } from 'react'

interface Props {
  message: string
  dismissible?: boolean
}

export function ErrorMessage({ message, dismissible = false }: Props) {
  const [dismissed, setDismissed] = useState(false)
  if (dismissed) return null

  return (
    <div
      role="alert"
      style={{
        background: 'var(--danger-bg)',
        border: '1px solid var(--danger-border)',
        borderLeft: '3px solid var(--danger-text)',
        borderRadius: '8px',
        padding: '12px 14px',
        display: 'flex',
        alignItems: 'flex-start',
        gap: '10px',
        color: 'var(--danger-text)',
        fontSize: 'var(--text-sm)',
      }}
    >
      <AlertCircle size={16} style={{ flexShrink: 0, marginTop: '1px' }} />
      <span style={{ flex: 1 }}>{message}</span>
      {dismissible && (
        <button
          onClick={() => setDismissed(true)}
          style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--danger-text)', padding: 0, flexShrink: 0 }}
          aria-label="Dismiss error"
        >
          <X size={14} />
        </button>
      )}
    </div>
  )
}
