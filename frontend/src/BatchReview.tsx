import type { ProcessOrder } from './api'
import ApprovalProgress from './ApprovalProgress'

const label = (value: string) => value.replaceAll('_', ' ').toLowerCase()

export default function BatchReview({ orders, onOpen }: { orders: ProcessOrder[]; onOpen: (order: ProcessOrder) => void }) {
  const candidates = orders
  const visible = orders
  return <section className="panel batch-review">
    <div className="panel-header"><div><h2>Batch review dashboard</h2><p>QA review first. Production approval releases the order.</p></div><span className="panel-kicker">{candidates.length} ON THIS PAGE</span></div>

    <div className="review-records">{visible.map((order) => <article className="review-record" key={order.id}><div><div className="eyebrow">{order.lps.length} LICENSE PLATES · REVISION {order.review_revision || 1}</div><h3>{order.order_number}</h3><ApprovalProgress order={order} /><p className="review-status">{label(order.review_status)} · {label(order.status)}</p>{order.rejection_reason && <p className="review-reason">Correction requested: {order.rejection_reason}</p>}<p>Completed {order.completed_at ? new Date(order.completed_at).toLocaleString() : '—'}</p></div><button className="button button-outline" aria-label={`Open record ${order.order_number}`} onClick={() => onOpen(order)}>Open record <span>→</span></button></article>)}{!visible.length && <div className="empty-state">{candidates.length ? 'No records match these filters.' : 'Complete a process order in Room 3 to send it for batch review.'}</div>}</div>
  </section>
}
