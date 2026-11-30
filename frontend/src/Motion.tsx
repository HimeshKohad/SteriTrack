import { createContext, useContext, useEffect, useState } from 'react'
import type { ReactNode } from 'react'

const MotionContext = createContext<{ enabled: boolean; toggle: () => void } | null>(null)

export function MotionProvider({ children }: { children: ReactNode }) {
  const [enabled, setEnabled] = useState(() => {
    try {
      const saved = localStorage.getItem('steritrack-motion')
      if (saved === 'full' || saved === 'reduced') return saved === 'full'
    } catch { /* The preference works without storage. */ }
    return !window.matchMedia('(prefers-reduced-motion: reduce)').matches
  })
  useEffect(() => {
    document.documentElement.dataset.motion = enabled ? 'full' : 'reduced'
    try { localStorage.setItem('steritrack-motion', enabled ? 'full' : 'reduced') } catch { /* Storage is optional. */ }
  }, [enabled])
  return <MotionContext.Provider value={{ enabled, toggle: () => setEnabled((current) => !current) }}>{children}</MotionContext.Provider>
}

export function useMotion() {
  const motion = useContext(MotionContext)
  if (!motion) throw new Error('MotionProvider is required')
  return motion
}

export function useMotionProgress(event: string | number | null, duration: number, ready = true) {
  const { enabled } = useMotion()
  const [frame, setFrame] = useState<{ event: typeof event; value: number }>({ event: null, value: 1 })
  useEffect(() => {
    if (event === null || !enabled || !ready) return
    let request = 0
    let started: number | undefined
    const step = (now: number) => {
      started ??= now
      const value = Math.min((now - started) / duration, 1)
      setFrame({ event, value })
      if (value < 1) request = requestAnimationFrame(step)
    }
    request = requestAnimationFrame(step)
    return () => cancelAnimationFrame(request)
  }, [event, duration, enabled, ready])
  return !enabled || event === null ? 1 : !ready ? 0 : frame.event === event ? frame.value : 0
}

export function CheckIcon() {
  return <svg className="motion-check" viewBox="0 0 24 24" width="22" height="22" fill="none" aria-hidden="true"><circle cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="1.5" /><path d="m7 12 3 3 7-7" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" /></svg>
}
