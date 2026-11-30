import { useLayoutEffect, useRef } from 'react'
import { useMotion } from './Motion'
import { scrollToSection } from './scrollToSection'

export default function ActionError({ message, onDismiss }: { message: string; onDismiss?: () => void }) {
  const banner = useRef<HTMLDivElement>(null)
  const { enabled } = useMotion()
  useLayoutEffect(() => {
    const controller = new AbortController()
    const element = banner.current
    if (element?.getClientRects().length) {
      element.focus({ preventScroll: true })
      void scrollToSection(element, enabled, controller.signal)
    }
    return () => controller.abort()
  }, [message, enabled])
  return <div ref={banner} className="alert alert-error action-error" role="alert" tabIndex={-1}><span aria-hidden="true">!</span><div><strong>Action needs attention</strong><p>{message}</p></div>{onDismiss && <button aria-label="Dismiss error" onClick={onDismiss}>×</button>}</div>
}
