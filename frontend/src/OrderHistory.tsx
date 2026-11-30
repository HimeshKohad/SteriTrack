import { useEffect, useState } from 'react'
import { api } from './api'

type Decision = { revision: number; stage: string; decision: string; actor: string; comments: string; decided_at: string | null }
type Event = { action: string; actor: string; details: string; at: string | null }
export type History = { approvals: Decision[]; audit: Event[] }
const title = (value: string) => value.replaceAll('_', ' ').toLowerCase()

export function AuditTrail({ events }: { events: Event[] }) {
  return <div className="audit-trail">{events.map((event, index) => <article className="audit-event" key={index}><span className="audit-marker" /><div><strong>{title(event.action)}</strong><p>{event.actor} · {event.at ? new Date(event.at).toLocaleString() : '—'}</p><details><summary>Event details</summary><pre>{JSON.stringify(JSON.parse(event.details), null, 2)}</pre></details></div></article>)}{!events.length && <p className="inline-empty">No recorded actions for this order.</p>}</div>
}

export default function OrderHistory({ orderId, version }: { orderId: string; version: number }) {
  const [history, setHistory] = useState<History | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    let cancelled = false
    api<History>(`/api/process-orders/${orderId}/edhr`).then((data) => { if (!cancelled) { setHistory(data); setError('') } }).catch((cause) => { if (!cancelled) setError(cause.message) })
    return () => { cancelled = true }
  }, [orderId, version])
  return <details className="order-history"><summary>Review decisions &amp; audit history <span>{history?.audit.length || 0} events</span></summary>{error ? <p className="form-error">{error}</p> : !history ? <p className="inline-empty">Loading history…</p> : <div className="history-body">{history.approvals.map((decision, index) => <article className="decision-card" key={index}><div className="eyebrow">REVISION {decision.revision} · {decision.stage.replaceAll('_', ' ')}</div><strong>{decision.decision}</strong><p>{decision.comments}</p><small>{decision.actor} · {decision.decided_at ? new Date(decision.decided_at).toLocaleString() : '—'}</small></article>)}<AuditTrail events={history.audit} /></div>}</details>
}
