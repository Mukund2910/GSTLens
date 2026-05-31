import { useState, useEffect, useRef } from 'react'
import { pollJobStatus } from '@/api/jobs'
import type { Job } from '@/api/types'

/**
 * Poll GET /jobs/{jobId} until the job reaches a terminal state.
 * - Polls every 2s for the first 30s, then backs off to every 5s.
 * - Stops polling on unmount, or when status is complete/failed/cancelled.
 */
export function useJobStatus(jobId: string | null): { job: Job | null; error: string | null } {
  const [job, setJob]     = useState<Job | null>(null)
  const [error, setError] = useState<string | null>(null)
  const startRef = useRef<number>(0)
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  useEffect(() => {
    if (!jobId) return
    startRef.current = Date.now()
    let cancelled = false

    const poll = async () => {
      try {
        const j = await pollJobStatus(jobId)
        if (cancelled) return
        setJob(j)
        if (j.status === 'complete' || j.status === 'failed' || j.status === 'cancelled') return
        const elapsed = Date.now() - startRef.current
        const interval = elapsed > 30_000 ? 5_000 : 2_000
        timerRef.current = setTimeout(poll, interval)
      } catch (e) {
        if (!cancelled) setError((e as Error).message)
      }
    }

    poll()

    return () => {
      cancelled = true
      if (timerRef.current) clearTimeout(timerRef.current)
    }
  }, [jobId])

  return { job, error }
}
