import type { ProcessOrder } from './api'

export default function ProcessMap({ order }: { order: ProcessOrder }) {
  const rooms = ['ROOM_1', 'ROOM_2', 'ROOM_3']
  const current = rooms.indexOf(order.room_code)
  return (
    <section className="process-canvas" aria-label="Process order room map">
      <div className="canvas-heading"><span>PROCESS MAP</span><span>{order.lps.length} LPs · one group</span></div>
      <div className="canvas-nodes">
        {['Precell', 'Sterilization', 'Postcell'].map((name, index) => (
          <div className={`canvas-stage ${index === current ? 'is-current' : index < current ? 'is-complete' : ''}`} key={name} aria-current={index === current ? 'step' : undefined}>
            <span className="canvas-stage-number">0{index + 1}</span>
            <div className="canvas-node">
              <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true">
                {index === 1 ? <><rect x="4" y="3" width="16" height="18" rx="3"/><circle cx="12" cy="11" r="4"/><path d="M8 18h8M12 7v4l2 1"/></> : <><path d="m12 3 9 5v9l-9 5-9-5V8zM3 8l9 5 9-5M12 13v9"/></>}
              </svg>
              <div><strong>{name}</strong><small>{index === 1 ? order.cycle_status.replaceAll('_', ' ').toLowerCase() : index === current ? 'Group present' : index < current ? 'Stage complete' : 'Awaiting group'}</small></div>
              <span className="canvas-state-dot" />
            </div>
          </div>
        ))}
      </div>
      <div className="canvas-caption"><span className="canvas-pulse" />{order.status === 'RELEASED' ? 'Both approvals complete · order released' : `${order.order_number} · ${order.room_code.replace('_', ' ')} · ${order.status.replaceAll('_', ' ').toLowerCase()}`}</div>
    </section>
  )
}
