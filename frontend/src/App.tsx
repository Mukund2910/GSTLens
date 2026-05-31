import { useEffect } from 'react'
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { onAuthStateChanged } from 'firebase/auth'
import { auth } from '@/lib/firebase'
import { useAuthStore } from '@/stores/authStore'
import { Shell } from '@/components/layout/Shell'
import { ProtectedRoute } from '@/components/auth/ProtectedRoute'

// Auth pages (public)
import { Login }    from '@/pages/Login'
import { Register } from '@/pages/Register'

// App pages (protected)
import { Dashboard }       from '@/pages/Dashboard'
import { ClientWorkspace } from '@/pages/ClientWorkspace'
import { JobHistory }      from '@/pages/JobHistory'
import { Settings }        from '@/pages/Settings'

// Legacy task pages — still accessible for direct access
import { Reconcile }      from '@/pages/Reconcile'
import { VendorRisk }     from '@/pages/VendorRisk'
import { CashFlow }       from '@/pages/CashFlow'
import { NoticeResponse } from '@/pages/NoticeResponse'
import { FilingCheck }    from '@/pages/FilingCheck'
import { PurchaseAudit }  from '@/pages/PurchaseAudit'
import { TrendAnalysis }  from '@/pages/TrendAnalysis'
import { RCMLiability }   from '@/pages/RCMLiability'
import { ISDCheck }       from '@/pages/ISDCheck'

export function App() {
  const { setUser, setInitialized } = useAuthStore()

  // Wire Firebase auth state to the Zustand store once, at app root
  useEffect(() => {
    const unsub = onAuthStateChanged(auth, (user) => {
      setUser(user)
      setInitialized()
    })
    return unsub
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  return (
    <BrowserRouter>
      <Routes>
        {/* ── Public routes ───────────────────────────────────────────── */}
        <Route path="/login"    element={<Login />} />
        <Route path="/register" element={<Register />} />

        {/* ── Protected routes — all wrapped in Shell ──────────────── */}
        <Route element={<ProtectedRoute />}>
          <Route element={<Shell />}>
            <Route path="/dashboard"                          element={<Dashboard />} />
            <Route path="/dashboard/clients/:clientId"        element={<ClientWorkspace />} />
            <Route path="/history"                            element={<JobHistory />} />
            <Route path="/settings"                           element={<Settings />} />

            {/* Legacy direct task routes */}
            <Route path="/reconcile"     element={<Reconcile />} />
            <Route path="/vendor-risk"   element={<VendorRisk />} />
            <Route path="/cash-flow"     element={<CashFlow />} />
            <Route path="/notice-response" element={<NoticeResponse />} />
            <Route path="/filing-check"  element={<FilingCheck />} />
            <Route path="/purchase-audit" element={<PurchaseAudit />} />
            <Route path="/trend"         element={<TrendAnalysis />} />
            <Route path="/rcm"           element={<RCMLiability />} />
            <Route path="/isd"           element={<ISDCheck />} />

            {/* Catch-all */}
            <Route path="*" element={<Navigate to="/dashboard" replace />} />
          </Route>
        </Route>

        {/* Root → dashboard (ProtectedRoute will redirect to /login if unauth) */}
        <Route path="/" element={<Navigate to="/dashboard" replace />} />
      </Routes>
    </BrowserRouter>
  )
}
