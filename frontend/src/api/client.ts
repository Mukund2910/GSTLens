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
  (err: AxiosError<{ detail?: string; error_code?: string }>) => {
    const code    = err.response?.data?.error_code
    const detail  = err.response?.data?.detail
    const message = code ? getErrorMessage(code) : (detail ?? 'An unexpected error occurred.')
    return Promise.reject(new Error(message))
  },
)
