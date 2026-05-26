import { useState, useEffect } from 'react'
import { Plus, Trash2 } from 'lucide-react'
import { listWebhooks, registerWebhook, deleteWebhook } from '@/api/jobs'
import { ErrorMessage } from '@/components/shared/ErrorMessage'
import { DEFAULT_ALERT_THRESHOLD_INR } from '@/utils/constants'
import type { WebhookRegistration } from '@/api/types'

export function Settings() {
  const [webhooks, setWebhooks] = useState<WebhookRegistration[]>([])
  const [showAddWebhook, setShowAddWebhook] = useState(false)
  const [whUrl, setWhUrl] = useState('')
  const [whSecret, setWhSecret] = useState('')
  const [whThreshold, setWhThreshold] = useState(String(DEFAULT_ALERT_THRESHOLD_INR))
  const [whEvents, setWhEvents] = useState<string[]>(['job.completed', 'high_risk_detected'])
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    listWebhooks().then(setWebhooks).catch(() => {})
  }, [])

  const ALL_EVENTS = ['job.completed', 'job.failed', 'high_risk_detected', 'notice.deadline', 'vendor.risk_change']

  async function addWebhook() {
    if (!whUrl || !whSecret) return
    setSaving(true)
    setError(null)
    try {
      const wh = await registerWebhook(whUrl, whEvents, whSecret, parseFloat(whThreshold))
      setWebhooks(prev => [...prev, wh])
      setShowAddWebhook(false)
      setWhUrl(''); setWhSecret(''); setWhThreshold(String(DEFAULT_ALERT_THRESHOLD_INR))
    } catch (e) { setError((e as Error).message) }
    finally { setSaving(false) }
  }

  async function removeWebhook(id: string) {
    await deleteWebhook(id)
    setWebhooks(prev => prev.filter(w => w.webhook_id !== id))
  }

  return (
    <div style={{ maxWidth: '720px', display: 'flex', flexDirection: 'column', gap: '28px' }}>
      {error && <ErrorMessage message={error} dismissible />}

      {/* API Keys */}
      <section style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)' }}>
        <h2 style={{ fontSize: 'var(--text-base)', fontWeight: 600, color: 'var(--text-primary)', marginBottom: '8px' }}>API Keys</h2>
        <p style={{ fontSize: 'var(--text-sm)', color: 'var(--text-secondary)', marginBottom: '16px' }}>API keys are used to authenticate requests from your integrations. Keys are shown only once — store them securely.</p>
        <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
          <div style={{ background: 'var(--bg-secondary)', border: '1px solid var(--border-light)', borderRadius: '8px', padding: '12px 16px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <div>
              <p style={{ fontWeight: 500, fontSize: 'var(--text-sm)', color: 'var(--text-primary)' }}>Production Key</p>
              <p style={{ fontFamily: 'var(--font-mono)', fontSize: '12px', color: 'var(--text-tertiary)' }}>gst_ia_••••••••••••••••••••••••••••••••••••••••••••••••••••••••••••</p>
            </div>
            <span style={{ fontSize: '11px', background: 'var(--success-bg)', color: 'var(--success-text)', border: '1px solid var(--success-border)', borderRadius: '100px', padding: '2px 8px', fontWeight: 500 }}>Active</span>
          </div>
        </div>
        <button style={{ marginTop: '12px', padding: '8px 16px', borderRadius: '8px', border: 'none', background: 'var(--accent-primary)', color: 'white', fontSize: 'var(--text-sm)', cursor: 'pointer', fontWeight: 500 }}>
          Generate New Key
        </button>
      </section>

      {/* Webhooks */}
      <section style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '16px' }}>
          <h2 style={{ fontSize: 'var(--text-base)', fontWeight: 600, color: 'var(--text-primary)', margin: 0 }}>Webhooks</h2>
          <button onClick={() => setShowAddWebhook(v => !v)} style={{ display: 'flex', alignItems: 'center', gap: '6px', padding: '7px 14px', borderRadius: '8px', border: 'none', background: 'var(--accent-primary)', color: 'white', fontSize: 'var(--text-sm)', cursor: 'pointer', fontWeight: 500 }}>
            <Plus size={14} /> Add Webhook
          </button>
        </div>

        {showAddWebhook && (
          <div style={{ background: 'var(--bg-secondary)', border: '1px solid var(--border-light)', borderRadius: '8px', padding: '16px', marginBottom: '16px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
            <input value={whUrl} onChange={e => setWhUrl(e.target.value)} placeholder="https://yourapp.com/webhooks/gst-ia" style={{ padding: '8px 12px', border: '1px solid var(--border-medium)', borderRadius: '8px', background: 'var(--bg-elevated)', fontSize: 'var(--text-sm)', color: 'var(--text-primary)', outline: 'none' }} />
            <input value={whSecret} onChange={e => setWhSecret(e.target.value)} placeholder="Webhook secret (for HMAC signature verification)" type="password" style={{ padding: '8px 12px', border: '1px solid var(--border-medium)', borderRadius: '8px', background: 'var(--bg-elevated)', fontSize: 'var(--text-sm)', color: 'var(--text-primary)', outline: 'none' }} />
            <input value={whThreshold} onChange={e => setWhThreshold(e.target.value)} placeholder="Alert threshold INR (default 50000)" style={{ padding: '8px 12px', border: '1px solid var(--border-medium)', borderRadius: '8px', background: 'var(--bg-elevated)', fontSize: 'var(--text-sm)', fontFamily: 'var(--font-mono)', color: 'var(--text-primary)', outline: 'none', width: '200px' }} />
            <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
              {ALL_EVENTS.map(ev => (
                <label key={ev} style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: 'var(--text-xs)', color: 'var(--text-secondary)', cursor: 'pointer' }}>
                  <input type="checkbox" checked={whEvents.includes(ev)} onChange={e => setWhEvents(prev => e.target.checked ? [...prev, ev] : prev.filter(x => x !== ev))} style={{ accentColor: 'var(--accent-primary)' }} />
                  {ev}
                </label>
              ))}
            </div>
            <div style={{ display: 'flex', gap: '8px' }}>
              <button onClick={addWebhook} disabled={saving || !whUrl || !whSecret} style={{ padding: '7px 14px', borderRadius: '8px', border: 'none', background: whUrl && whSecret ? 'var(--accent-primary)' : 'var(--border-medium)', color: 'white', fontSize: 'var(--text-sm)', cursor: whUrl && whSecret ? 'pointer' : 'not-allowed', fontWeight: 500 }}>
                {saving ? 'Saving…' : 'Save Webhook'}
              </button>
              <button onClick={() => setShowAddWebhook(false)} style={{ padding: '7px 14px', borderRadius: '8px', border: '1px solid var(--border-medium)', background: 'transparent', color: 'var(--text-secondary)', fontSize: 'var(--text-sm)', cursor: 'pointer' }}>Cancel</button>
            </div>
          </div>
        )}

        {webhooks.length === 0 ? (
          <p style={{ color: 'var(--text-tertiary)', fontSize: 'var(--text-sm)' }}>No webhooks registered. Add one to receive push notifications for completed jobs and high-risk ITC alerts.</p>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
            {webhooks.map(wh => (
              <div key={wh.webhook_id} style={{ background: 'var(--bg-secondary)', border: '1px solid var(--border-light)', borderRadius: '8px', padding: '12px 16px', display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '12px' }}>
                <div>
                  <p style={{ fontFamily: 'var(--font-mono)', fontSize: '13px', color: 'var(--text-primary)', fontWeight: 500, marginBottom: '4px' }}>{wh.url}</p>
                  <p style={{ fontSize: '12px', color: 'var(--text-tertiary)' }}>{wh.events.join(', ')}</p>
                </div>
                <button onClick={() => removeWebhook(wh.webhook_id)} style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--danger-text)', flexShrink: 0 }} aria-label="Delete webhook">
                  <Trash2 size={14} />
                </button>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Alert threshold */}
      <section style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-light)', borderRadius: '10px', padding: '24px', boxShadow: 'var(--shadow-sm)' }}>
        <h2 style={{ fontSize: 'var(--text-base)', fontWeight: 600, color: 'var(--text-primary)', marginBottom: '8px' }}>Alert Threshold</h2>
        <p style={{ fontSize: 'var(--text-sm)', color: 'var(--text-secondary)', marginBottom: '16px' }}>Send a <code style={{ fontFamily: 'var(--font-mono)', fontSize: '12px', background: 'var(--bg-secondary)', padding: '1px 4px', borderRadius: '3px' }}>high_risk_detected</code> webhook when ITC at risk exceeds this amount.</p>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <span style={{ fontFamily: 'var(--font-mono)', color: 'var(--text-secondary)' }}>₹</span>
          <input defaultValue={DEFAULT_ALERT_THRESHOLD_INR} style={{ padding: '8px 12px', border: '1px solid var(--border-medium)', borderRadius: '8px', background: 'var(--bg-elevated)', fontSize: 'var(--text-sm)', fontFamily: 'var(--font-mono)', color: 'var(--text-primary)', outline: 'none', width: '160px' }} />
          <button style={{ padding: '8px 14px', borderRadius: '8px', border: 'none', background: 'var(--accent-primary)', color: 'white', fontSize: 'var(--text-sm)', cursor: 'pointer', fontWeight: 500 }}>Save</button>
        </div>
      </section>
    </div>
  )
}
