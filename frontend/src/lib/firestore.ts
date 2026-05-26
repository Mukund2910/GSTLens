import {
  collection, doc, addDoc, updateDoc, deleteDoc,
  onSnapshot, query, orderBy, where, getDocs, Timestamp,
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
  status: 'queued' | 'processing' | 'complete' | 'failed'
  task_type: string
  period: string | null
  itc_at_risk: string | null
  confidence: string | null
  updated_at: string
}

// ── Client helpers ─────────────────────────────────────────────────────────────

/** Real-time subscription to the CA's client list. Returns unsubscribe fn. */
export function subscribeToClients(
  uid: string,
  callback: (clients: FirestoreClient[]) => void,
): () => void {
  const ref = collection(db, 'users', uid, 'clients')
  const q   = query(ref, where('is_active', '==', true), orderBy('created_at', 'desc'))
  return onSnapshot(q, (snap) => {
    callback(
      snap.docs.map((d) => ({
        ...(d.data() as Omit<FirestoreClient, 'client_id'>),
        client_id: d.id,
      })),
    )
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
  const q   = query(
    ref,
    where('client_id', '==', clientId),
    orderBy('updated_at', 'desc'),
  )
  return onSnapshot(q, (snap) => {
    callback(
      snap.docs.map((d) => ({
        ...(d.data() as Omit<FirestoreJobStatus, 'job_id'>),
        job_id: d.id,
      })),
    )
  })
}

/** Written by the backend webhook receiver on job completion. */
export async function writeJobStatus(
  uid: string,
  status: FirestoreJobStatus,
): Promise<void> {
  const ref = doc(db, 'users', uid, 'job_status', status.job_id)
  await updateDoc(ref, { ...status, updated_at: new Date().toISOString() })
}
