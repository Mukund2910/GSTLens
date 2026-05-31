import { apiClient, isMock } from './client'
import type { Job, JobStatus, SubmitJobRequest, AnalysisResult, TaskType, WebhookRegistration } from './types'

// Mock fixture imports
import reconcileFixture from './fixtures/reconcileResult.json'
import vendorRiskFixture from './fixtures/vendorRiskResult.json'
import noticeFixture from './fixtures/noticeResult.json'
import filingCheckFixture from './fixtures/filingCheckResult.json'
import purchaseAuditFixture from './fixtures/purchaseAuditResult.json'
import trendFixture from './fixtures/trendResult.json'

const MOCK_FIXTURES: Partial<Record<TaskType, unknown>> = {
  GSTR2B_RECONCILE: reconcileFixture,
  VENDOR_RISK_SCORE: vendorRiskFixture,
  NOTICE_RESPONSE_DRAFT: noticeFixture,
  FILING_CONSISTENCY_CHECK: filingCheckFixture,
  PURCHASE_REGISTER_AUDIT: purchaseAuditFixture,
  MULTI_PERIOD_TREND: trendFixture,
}

const mockJobs: Map<string, Job> = new Map()

function makeMockJob(req: SubmitJobRequest): Job {
  return {
    job_id: crypto.randomUUID(),
    status: 'queued',
    task_type: req.task_type,
    client_id: req.client_id,
    period: req.period,
    created_at: new Date().toISOString(),
  }
}

async function sleep(ms: number) {
  return new Promise((r) => setTimeout(r, ms))
}

// ── Public API ────────────────────────────────────────────────────────────────

export async function submitJob(req: SubmitJobRequest): Promise<{ job_id: string; status: JobStatus }> {
  if (isMock) {
    const job = makeMockJob(req)
    mockJobs.set(job.job_id, job)
    // Simulate async progression
    setTimeout(async () => {
      const j = mockJobs.get(job.job_id)!
      j.status = 'processing'
      await sleep(3000)
      j.status = 'complete'
      j.completed_at = new Date().toISOString()
      j.result = (MOCK_FIXTURES[req.task_type] ?? reconcileFixture) as AnalysisResult
    }, 500)
    return { job_id: job.job_id, status: 'queued' }
  }
  const res = await apiClient.post<{ job_id: string; status: JobStatus }>('/jobs', req)
  return res.data
}

export async function pollJobStatus(jobId: string): Promise<Job> {
  if (isMock) {
    await sleep(200)
    const job = mockJobs.get(jobId)
    if (!job) throw new Error('Job not found')
    return { ...job }
  }
  const res = await apiClient.get<Job>(`/jobs/${jobId}`)
  return res.data
}

export async function getJobResult(jobId: string): Promise<AnalysisResult> {
  if (isMock) {
    const job = mockJobs.get(jobId)
    if (!job?.result) throw new Error('Result not ready')
    return job.result
  }
  const res = await apiClient.get<Job>(`/jobs/${jobId}`)
  if (!res.data.result) throw new Error('Result not available')
  return res.data.result
}

export async function getJobHistory(filters?: {
  task_type?: TaskType
  status?: JobStatus
  from?: string
  to?: string
}): Promise<Job[]> {
  if (isMock) {
    let jobs = Array.from(mockJobs.values())
    if (filters?.task_type) jobs = jobs.filter((j) => j.task_type === filters.task_type)
    if (filters?.status) jobs = jobs.filter((j) => j.status === filters.status)
    return jobs.sort((a, b) => b.created_at.localeCompare(a.created_at))
  }
  const params: Record<string, string> = {}
  if (filters?.task_type) params.task_type = filters.task_type
  if (filters?.status) params.status_filter = filters.status
  const res = await apiClient.get<Job[]>('/jobs', { params })
  return res.data
}

export async function markNoticeOutcome(
  jobId: string,
  outcome: 'Accepted' | 'Pending' | 'Rejected',
  reference: string,
): Promise<void> {
  if (isMock) return
  await apiClient.post(`/jobs/${jobId}/notice-outcome`, { outcome, reference })
}

export async function uploadFile(
  file: File,
  _fileType: string,
  tenantId: string,
  clientId: string,
  uploadId: string,
): Promise<{ s3_key: string; filename: string }> {
  if (isMock) {
    await sleep(800)
    return { s3_key: `uploads/${tenantId}/${clientId}/${uploadId}/${file.name}`, filename: file.name }
  }
  const form = new FormData()
  form.append('file', file)
  const url = `/uploads?tenant_id=${encodeURIComponent(tenantId)}&client_id=${encodeURIComponent(clientId)}&job_id=${encodeURIComponent(uploadId)}`
  const res = await apiClient.post<{ s3_key: string; filename: string }>(url, form, {
    headers: {
      'Content-Type': 'multipart/form-data',
      'X-Idempotency-Key': crypto.randomUUID(),
    },
  })
  return res.data
}

export async function registerWebhook(
  url: string,
  events: string[],
  secret: string,
  alertThresholdInr: number,
): Promise<WebhookRegistration> {
  const res = await apiClient.post<WebhookRegistration>('/webhooks', {
    url,
    events,
    secret,
    alert_threshold_inr: alertThresholdInr,
  })
  return res.data
}

export async function listWebhooks(): Promise<WebhookRegistration[]> {
  if (isMock) return []
  const res = await apiClient.get<WebhookRegistration[]>('/webhooks')
  return res.data
}

export async function deleteWebhook(webhookId: string): Promise<void> {
  if (isMock) return
  await apiClient.delete(`/webhooks/${webhookId}`)
}

export async function cancelJob(jobId: string): Promise<void> {
  if (isMock) {
    const job = mockJobs.get(jobId)
    if (job) job.status = 'cancelled' as JobStatus
    return
  }
  await apiClient.delete(`/jobs/${jobId}`)
}

export async function deleteJob(jobId: string): Promise<void> {
  if (isMock) {
    mockJobs.delete(jobId)
    return
  }
  await apiClient.delete(`/jobs/${jobId}`)
}
