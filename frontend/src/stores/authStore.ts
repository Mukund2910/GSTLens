import { create } from 'zustand'

interface AuthState {
  token: string | null
  tenantId: string | null
  tenantName: string | null
  plan: 'starter' | 'professional' | 'enterprise' | null
  // API keys are never stored in localStorage — memory only
  setAuth: (token: string, tenantId: string, tenantName: string, plan: string) => void
  clearAuth: () => void
  isAuthenticated: () => boolean
}

export const useAuthStore = create<AuthState>((set, get) => ({
  token: sessionStorage.getItem('gst_ia_token'),
  tenantId: sessionStorage.getItem('gst_ia_tenant_id'),
  tenantName: sessionStorage.getItem('gst_ia_tenant_name'),
  plan: (sessionStorage.getItem('gst_ia_plan') as AuthState['plan']) ?? null,

  setAuth(token, tenantId, tenantName, plan) {
    sessionStorage.setItem('gst_ia_token', token)
    sessionStorage.setItem('gst_ia_tenant_id', tenantId)
    sessionStorage.setItem('gst_ia_tenant_name', tenantName)
    sessionStorage.setItem('gst_ia_plan', plan)
    set({ token, tenantId, tenantName, plan: plan as AuthState['plan'] })
  },

  clearAuth() {
    sessionStorage.clear()
    set({ token: null, tenantId: null, tenantName: null, plan: null })
  },

  isAuthenticated() {
    return !!get().token
  },
}))
