import type { ProcessOrder } from './api'

export default function ApprovalProgress({ order }: { order: ProcessOrder }) {
  const correction = order.review_status === 'CORRECTION_REQUIRED'
  const qa = ['PENDING_PRODUCTION', 'APPROVED'].includes(order.review_status) || order.status === 'RELEASED'
  const production = order.review_status === 'APPROVED' || order.status === 'RELEASED'
  const stages = [
    { label: correction ? 'Correction required' : 'Submitted', approved: !correction },
    { label: 'QA Supervisor', approved: qa },
    { label: 'Production Supervisor', approved: production },
    { label: 'Released', approved: order.status === 'RELEASED' },
  ]
  return <ol className={`approval-progress ${correction ? 'needs-correction' : ''}`} aria-label="Approval sequence">
    {stages.map((stage, index) => <li key={index} className={stage.approved ? 'is-approved' : ''}>
      <svg viewBox="0 0 24 24" width="24" height="24" fill="none" aria-hidden="true"><circle cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="1.5" />{stage.approved && <path className="approval-check" d="m7 12 3 3 7-7" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />}</svg>
      <span>{stage.label}<small>{stage.approved ? 'Complete' : correction && index === 0 ? 'Resubmit for review' : index === 2 && !qa ? 'Waiting for QA' : 'Pending'}</small></span>
    </li>)}
  </ol>
}
