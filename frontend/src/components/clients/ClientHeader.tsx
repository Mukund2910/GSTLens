import { Building2, Phone, Mail, Trash2 } from 'lucide-react'
import type { FirestoreClient } from '@/lib/firestore'

interface Props {
  client: FirestoreClient
  onDelete: () => void
}

export function ClientHeader({ client, onDelete }: Props) {
  return (
    <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '20px 24px', boxShadow: 'var(--shadow-sm)', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '16px', flexWrap: 'wrap' }}>

      <div style={{ display: 'flex', alignItems: 'center', gap: '14px' }}>
        <div style={{ width: '40px', height: '40px', background: 'var(--accent-subtle)', borderRadius: '10px', display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--accent-primary)', flexShrink: 0 }}>
          <Building2 size={20} />
        </div>
        <div>
          <h2 style={{ fontSize: 'var(--text-lg)', fontWeight: 700, color: 'var(--text-primary)', marginBottom: '2px' }}>{client.name}</h2>
          <span style={{ fontFamily: 'var(--font-mono)', fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', background: 'var(--bg-secondary)', padding: '2px 8px', borderRadius: '4px', border: '1px solid var(--border-light)' }}>
            {client.gstin}
          </span>
        </div>
      </div>

      <div style={{ display: 'flex', alignItems: 'center', gap: '16px', flexWrap: 'wrap' }}>
        {client.contact_name && (
          <span style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: 'var(--text-sm)', color: 'var(--text-secondary)' }}>
            <Phone size={13} />
            {client.contact_name}
          </span>
        )}
        {client.contact_email && (
          <a href={`mailto:${client.contact_email}`} style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: 'var(--text-sm)', color: 'var(--text-secondary)', textDecoration: 'none' }}>
            <Mail size={13} />
            {client.contact_email}
          </a>
        )}
        <button
          onClick={onDelete}
          title="Remove client"
          style={{ background: 'none', border: '1px solid var(--border-light)', borderRadius: '8px', padding: '6px 10px', cursor: 'pointer', color: 'var(--danger-text)', display: 'flex', alignItems: 'center', gap: '6px', fontSize: 'var(--text-sm)' }}
        >
          <Trash2 size={13} />
          Remove
        </button>
      </div>
    </div>
  )
}
