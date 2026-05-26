import { useLocation } from 'react-router-dom'
import { Bell, ChevronDown, LogOut, User } from 'lucide-react'
import { useState } from 'react'
import { useAuthStore } from '@/stores/authStore'

const ROUTE_TITLES: Record<string, string> = {
  '/': 'Dashboard',
  '/reconcile': 'GSTR-2B Reconciliation',
  '/vendor-risk': 'Vendor Risk Scoring',
  '/cash-flow': 'Cash Flow Impact',
  '/notice-response': 'Notice Response Drafting',
  '/filing-check': 'Filing Consistency Check',
  '/purchase-audit': 'Purchase Register Audit',
  '/trend': 'Multi-Period ITC Trend',
  '/rcm': 'RCM Liability Check',
  '/isd': 'ISD Distribution Check',
  '/history': 'Job History',
  '/settings': 'Settings',
}

export function TopBar() {
  const location = useLocation()
  const { tenantName, clearAuth } = useAuthStore()
  const [userMenuOpen, setUserMenuOpen] = useState(false)
  const title = ROUTE_TITLES[location.pathname] ?? 'GST-IA'

  return (
    <div
      style={{
        height: '56px',
        background: 'var(--bg-primary)',
        borderBottom: '1px solid var(--border-light)',
        display: 'flex',
        alignItems: 'center',
        padding: '0 24px',
        gap: '16px',
        position: 'sticky',
        top: 0,
        zIndex: 30,
      }}
    >
      <h1 style={{ flex: 1, fontSize: 'var(--text-lg)', fontWeight: 600, color: 'var(--text-primary)', margin: 0 }}>
        {title}
      </h1>

      {/* Notification bell */}
      <button
        style={{
          background: 'none',
          border: '1px solid var(--border-light)',
          borderRadius: '8px',
          padding: '6px',
          cursor: 'pointer',
          color: 'var(--text-secondary)',
          display: 'flex',
          alignItems: 'center',
        }}
        aria-label="Notifications"
      >
        <Bell size={16} />
      </button>

      {/* User menu */}
      <div style={{ position: 'relative' }}>
        <button
          onClick={() => setUserMenuOpen((v) => !v)}
          style={{
            background: 'none',
            border: '1px solid var(--border-light)',
            borderRadius: '8px',
            padding: '6px 10px',
            cursor: 'pointer',
            color: 'var(--text-secondary)',
            display: 'flex',
            alignItems: 'center',
            gap: '6px',
            fontSize: 'var(--text-sm)',
          }}
        >
          <User size={14} />
          <span>{tenantName ?? 'Account'}</span>
          <ChevronDown size={12} />
        </button>

        {userMenuOpen && (
          <div
            style={{
              position: 'absolute',
              right: 0,
              top: 'calc(100% + 6px)',
              background: 'var(--bg-elevated)',
              border: '1px solid var(--border-light)',
              borderRadius: '10px',
              boxShadow: 'var(--shadow-md)',
              minWidth: '160px',
              zIndex: 50,
              overflow: 'hidden',
            }}
          >
            <button
              onClick={() => { clearAuth(); setUserMenuOpen(false) }}
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: '8px',
                width: '100%',
                padding: '10px 14px',
                background: 'none',
                border: 'none',
                cursor: 'pointer',
                color: 'var(--text-secondary)',
                fontSize: 'var(--text-sm)',
                textAlign: 'left',
              }}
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
