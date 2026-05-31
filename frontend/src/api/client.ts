import axios, { type AxiosInstance, type InternalAxiosRequestConfig, type AxiosResponse, type AxiosError } from 'axios'
import { getErrorMessage } from '@/utils/errorMessages'

export const isMock = import.meta.env.VITE_MOCK_API === 'true'

export const apiClient: AxiosInstance = axios.create({
  baseURL: import.meta.env.VITE_API_URL ?? 'http://localhost:8000',
  timeout: 30_000,
  headers: { 'Content-Type': 'application/json' },
})

// Inject Firebase JWT + request ID on every real request
apiClient.interceptors.request.use(async (config: InternalAxiosRequestConfig) => {
  if (!isMock) {
    // Dynamic import avoids circular dependency with firebase.ts
    const { auth } = await import('@/lib/firebase')
    const user = auth.currentUser
    if (user) {
      const token = await user.getIdToken()
      config.headers.Authorization = `Bearer ${token}`
    }
  }
  config.headers['X-Request-ID'] = crypto.randomUUID()
  return config
})

// Map HTTP errors to user-readable messages; retry once on 401 with force-refreshed token
apiClient.interceptors.response.use(
  (res: AxiosResponse) => res,
  async (err: AxiosError<{ detail?: unknown; error_code?: string }>) => {
    const status = err.response?.status
    const config = err.config as (InternalAxiosRequestConfig & { _retried?: boolean }) | undefined

    // 401: force-refresh the Firebase token and retry once
    if (status === 401 && config && !config._retried && !isMock) {
      config._retried = true
      try {
        const { auth } = await import('@/lib/firebase')
        const user = auth.currentUser
        if (user) {
          const token = await user.getIdToken(true) // force refresh
          config.headers = config.headers ?? {}
          config.headers.Authorization = `Bearer ${token}`
          return apiClient(config)
        }
      } catch {
        // fall through to error mapping below
      }
    }

    // 413: file size exceeded
    if (status === 413) {
      return Promise.reject(new Error('File too large — maximum upload size is 50 MB'))
    }

    const code   = err.response?.data?.error_code as string | undefined
    const raw    = err.response?.data?.detail
    const detail = typeof raw === 'string'
      ? raw
      : Array.isArray(raw)
        ? raw.map((e: { msg?: string }) => e?.msg ?? JSON.stringify(e)).join('; ')
        : raw != null
          ? JSON.stringify(raw)
          : null
    const fallback = err.response
      ? `Server error ${status}: ${JSON.stringify(err.response.data).slice(0, 200)}`
      : `Network error: ${err.message}`
    const message = code ? getErrorMessage(code) : (detail ?? fallback)
    return Promise.reject(new Error(message))
  },
)

// ── Typed helpers for endpoints not covered in jobs.ts ────────────────────────

export async function getHealth(): Promise<{ status: string; service: string }> {
  const res = await apiClient.get<{ status: string; service: string }>('/health')
  return res.data
}

export async function getTenant(tenantId: string): Promise<{ tenant_id: string; name: string; plan: string }> {
  const res = await apiClient.get<{ tenant_id: string; name: string; plan: string }>(`/tenants/${tenantId}`)
  return res.data
}

export async function createApiKey(tenantId: string): Promise<{ api_key: string }> {
  const res = await apiClient.post<{ api_key: string }>(`/tenants/${tenantId}/keys`)
  return res.data
}

export async function exportAuditLog(params?: { from?: string; to?: string; limit?: number }): Promise<string> {
  const res = await apiClient.get<string>('/audit/export', {
    params,
    headers: { Accept: 'application/x-ndjson' },
    responseType: 'text',
  })
  return res.data
}
