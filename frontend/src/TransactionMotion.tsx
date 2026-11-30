import { useLayoutEffect, useRef, useState } from 'react'
import ClosedTruck from './ClosedTruck'
import { CheckIcon, useMotion, useMotionProgress } from './Motion'
import { scrollToSection } from './scrollToSection'

export type TransactionReceipt = { id: string; type: string; details: Record<string, string>; balances: { lp_number: string; quantity: string; unit: string; location: string; status: string }[] }

export default function TransactionMotion({ receipt }: { receipt: TransactionReceipt }) {
  const moving = ['LP_MOVE', 'MLP_MOVE'].includes(receipt.type)
  const visualization = useRef<HTMLDivElement>(null)
  const [readyId, setReadyId] = useState('')
  const { enabled } = useMotion()
  useLayoutEffect(() => {
    if (!visualization.current) return
    const controller = new AbortController()
    const target = visualization.current.closest<HTMLElement>('.transaction-result') || visualization.current
    void scrollToSection(target, enabled, controller.signal).then(() => {
      if (!controller.signal.aborted) setReadyId(receipt.id)
    })
    return () => controller.abort()
  }, [receipt.id, enabled])
  const progress = useMotionProgress(receipt.id, moving ? 3200 : 1000, readyId === receipt.id)
  const split = receipt.type === 'LP_SPLIT'
  const grouping = receipt.type === 'MLP_PACK'
  const unpack = receipt.type === 'MLP_UNPACK'
  const source = receipt.balances.find((lp) => lp.lp_number === receipt.details.source)
  const destination = receipt.balances.find((lp) => lp.lp_number === receipt.details.destination)
  const format = (value: string) => Number(value).toLocaleString(undefined, { maximumFractionDigits: 3 })
  const sourceLabel = moving ? receipt.details.source : source?.lp_number || receipt.details.source
  const destinationLabel = moving ? receipt.details.destination_location : unpack ? 'Unpacked inventory' : receipt.details.destination
  return <div ref={visualization} className="transaction-motion" aria-label="Recorded transaction visualization">
    <div className="motion-receipt-label"><CheckIcon /><span>Transaction recorded{progress < 1 ? ' · replaying transfer' : ' · complete'}</span></div>
    <div className="transaction-motion-grid">
      <div className="motion-stock"><strong>{sourceLabel}</strong><small>{source ? `${format(source.quantity)} ${source.unit}${split || receipt.type === 'LP_MERGE' ? ' remaining' : ' · balance unchanged'}` : `${receipt.balances.length} LPs · one group`}</small></div>
      <svg className="transaction-route" viewBox="0 0 240 120" aria-hidden="true">
        <path d={split ? 'M20 60H80Q110 60 130 30H220M80 60Q110 60 130 90H220' : 'M20 60H220'} stroke="var(--line)" strokeWidth="2" fill="none" />
        {moving ? <g transform={`translate(${10 + progress * 130} 9)`}><ClosedTruck width="100" height="65" moving={progress < 1} /></g> : <>
          {[0, 1, 2].map((index) => <rect key={index} x={20 + Math.max(0, Math.min(1, progress * 1.4 - index * .15)) * 190} y={split ? 26 : 48} width="14" height="14" rx="3" fill="var(--blue)" opacity={progress === 1 ? .3 : 1 - index * .2} />)}
          {split && <rect x={20 + progress * 190} y="82" width="14" height="14" rx="3" fill="var(--green)" />}
        </>}
      </svg>
      <div className={`motion-stock ${grouping ? 'motion-container' : ''}`}><strong>{destinationLabel}</strong>
        {grouping ? <div className="motion-contained-lp" style={{ transform: `translateX(${(1 - progress) * -12}px)`, opacity: .3 + progress * .7 }}>{sourceLabel}<small>Intact LP · {source && `${format(source.quantity)} ${source.unit}`}</small></div>
          : <small>{destination ? `${format(destination.quantity)} ${destination.unit} after transaction` : moving ? 'Destination confirmed' : 'LP identity preserved'}</small>}
      </div>
    </div>
    <p className="inline-empty">{grouping || unpack ? 'Container membership changed; LP quantities are unchanged.' : moving ? receipt.type === 'MLP_MOVE' ? 'Location updated; all member LPs moved together.' : 'Location updated; LP identity and quantity are unchanged.' : `${format(receipt.details.quantity || '0')} ${source?.unit || destination?.unit || ''} transferred · quantity conserved.`}</p>
  </div>
}
