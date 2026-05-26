import { NavLink } from 'react-router-dom'
import {
  LayoutDashboard, GitMerge, ShieldAlert, TrendingDown,
  FileText, CheckSquare, ClipboardCheck, BarChart2,
  RefreshCw, Share2, Clock, Settings,
} from 'lucide-react'

interface NavItem {
  to: string
  icon: React.ReactNode
  label: string
}

const TOP_ITEMS: NavItem[] = [
  { to: '/', icon: <LayoutDashboard size={16} />, label: 'Dashboard' },
]

const ANALYSIS_ITEMS: NavItem[] = [
  { to: '/reconcile', icon: <GitMerge size={16} />, label: 'GSTR-2B Reconciliation' },
  { to: '/vendor-risk', icon: <ShieldAlert size={16} />, label: 'Vendor Risk Scoring' },
  { to: '/cash-flow', icon: <TrendingDown size={16} />, label: 'Cash Flow Impact' },
  { to: '/notice-response', icon: <FileText size={16} />, label: 'Notice Response' },
  { to: '/filing-check', icon: <CheckSquare size={16} />, label: 'Filing Consistency' },
  { to: '/purchase-audit', icon: <ClipboardCheck size={16} />, label: 'Purchase Register Audit' },
  { to: '/trend', icon: <BarChart2 size={16} />, label: 'Multi-Period Trend' },
  { to: '/rcm', icon: <RefreshCw size={16} />, label: 'RCM Liability' },
  { to: '/isd', icon: <Share2 size={16} />, label: 'ISD Distribution' },
]

const ACCOUNT_ITEMS: NavItem[] = [
  { to: '/history', icon: <Clock size={16} />, label: 'Job History' },
  { to: '/settings', icon: <Settings size={16} />, label: 'Settings' },
]

const activeLinkStyle: React.CSSProperties = {
  background: 'var(--accent-subtle)',
  color: 'var(--accent-primary)',
  borderLeft: '2px solid var(--accent-primary)',
  paddingLeft: 'calc(12px - 2px)',
}

const baseLinkStyle: React.CSSProperties = {
  display: 'flex',
  alignItems: 'center',
  gap: '10px',
  padding: '7px 12px',
  borderRadius: '6px',
  textDecoration: 'none',
  color: 'var(--text-secondary)',
  fontSize: 'var(--text-sm)',
  transition: 'background 150ms ease, color 150ms ease',
  borderLeft: '2px solid transparent',
}

function NavGroup({ items }: { items: NavItem[] }) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '2px' }}>
      {items.map((item) => (
        <NavLink
          key={item.to}
          to={item.to}
          end={item.to === '/'}
          style={({ isActive }) => ({
            ...baseLinkStyle,
            ...(isActive ? activeLinkStyle : {}),
          })}
        >
          {({ isActive }) => (
            <>
              <span style={{ color: isActive ? 'var(--accent-primary)' : 'var(--text-tertiary)', flexShrink: 0 }}>
                {item.icon}
              </span>
              {item.label}
            </>
          )}
        </NavLink>
      ))}
    </div>
  )
}

export function Sidebar() {
  return (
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
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <div
            style={{
              width: '28px',
              height: '28px',
              background: 'var(--accent-primary)',
              borderRadius: '6px',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              color: 'white',
              fontWeight: 700,
              fontSize: '14px',
              flexShrink: 0,
            }}
          >
            G
          </div>
          <span style={{ fontWeight: 600, fontSize: 'var(--text-base)', color: 'var(--text-primary)' }}>GST-IA</span>
        </div>
      </div>

      {/* Nav */}
      <div style={{ padding: '12px 8px', flex: 1, display: 'flex', flexDirection: 'column', gap: '4px' }}>
        <NavGroup items={TOP_ITEMS} />

        <div style={{ borderTop: '1px solid var(--border-light)', margin: '8px 4px' }} />
        <p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-tertiary)', padding: '0 8px 4px', textTransform: 'uppercase', letterSpacing: '0.05em', fontWeight: 500 }}>
          Analysis
        </p>
        <NavGroup items={ANALYSIS_ITEMS} />

        <div style={{ borderTop: '1px solid var(--border-light)', margin: '8px 4px' }} />
        <p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-tertiary)', padding: '0 8px 4px', textTransform: 'uppercase', letterSpacing: '0.05em', fontWeight: 500 }}>
          Account
        </p>
        <NavGroup items={ACCOUNT_ITEMS} />
      </div>
    </nav>
  )
}
