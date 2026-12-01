import type { ReferenceData } from './api'

export default function LPSelection({ lp, checked, onToggle }: { lp: ReferenceData['lps'][number]; checked: boolean; onToggle: () => void }) {
  return <label className="check-row lp-choice"><input type="checkbox" checked={checked} onChange={onToggle} />
    <span><strong>{lp.lp_number}</strong><small>{lp.material} · {lp.location} · {lp.status.replaceAll('_', ' ').toLowerCase()}</small>
      {lp.start_eligible === true ? <small className="lp-ready">LP ready for start</small> : lp.start_blockers?.map((reason) => <small className="lp-blocker" key={reason}>{reason}</small>)}
    </span>
  </label>
}
