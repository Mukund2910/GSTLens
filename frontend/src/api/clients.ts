import { apiClient, isMock } from './client'
import { createClient, softDeleteClient, subscribeToClients } from '@/lib/firestore'
import type { FirestoreClient } from '@/lib/firestore'

export type { FirestoreClient as Client }

// Client CRUD goes directly to Firestore (metadata only).
// The backend is called only for /auth/verify and job submission.

export { subscribeToClients, createClient, softDeleteClient }

// Backend endpoint — verify CA identity and create/get tenant record in Supabase
export async function verifyAuth(firmName?: string): Promise<{ tenant_id: string; plan: string }> {
  if (isMock) return { tenant_id: 'mock-tenant-001', plan: 'professional' }
  const res = await apiClient.post<{ tenant_id: string; plan: string }>('/auth/verify', {
    firm_name: firmName,
  })
  return res.data
}
