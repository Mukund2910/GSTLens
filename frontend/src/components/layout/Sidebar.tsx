import { useEffect, useState } from 'react'
import { NavLink, useNavigate, useParams } from 'react-router-dom'
import { Plus, Building2, Settings, Clock } from 'lucide-react'
import { subscribeToClients, type FirestoreClient } from '@/lib/firestore'
import { useAuthStore } from '@/stores/authStore'
import { AddClientModal } from '@/components/clients/AddClientModal'

export function Sidebar() {
  const { user }   = useAuthStore()
  const navigate   = useNavigate()
  const { clientId: activeClientId } = useParams<{ clientId?: string }>()

  const [clients,  setClients]  = useState<FirestoreClient[]>([])
  const [showAdd,  setShowAdd]  = useState(false)

  useEffect(() => {
    if (!user) return
    const unsub = subscribeToClients(user.uid, setClients)
    return unsub
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.uid])

  function handleClientCreated(clientId: string) {
    setShowAdd(false)
    navigate(`/dashboard/clients/${clientId}`)
  }

  return (
    <>
      <nav
        style={{
          width: '240px',
          flexShrink: 0,
          background: 'var(--bg-secondary)',
          borderRight: '1px solid var(--border-light)',
          height: '100vh',
          position: 'sticky',
          top: 0,
          overflowY: 'auto',
          display: 'flex',
          flexDirection: 'column',
        }}
      >
        {/* Logo */}
        <div style={{ padding: '20px 16px 16px', borderBottom: '1px solid var(--border-light)' }}>
          <NavLink to="/dashboard" style={{ textDecoration: 'none', display: 'flex', alignItems: 'center', gap: '10px' }}>
            <div style={{ width: '28px', height: '28px', background: 'var(--accent-primary)', borderRadius: '6px', display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'white', fontWeight: 700, fontSize: '14px', flexShrink: 0 }}>G</div>
            <span style={{ fontWeight: 600, fontSize: 'var(--text-base)', color: 'var(--text-primary)' }}>GST-IA</span>
          </NavLink>
        </div>

        {/* Clients section */}
        <div style={{ flex: 1, padding: '12px 8px', display: 'flex', flexDirection: 'column', gap: '2px', overflowY: 'auto' }}>

          {/* Add client button */}
          <button
            onClick={() => setShowAdd(true)}
            style={{ display: 'flex', alignItems: 'center', gap: '8px', padding: '7px 12px', borderRadius: '6px', background: 'none', border: 'none', cursor: 'pointer', color: 'var(--accent-primary)', fontSize: 'var(--text-sm)', fontWeight: 500, width: '100%', textAlign: 'left' }}
          >
            <Plus size={14} />
            Add client
          </button>

          {clients.length > 0 && (
            <>
              <p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-tertiary)', padding: '8px 12px 4px', textTransform: 'uppercase', letterSpacing: '0.05em', fontWeight: 500 }}>
                Clients
              </p>
              {clients.map((client) => {
                const isActive = activeClientId === client.client_id
                return (
                  <NavLink
                    key={client.client_id}
                    to={`/dashboard/clients/${client.client_id}`}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: '9px',
                      padding: '7px 12px',
                      borderRadius: '6px',
                      textDecoration: 'none',
                      color: isActive ? 'var(--accent-primary)' : 'var(--text-secondary)',
                      background: isActive ? 'var(--accent-subtle)' : 'transparent',
                      borderLeft: `2px solid ${isActive ? 'var(--accent-primary)' : 'transparent'}`,
                      paddingLeft: isActive ? 'calc(12px - 2px)' : '12px',
                      fontSize: 'var(--text-sm)',
                      transition: 'background 150ms, color 150ms',
                    }}
                  >
                    <Building2 size={14} style={{ color: isActive ? 'var(--accent-primary)' : 'var(--text-tertiary)', flexShrink: 0 }} />
                    <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{client.name}</span>
                  </NavLink>
                )
              })}
            </>
          )}

          {/* Spacer */}
          <div style={{ flex: 1 }} />

          {/* Account links */}
          <div style={{ borderTop: '1px solid var(--border-light)', paddingTop: '8px', marginTop: '8px', display: 'flex', flexDirection: 'column', gap: '2px' }}>
            {[
              { to: '/history', icon: <Clock size={14} />, label: 'Job History' },
              { to: '/settings', icon: <Settings size={14} />, label: 'Settings' },
            ].map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                style={({ isActive }) => ({
                  display: 'flex', alignItems: 'center', gap: '9px', padding: '7px 12px',
                  borderRadius: '6px', textDecoration: 'none', fontSize: 'var(--text-sm)',
                  color: isActive ? 'var(--accent-primary)' : 'var(--text-secondary)',
                  background: isActive ? 'var(--accent-subtle)' : 'transparent',
                  borderLeft: `2px solid ${isActive ? 'var(--accent-primary)' : 'transparent'}`,
                  paddingLeft: isActive ? 'calc(12px - 2px)' : '12px',
                })}
              >
                <span style={{ color: 'var(--text-tertiary)' }}>{item.icon}</span>
                {item.label}
              </NavLink>
            ))}
          </div>
        </div>
      </nav>

      {showAdd && (
        <AddClientModal onClose={() => setShowAdd(false)} onCreated={handleClientCreated} />
      )}
    </>
  )
}
