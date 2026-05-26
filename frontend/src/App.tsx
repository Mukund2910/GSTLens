import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { Shell } from './components/layout/Shell'
import { Dashboard } from './pages/Dashboard'
import { Reconcile } from './pages/Reconcile'
import { VendorRisk } from './pages/VendorRisk'
import { CashFlow } from './pages/CashFlow'
import { NoticeResponse } from './pages/NoticeResponse'
import { FilingCheck } from './pages/FilingCheck'
import { PurchaseAudit } from './pages/PurchaseAudit'
import { TrendAnalysis } from './pages/TrendAnalysis'
import { RCMLiability } from './pages/RCMLiability'
import { ISDCheck } from './pages/ISDCheck'
import { JobHistory } from './pages/JobHistory'
import { Settings } from './pages/Settings'

export function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<Shell />}>
          <Route path="/" element={<Dashboard />} />
          <Route path="/reconcile" element={<Reconcile />} />
          <Route path="/vendor-risk" element={<VendorRisk />} />
          <Route path="/cash-flow" element={<CashFlow />} />
          <Route path="/notice-response" element={<NoticeResponse />} />
          <Route path="/filing-check" element={<FilingCheck />} />
          <Route path="/purchase-audit" element={<PurchaseAudit />} />
          <Route path="/trend" element={<TrendAnalysis />} />
          <Route path="/rcm" element={<RCMLiability />} />
          <Route path="/isd" element={<ISDCheck />} />
          <Route path="/history" element={<JobHistory />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
  )
}
