import { useState } from 'react'
import { useLocation, useParams } from 'react-router-dom'
import { Bell, ChevronDown, LogOut, User } from 'lucide-react'
import { signOut } from 'firebase/auth'
import { auth } from '@/lib/firebase'
import { useAuthStore } from '@/stores/authStore'

function usePageTitle(): string {
  const location = useLocation()
  const { clientId } = useParams<{ clientId?: string }>()

  if (location.pathname === '/dashboard')         return 'Dashboard'
  if (location.pathname === '/history')           return 'Job History'
  if (location.pathname === '/settings')          return 'Settings'
  if (clientId && location.pathname.includes('/dashboard/clients/')) return 'Client Workspace'
  return 'GST-IA'
}

export function TopBar() {
  const title = usePageTitle()
  const { user } = useAuthStore()
  const [menuOpen, setMenuOpen] = useState(false)

  const displayName = user?.displayName ?? user?.email ?? 'Account'

  async function handleSignOut() {
    setMenuOpen(false)
    await signOut(auth)
  }

  return (
    <div style={{ height: '56px', background: 'var(--bg-primary)', borderBottom: '1px solid var(--border-light)', display: 'flex', alignItems: 'center', padding: '0 24px', gap: '16px', position: 'sticky', top: 0, zIndex: 30 }}>

      <h1 style={{ flex: 1, fontSize: 'var(--text-lg)', fontWeight: 600, color: 'var(--text-primary)', margin: 0 }}>
        {title}
      </h1>

      {/* Notification bell */}
      <button style={{ background: 'none', border: '1px solid var(--border-light)', borderRadius: '8px', padding: '6px', cursor: 'pointer', color: 'var(--text-secondary)', display: 'flex', alignItems: 'center' }} aria-label="Notifications">
        <Bell size={16} />
      </button>

      {/* User menu */}
      <div style={{ position: 'relative' }}>
        <button
          onClick={() => setMenuOpen((v) => !v)}
          style={{ background: 'none', border: '1px solid var(--border-light)', borderRadius: '8px', padding: '6px 10px', cursor: 'pointer', color: 'var(--text-secondary)', display: 'flex', alignItems: 'center', gap: '6px', fontSize: 'var(--text-sm)' }}
        >
          {user?.photoURL
            ? <img src={user.photoURL} alt="" style={{ width: '18px', height: '18px', borderRadius: '50%' }} />
            : <User size={14} />
          }
          <span style={{ maxWidth: '140px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{displayName}</span>
          <ChevronDown size={12} />
        </button>

        {menuOpen && (
          <div style={{ position: 'absolute', right: 0, top: 'calc(100% + 6px)', background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', boxShadow: 'var(--shadow-md)', minWidth: '180px', zIndex: 50, overflow: 'hidden' }}>
            <div style={{ padding: '12px 14px', borderBottom: '1px solid var(--border-light)' }}>
              <p style={{ fontSize: 'var(--text-sm)', fontWeight: 500, color: 'var(--text-primary)', margin: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{displayName}</p>
              {user?.email && (
                <p style={{ fontSize: '11px', color: 'var(--text-tertiary)', margin: '2px 0 0', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{user.email}</p>
              )}
            </div>
            <button
              onClick={handleSignOut}
              style={{ display: 'flex', alignItems: 'center', gap: '8px', width: '100%', padding: '10px 14px', background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text-secondary)', fontSize: 'var(--text-sm)', textAlign: 'left' }}
            >
              <LogOut size={14} />
              Sign out
            </button>
          </div>
        )}
      </div>
    </div>
  )
}
