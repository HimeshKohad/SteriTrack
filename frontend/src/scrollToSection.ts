/** Scroll with a known completion point so operation playback can wait for arrival. */
export function scrollToSection(element: HTMLElement, animated: boolean, signal: AbortSignal) {
  return new Promise<void>((resolve) => {
    const start = window.scrollY
    let started: number | undefined
    let request = 0
    const finish = () => { cancelAnimationFrame(request); signal.removeEventListener('abort', finish); resolve() }
    const step = (now: number) => {
      if (signal.aborted || !element.isConnected || !element.getClientRects().length) { finish(); return }
      started ??= now
      const progress = animated ? Math.min((now - started) / 360, 1) : 1
      const destination = Math.max(0, Math.min(window.scrollY + element.getBoundingClientRect().top - 24, document.documentElement.scrollHeight - window.innerHeight))
      window.scrollTo({ top: start + (destination - start) * (1 - (1 - progress) ** 3), behavior: 'instant' })
      if (progress < 1) request = requestAnimationFrame(step)
      else finish()
    }
    if (signal.aborted) { resolve(); return }
    signal.addEventListener('abort', finish, { once: true })
    request = requestAnimationFrame(step)
  })
}
