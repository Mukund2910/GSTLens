import { create } from 'zustand'
import type { User } from 'firebase/auth'

interface AuthState {
  user: User | null
  initialized: boolean   // false until onAuthStateChanged fires for the first time
  firmName: string | null
  plan: 'starter' | 'professional' | 'enterprise' | null
  setUser: (user: User | null) => void
  setInitialized: () => void
  setFirmName: (name: string) => void
  setPlan: (plan: AuthState['plan']) => void
  isAuthenticated: () => boolean
}

export const useAuthStore = create<AuthState>((set, get) => ({
  user:        null,
  initialized: false,
  firmName:    null,
  plan:        null,

  setUser:        (user)     => set({ user }),
  setInitialized: ()         => set({ initialized: true }),
  setFirmName:    (firmName) => set({ firmName }),
  setPlan:        (plan)     => set({ plan }),
  isAuthenticated: ()        => !!get().user,
}))
