import { useState } from 'react'
import { X } from 'lucide-react'
import { createClient } from '@/lib/firestore'
import { useAuthStore } from '@/stores/authStore'

interface Props {
  onClose: () => void
  onCreated: (clientId: string) => void
}

export function AddClientModal({ onClose, onCreated }: Props) {
  const { user } = useAuthStore()
  const [name,         setName]         = useState('')
  const [gstin,        setGstin]        = useState('')
  const [contactName,  setContactName]  = useState('')
  const [contactEmail, setContactEmail] = useState('')
  const [error,        setError]        = useState<string | null>(null)
  const [loading,      setLoading]      = useState(false)

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    setError(null)
    if (!user) return
    if (gstin.length !== 15) { setError('GSTIN must be exactly 15 characters.'); return }
    setLoading(true)
    try {
      const clientId = await createClient(user.uid, {
        name,
        gstin: gstin.toUpperCase(),
        contact_name:  contactName,
        contact_email: contactEmail,
      })
      onCreated(clientId)
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div
      style={{ position: 'fixed', inset: 0, background: 'rgba(26,26,25,0.5)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 100, padding: '24px' }}
      onClick={(e) => { if (e.target === e.currentTarget) onClose() }}
    >
      <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '12px', padding: '28px', width: '100%', maxWidth: '460px', boxShadow: 'var(--shadow-lg)', display: 'flex', flexDirection: 'column', gap: '20px' }}>

        {/* Header */}
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <h2 style={{ fontSize: 'var(--text-lg)', fontWeight: 600, color: 'var(--text-primary)' }}>Add new client</h2>
          <button onClick={onClose} style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text-tertiary)', display: 'flex', padding: '4px' }}>
            <X size={18} />
          </button>
        </div>

        {error && (
          <div role="alert" style={{ background: 'var(--danger-bg)', border: '1px solid var(--danger-border)', borderRadius: '8px', padding: '10px 14px', color: 'var(--danger-text)', fontSize: 'var(--text-sm)' }}>
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
          <Field label="Client / Company name" value={name} onChange={setName} placeholder="e.g. Sharma Pvt Ltd" required />

          <div>
            <label style={labelStyle}>GSTIN</label>
            <input
              type="text"
              value={gstin}
              onChange={(e) => setGstin(e.target.value.toUpperCase())}
              placeholder="e.g. 27AABCT1332L1ZV"
              maxLength={15}
              required
              style={{ ...inputStyle, fontFamily: 'var(--font-mono)', letterSpacing: '0.05em' }}
            />
            <p style={{ fontSize: '11px', color: 'var(--text-tertiary)', marginTop: '4px' }}>{gstin.length}/15 characters</p>
          </div>

          <Field label="Contact person name" value={contactName} onChange={setContactName} placeholder="e.g. Rajesh Sharma" />
          <Field label="Contact email" type="email" value={contactEmail} onChange={setContactEmail} placeholder="e.g. rajesh@sharma.com" />

          <div style={{ display: 'flex', gap: '10px', marginTop: '4px' }}>
            <button type="button" onClick={onClose} style={{ flex: 1, padding: '9px', borderRadius: '8px', border: '1px solid var(--border-medium)', background: 'transparent', color: 'var(--text-secondary)', fontSize: 'var(--text-sm)', cursor: 'pointer' }}>
              Cancel
            </button>
            <button type="submit" disabled={loading || !name || gstin.length !== 15} style={{ flex: 1, padding: '9px', borderRadius: '8px', border: 'none', background: (loading || !name || gstin.length !== 15) ? 'var(--border-medium)' : 'var(--accent-primary)', color: 'white', fontSize: 'var(--text-sm)', fontWeight: 500, cursor: (loading || !name || gstin.length !== 15) ? 'not-allowed' : 'pointer' }}>
              {loading ? 'Adding…' : 'Add client'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

const labelStyle: React.CSSProperties = { display: 'block', fontSize: 'var(--text-sm)', fontWeight: 500, color: 'var(--text-primary)', marginBottom: '6px' }
const inputStyle: React.CSSProperties = { width: '100%', padding: '9px 12px', borderRadius: '8px', border: '1px solid var(--border-medium)', background: 'var(--bg-primary)', fontSize: 'var(--text-sm)', color: 'var(--text-primary)', outline: 'none', boxSizing: 'border-box' }

function Field({ label, type = 'text', value, onChange, placeholder, required }: {
  label: string; type?: string; value: string
  onChange: (v: string) => void; placeholder: string; required?: boolean
}) {
  return (
    <div>
      <label style={labelStyle}>{label}</label>
      <input type={type} value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} required={required} style={inputStyle} />
    </div>
  )
}
