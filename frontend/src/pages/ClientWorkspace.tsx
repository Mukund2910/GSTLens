import { useState, useEffect } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { Plus, ArrowLeft } from 'lucide-react'
import { subscribeToClients, subscribeToJobStatuses, softDeleteClient, setJobStatus, patchJobStatus, deleteJobStatus } from '@/lib/firestore'
import type { FirestoreClient, FirestoreJobStatus } from '@/lib/firestore'
import { useAuthStore } from '@/stores/authStore'
import { ClientHeader } from '@/components/clients/ClientHeader'
import { NewAnalysisModal } from '@/components/jobs/NewAnalysisModal'
import { JobCard } from '@/components/jobs/JobCard'
import { JobStatusPoller } from '@/components/shared/JobStatusPoller'
import { deleteJob } from '@/api/jobs'
import type { Job } from '@/api/types'
import type { TaskType } from '@/api/types'

export function ClientWorkspace() {
  const { clientId } = useParams<{ clientId: string }>()
  const { user }     = useAuthStore()
  const navigate     = useNavigate()

  const [client,       setClient]       = useState<FirestoreClient | null>(null)
  const [jobStatuses,  setJobStatuses]  = useState<FirestoreJobStatus[]>([])
  const [showModal,    setShowModal]    = useState(false)
  const [activeJobId,  setActiveJobId]  = useState<string | null>(null)
  const [deleteConfirm, setDeleteConfirm] = useState(false)

  // Subscribe to client metadata
  useEffect(() => {
    if (!user || !clientId) return
    const unsub = subscribeToClients(user.uid, (clients) => {
      setClient(clients.find((c) => c.client_id === clientId) ?? null)
    })
    return unsub
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.uid, clientId])

  // Subscribe to real-time job statuses for this client
  useEffect(() => {
    if (!user || !clientId) return
    const unsub = subscribeToJobStatuses(user.uid, clientId, setJobStatuses)
    return unsub
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.uid, clientId])

  function handleJobSubmitted(jobId: string, taskType: TaskType) {
    setActiveJobId(jobId)
    if (user && clientId) {
      const now = new Date().toISOString()
      setJobStatus(user.uid, {
        job_id: jobId, client_id: clientId, status: 'queued',
        task_type: taskType, period: null, itc_at_risk: null,
        confidence: null, created_at: now, updated_at: now,
      })
    }
  }

  function handleJobPolled(job: Job) {
    if (job.status === 'complete' || job.status === 'failed') {
      setActiveJobId(null)
      if (user && clientId) {
        const r = job.result as unknown as Record<string, unknown> | undefined
        const itcAtRisk = r?.itc_at_risk_inr != null ? String(r.itc_at_risk_inr) : null
        const confidence = r?.confidence != null
          ? String((r.confidence as Record<string, unknown>)?.level ?? '').toUpperCase() || null
          : null
        patchJobStatus(user.uid, job.job_id, {
          status: job.status as 'complete' | 'failed',
          period: job.period ?? null,
          result: r ?? null,
          itc_at_risk: itcAtRisk,
          confidence,
          error_message: job.error_message ?? null,
        })
      }
    }
  }

  async function handleCancelJob(jobId: string) {
    if (jobId === activeJobId) setActiveJobId(null)
    if (user && clientId) {
      await patchJobStatus(user.uid, jobId, { status: 'cancelled' })
    }
  }

  async function handleDeleteJob(jobId: string) {
    if (user) {
      await deleteJobStatus(user.uid, jobId)
    }
    try { await deleteJob(jobId) } catch { /* already gone */ }
  }

  async function handleDeleteClient() {
    if (!user || !clientId) return
    await softDeleteClient(user.uid, clientId)
    navigate('/dashboard')
  }

  if (!client) {
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
        <button onClick={() => navigate('/dashboard')} style={{ alignSelf: 'flex-start', display: 'flex', alignItems: 'center', gap: '6px', background: 'none', border: 'none', color: 'var(--text-secondary)', fontSize: 'var(--text-sm)', cursor: 'pointer' }}>
          <ArrowLeft size={14} /> Dashboard
        </button>
        <p style={{ color: 'var(--text-tertiary)', fontSize: 'var(--text-sm)' }}>Client not found or removed.</p>
      </div>
    )
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>

      {/* Delete confirmation */}
      {deleteConfirm && (
        <div style={{ position: 'fixed', inset: 0, background: 'rgba(26,26,25,0.5)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 100 }}>
          <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '12px', padding: '28px', maxWidth: '360px', width: '100%', display: 'flex', flexDirection: 'column', gap: '16px', boxShadow: 'var(--shadow-lg)' }}>
            <h3 style={{ fontWeight: 600, color: 'var(--text-primary)' }}>Remove {client.name}?</h3>
            <p style={{ fontSize: 'var(--text-sm)', color: 'var(--text-secondary)', lineHeight: '1.6' }}>
              This will hide the client from your list. All analysis history is preserved for audit purposes and cannot be deleted.
            </p>
            <div style={{ display: 'flex', gap: '10px' }}>
              <button onClick={() => setDeleteConfirm(false)} style={{ flex: 1, padding: '9px', borderRadius: '8px', border: '1px solid var(--border-medium)', background: 'transparent', cursor: 'pointer', fontSize: 'var(--text-sm)', color: 'var(--text-secondary)' }}>Cancel</button>
              <button onClick={handleDeleteClient} style={{ flex: 1, padding: '9px', borderRadius: '8px', border: 'none', background: 'var(--danger-text)', color: 'white', cursor: 'pointer', fontSize: 'var(--text-sm)', fontWeight: 500 }}>Remove client</button>
            </div>
          </div>
        </div>
      )}

      {/* Client header */}
      <ClientHeader client={client} onDelete={() => setDeleteConfirm(true)} />

      {/* Toolbar */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <h3 style={{ fontSize: 'var(--text-base)', fontWeight: 600, color: 'var(--text-primary)' }}>
          Analysis history
          {jobStatuses.length > 0 && (
            <span style={{ marginLeft: '8px', fontSize: 'var(--text-xs)', color: 'var(--text-tertiary)', fontWeight: 400 }}>({jobStatuses.length})</span>
          )}
        </h3>
        <button
          onClick={() => setShowModal(true)}
          style={{ display: 'flex', alignItems: 'center', gap: '6px', padding: '8px 16px', borderRadius: '8px', border: 'none', background: 'var(--accent-primary)', color: 'white', fontSize: 'var(--text-sm)', fontWeight: 500, cursor: 'pointer' }}
        >
          <Plus size={14} />
          New Analysis
        </button>
      </div>

      {/* Active job poller (for jobs just submitted, before Firestore updates) */}
      {activeJobId && (
        <JobStatusPoller
          jobId={activeJobId}
          onComplete={handleJobPolled}
          onCancel={() => handleCancelJob(activeJobId)}
          onError={(_msg) => {
            setActiveJobId(null)
            if (user && clientId) {
              patchJobStatus(user.uid, activeJobId, { status: 'failed' })
            }
          }}
        />
      )}

      {/* Job history */}
      {jobStatuses.length === 0 ? (
        <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '48px 24px', textAlign: 'center', boxShadow: 'var(--shadow-sm)' }}>
          <p style={{ color: 'var(--text-secondary)', fontSize: 'var(--text-sm)', marginBottom: '16px' }}>No analyses yet for {client.name}.</p>
          <button
            onClick={() => setShowModal(true)}
            style={{ padding: '9px 20px', borderRadius: '8px', border: 'none', background: 'var(--accent-primary)', color: 'white', fontSize: 'var(--text-sm)', fontWeight: 500, cursor: 'pointer' }}
          >
            Run first analysis
          </button>
        </div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
          {jobStatuses.map((job) => (
            <JobCard key={job.job_id} jobStatus={job} onCancel={handleCancelJob} onDelete={handleDeleteJob} />
          ))}
        </div>
      )}

      {/* New analysis modal */}
      {showModal && (
        <NewAnalysisModal
          clientId={clientId!}
          clientName={client.name}
          onClose={() => setShowModal(false)}
          onJobSubmitted={handleJobSubmitted}
        />
      )}
    </div>
  )
}
