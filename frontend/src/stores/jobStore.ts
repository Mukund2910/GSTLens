import { create } from 'zustand'
import type { Job, AnalysisResult } from '@/api/types'

interface JobState {
  activeJobId: string | null
  activeJobStatus: Job['status'] | null
  activeResult: AnalysisResult | null
  selectedClientId: string | null
  selectedClientName: string | null

  setActiveJob: (jobId: string, status: Job['status']) => void
  updateJobStatus: (status: Job['status']) => void
  setResult: (result: AnalysisResult) => void
  clearJob: () => void
  setSelectedClient: (clientId: string, clientName: string) => void
}

export const useJobStore = create<JobState>((set) => ({
  activeJobId: null,
  activeJobStatus: null,
  activeResult: null,
  selectedClientId: null,
  selectedClientName: null,

  setActiveJob(jobId, status) {
    set({ activeJobId: jobId, activeJobStatus: status, activeResult: null })
  },

  updateJobStatus(status) {
    set({ activeJobStatus: status })
  },

  setResult(result) {
    set({ activeResult: result, activeJobStatus: 'complete' })
  },

  clearJob() {
    set({ activeJobId: null, activeJobStatus: null, activeResult: null })
  },

  setSelectedClient(clientId, clientName) {
    set({ selectedClientId: clientId, selectedClientName: clientName })
  },
}))
