import {
  collection, doc, addDoc, updateDoc, setDoc, deleteDoc,
  onSnapshot, query, where,
} from 'firebase/firestore'
import { db } from './firebase'

// ── Types ─────────────────────────────────────────────────────────────────────

export interface FirestoreClient {
  client_id: string
  name: string
  gstin: string
  contact_name: string
  contact_email: string
  is_active: boolean
  created_at: string
}

export interface FirestoreJobStatus {
  job_id: string
  client_id: string
  status: 'queued' | 'processing' | 'complete' | 'failed' | 'cancelled'
  task_type: string
  period: string | null
  itc_at_risk: string | null
  confidence: string | null
  created_at: string
  updated_at: string
  result?: Record<string, unknown> | null
  error_message?: string | null
}

// ── Client helpers ─────────────────────────────────────────────────────────────

/** Real-time subscription to the CA's client list. Returns unsubscribe fn. */
export function subscribeToClients(
  uid: string,
  callback: (clients: FirestoreClient[]) => void,
): () => void {
  const ref = collection(db, 'users', uid, 'clients')
  const q   = query(ref, where('is_active', '==', true))
  return onSnapshot(q, (snap) => {
    const clients = snap.docs
      .map((d) => ({ ...(d.data() as Omit<FirestoreClient, 'client_id'>), client_id: d.id }))
      .sort((a, b) => b.created_at.localeCompare(a.created_at))
    callback(clients)
  })
}

export async function createClient(
  uid: string,
  data: { name: string; gstin: string; contact_name: string; contact_email: string },
): Promise<string> {
  const ref    = collection(db, 'users', uid, 'clients')
  const docRef = await addDoc(ref, {
    ...data,
    is_active:  true,
    created_at: new Date().toISOString(),
  })
  return docRef.id
}

export async function softDeleteClient(uid: string, clientId: string): Promise<void> {
  const ref = doc(db, 'users', uid, 'clients', clientId)
  await updateDoc(ref, { is_active: false })
}

// ── Job status helpers ─────────────────────────────────────────────────────────

/** Real-time job status feed for one client. Returns unsubscribe fn. */
export function subscribeToJobStatuses(
  uid: string,
  clientId: string,
  callback: (jobs: FirestoreJobStatus[]) => void,
): () => void {
  const ref = collection(db, 'users', uid, 'job_status')
  const q   = query(ref, where('client_id', '==', clientId))
  return onSnapshot(q, (snap) => {
    const jobs = snap.docs
      .map((d) => ({ ...(d.data() as Omit<FirestoreJobStatus, 'job_id'>), job_id: d.id }))
      .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
    callback(jobs)
  })
}

/** Create or overwrite a job status document. Used by both backend webhook and frontend mock. */
export async function setJobStatus(
  uid: string,
  status: FirestoreJobStatus,
): Promise<void> {
  const ref = doc(db, 'users', uid, 'job_status', status.job_id)
  await setDoc(ref, { ...status, updated_at: new Date().toISOString() })
}

/** Hard-delete a job status document. */
export async function deleteJobStatus(uid: string, jobId: string): Promise<void> {
  const ref = doc(db, 'users', uid, 'job_status', jobId)
  await deleteDoc(ref)
}

/** Patch specific fields on an existing job status document. */
export async function patchJobStatus(
  uid: string,
  jobId: string,
  updates: Partial<FirestoreJobStatus>,
): Promise<void> {
  const ref = doc(db, 'users', uid, 'job_status', jobId)
  await updateDoc(ref, { ...updates, updated_at: new Date().toISOString() })
}
