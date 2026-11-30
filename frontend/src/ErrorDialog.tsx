import { useEffect, useRef } from 'react'

export default function ErrorDialog({ message, onClose }: { message: string; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const element = dialog.current
    element?.showModal()
    return () => element?.close()
  }, [])
  return <dialog ref={dialog} className="transaction-error panel" aria-labelledby="transaction-error-title" aria-describedby="transaction-error-message" onCancel={onClose}>
    <div className="detail-section"><h2 id="transaction-error-title">Transaction needs attention</h2><p id="transaction-error-message">{message}</p><button className="button button-primary" onClick={onClose}>Return to transaction</button></div>
  </dialog>
}
