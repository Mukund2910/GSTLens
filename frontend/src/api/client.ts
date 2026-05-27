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

// Map HTTP errors to user-readable messages
apiClient.interceptors.response.use(
  (res: AxiosResponse) => res,
  (err: AxiosError<{ detail?: unknown; error_code?: string }>) => {
    const code   = err.response?.data?.error_code as string | undefined
    const raw    = err.response?.data?.detail
    const detail = typeof raw === 'string'
      ? raw
      : Array.isArray(raw)
        ? raw.map((e: { msg?: string }) => e?.msg ?? JSON.stringify(e)).join('; ')
        : raw != null
          ? JSON.stringify(raw)
          : null
    const status  = err.response?.status
    const fallback = err.response
      ? `Server error ${status}: ${JSON.stringify(err.response.data).slice(0, 200)}`
      : `Network error: ${err.message}`
    const message = code ? getErrorMessage(code) : (detail ?? fallback)
    return Promise.reject(new Error(message))
  },
)
