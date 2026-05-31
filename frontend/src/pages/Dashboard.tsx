import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { Plus, Building2, ArrowRight } from 'lucide-react'
import { subscribeToClients, type FirestoreClient } from '@/lib/firestore'
import { useAuthStore } from '@/stores/authStore'
import { AddClientModal } from '@/components/clients/AddClientModal'

export function Dashboard() {
  const { user }   = useAuthStore()
  const navigate   = useNavigate()
  const [clients,    setClients]    = useState<FirestoreClient[]>([])
  const [showAdd,    setShowAdd]    = useState(false)
  const [initialized, setInitialized] = useState(false)

  useEffect(() => {
    if (!user) return
    const unsub = subscribeToClients(user.uid, (list) => {
      setClients(list)
      setInitialized(true)
    })
    return unsub
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.uid])

  function handleClientCreated(clientId: string) {
    setShowAdd(false)
    navigate(`/dashboard/clients/${clientId}`)
  }

  const greeting = user?.displayName
    ? `Welcome, ${user.displayName.split(' ')[0]}`
    : 'Welcome to GST-IA'

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '28px', maxWidth: '800px' }}>

      {/* Greeting */}
      <div>
        <h1 style={{ fontSize: 'var(--text-3xl)', fontWeight: 700, color: 'var(--text-primary)', marginBottom: '6px' }}>{greeting}</h1>
        <p style={{ color: 'var(--text-secondary)', fontSize: 'var(--text-base)' }}>
          Select a client to run an analysis, or add a new one.
        </p>
      </div>

      {/* Client list or empty state */}
      {!initialized ? (
        <p style={{ color: 'var(--text-tertiary)', fontSize: 'var(--text-sm)' }}>Loading clients…</p>
      ) : clients.length === 0 ? (
        <div style={{ background: 'var(--bg-elevated)', border: '2px dashed var(--border-medium)', borderRadius: '12px', padding: '48px 32px', textAlign: 'center', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '16px' }}>
          <div style={{ width: '48px', height: '48px', background: 'var(--accent-subtle)', borderRadius: '12px', display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--accent-primary)' }}>
            <Building2 size={24} />
          </div>
          <div>
            <p style={{ fontWeight: 600, color: 'var(--text-primary)', marginBottom: '4px' }}>No clients yet</p>
            <p style={{ color: 'var(--text-secondary)', fontSize: 'var(--text-sm)' }}>Add your first client to start running GST analyses.</p>
          </div>
          <button
            onClick={() => setShowAdd(true)}
            style={{ display: 'flex', alignItems: 'center', gap: '6px', padding: '10px 20px', borderRadius: '8px', border: 'none', background: 'var(--accent-primary)', color: 'white', fontSize: 'var(--text-sm)', fontWeight: 500, cursor: 'pointer' }}
          >
            <Plus size={14} />
            Add first client
          </button>
        </div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <h2 style={{ fontSize: 'var(--text-base)', fontWeight: 600, color: 'var(--text-primary)' }}>
              Your clients <span style={{ fontWeight: 400, color: 'var(--text-tertiary)', fontSize: 'var(--text-sm)' }}>({clients.length})</span>
            </h2>
            <button
              onClick={() => setShowAdd(true)}
              style={{ display: 'flex', alignItems: 'center', gap: '6px', padding: '7px 14px', borderRadius: '8px', border: '1px solid var(--border-medium)', background: 'transparent', color: 'var(--text-secondary)', fontSize: 'var(--text-sm)', cursor: 'pointer' }}
            >
              <Plus size={13} />
              Add client
            </button>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))', gap: '12px' }}>
            {clients.map((client) => (
              <button
                key={client.client_id}
                onClick={() => navigate(`/dashboard/clients/${client.client_id}`)}
                style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '18px 20px', cursor: 'pointer', textAlign: 'left', boxShadow: 'var(--shadow-sm)', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '12px', transition: 'border-color 150ms, box-shadow 200ms' }}
                onMouseEnter={(e) => { e.currentTarget.style.borderColor = 'var(--border-medium)'; e.currentTarget.style.boxShadow = 'var(--shadow-md)' }}
                onMouseLeave={(e) => { e.currentTarget.style.borderColor = 'var(--border-light)'; e.currentTarget.style.boxShadow = 'var(--shadow-sm)' }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: '12px', minWidth: 0 }}>
                  <div style={{ width: '36px', height: '36px', background: 'var(--accent-subtle)', borderRadius: '8px', display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--accent-primary)', flexShrink: 0 }}>
                    <Building2 size={18} />
                  </div>
                  <div style={{ minWidth: 0 }}>
                    <p style={{ fontWeight: 600, fontSize: 'var(--text-sm)', color: 'var(--text-primary)', marginBottom: '2px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{client.name}</p>
                    <p style={{ fontFamily: 'var(--font-mono)', fontSize: '11px', color: 'var(--text-tertiary)' }}>{client.gstin}</p>
                  </div>
                </div>
                <ArrowRight size={14} style={{ color: 'var(--text-tertiary)', flexShrink: 0 }} />
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Add client modal */}
      {showAdd && (
        <AddClientModal onClose={() => setShowAdd(false)} onCreated={handleClientCreated} />
      )}
    </div>
  )
}
