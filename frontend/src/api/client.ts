import axios, { type AxiosInstance, type InternalAxiosRequestConfig, type AxiosResponse, type AxiosError } from 'axios'
import { getErrorMessage } from '@/utils/errorMessages'

const isMock = import.meta.env.VITE_MOCK_API === 'true'

export const apiClient: AxiosInstance = axios.create({
  baseURL: import.meta.env.VITE_API_URL ?? 'http://localhost:8000',
  timeout: 30_000,
  headers: { 'Content-Type': 'application/json' },
})

// Inject JWT + request ID on every request
apiClient.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  const token = sessionStorage.getItem('gst_ia_token')
  if (token) config.headers.Authorization = `Bearer ${token}`
  config.headers['X-Request-ID'] = crypto.randomUUID()
  return config
})

// Map HTTP errors to user-readable messages
apiClient.interceptors.response.use(
  (res: AxiosResponse) => res,
  (err: AxiosError<{ detail?: string; error_code?: string }>) => {
    const code = err.response?.data?.error_code
    const detail = err.response?.data?.detail
    const message = code ? getErrorMessage(code) : (detail ?? 'An unexpected error occurred.')
    return Promise.reject(new Error(message))
  },
)

// Mock interceptor — short-circuits all requests when VITE_MOCK_API=true
if (isMock) {
  apiClient.interceptors.request.use(async (config) => {
    // Handled in jobs.ts mock layer — passthrough here
    return config
  })
}

export { isMock }
