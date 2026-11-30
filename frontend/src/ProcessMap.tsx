import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { ProcessOrder } from './api'
import ClosedTruck from './ClosedTruck'
import { useMotion, useMotionProgress } from './Motion'
import { scrollToSection } from './scrollToSection'

export type GroupTransfer = { sequence: number; from: number; to: number }

export default function ProcessMap({ order, transfer, onArrived }: { order: ProcessOrder; transfer: GroupTransfer | null; onArrived: () => void }) {
  const rooms = ['ROOM_1', 'ROOM_2', 'ROOM_3']
  const current = rooms.indexOf(order.room_code)
  const map = useRef<HTMLElement>(null)
  const [readySequence, setReadySequence] = useState<number | null>(null)
  const { enabled } = useMotion()
  useLayoutEffect(() => {
    if (!transfer || !map.current) return
    const controller = new AbortController()
    void scrollToSection(map.current, enabled, controller.signal).then(() => {
      if (!controller.signal.aborted) setReadySequence(transfer.sequence)
    })
    return () => controller.abort()
  }, [transfer?.sequence, enabled])
  const progress = useMotionProgress(transfer?.sequence ?? null, 3200, readySequence === transfer?.sequence)
  const travelling = !!transfer && progress < 1
  const shownRoom = travelling ? transfer.from : transfer?.to ?? current
  const position = transfer ? transfer.from + (transfer.to - transfer.from) * progress : current
  useEffect(() => { if (transfer && progress === 1) onArrived() }, [transfer, progress, onArrived])
  return (
    <section ref={map} className="process-canvas" aria-label="Process order room map">
      <div className="canvas-heading"><span>PROCESS MAP</span><span>{order.lps.length} LPs · one group</span></div>
      <div className="canvas-nodes">
        {['Precell', 'Sterilization', 'Postcell'].map((name, index) => (
          <div className={`canvas-stage ${index === shownRoom ? 'is-current' : index < shownRoom ? 'is-complete' : ''} ${transfer && !travelling && index === transfer.to ? 'has-arrived' : ''}`} key={name} aria-current={index === shownRoom ? 'step' : undefined}>
            <span className="canvas-stage-number">0{index + 1}</span>
            <div className="canvas-node">
              <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true">
                {index === 1 ? <><rect x="4" y="3" width="16" height="18" rx="3"/><circle cx="12" cy="11" r="4"/><path d="M8 18h8M12 7v4l2 1"/></> : <><path d="m12 3 9 5v9l-9 5-9-5V8zM3 8l9 5 9-5M12 13v9"/></>}
              </svg>
              <div><strong>{name}</strong><small>{index === 1 && !travelling ? order.cycle_status.replaceAll('_', ' ').toLowerCase() : index === shownRoom ? 'Group present' : index < shownRoom ? 'Stage complete' : 'Awaiting group'}</small></div>
              <span className="canvas-state-dot" />
            </div>
          </div>
        ))}
      </div>
      <svg className="transfer-road" viewBox="0 0 1200 115" aria-hidden="true">
        <path d="M200 82H1000" className="transfer-road-line" />
        {[200, 600, 1000].map((x) => <circle key={x} cx={x} cy="82" r="3" fill="var(--line)" />)}
        {transfer && <path d={`M${200 + transfer.from * 400} 82H${200 + position * 400}`} className="transfer-road-progress" />}
        <g transform={`translate(${144 + position * 400} 19)`}><ClosedTruck width="112" height="73" moving={travelling} /></g>
      </svg>
      <div className="canvas-caption" role="status">{travelling ? `Recorded transfer · Room ${transfer.from + 1} to Room ${transfer.to + 1} · replaying movement` : transfer ? `Room ${transfer.to + 1} reached · all ${order.lps.length} LPs moved together` : order.status === 'RELEASED' ? 'Both approvals complete · order released' : `${order.order_number} · ${order.room_code.replace('_', ' ')} · ${order.status.replaceAll('_', ' ').toLowerCase()}`}</div>
    </section>
  )
}
