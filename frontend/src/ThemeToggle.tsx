import { useEffect, useRef, useState } from 'react'

type Theme = 'light' | 'dark'

function initialTheme(): Theme {
  try {
    const saved = localStorage.getItem('steritrack-theme')
    if (saved === 'light' || saved === 'dark') return saved
  } catch { /* Storage may be unavailable in private browser contexts. */ }
  return 'dark'
}

export default function ThemeToggle({ compact = false }: { compact?: boolean }) {
  const [theme, setTheme] = useState<Theme>(initialTheme)
  const previous = useRef(theme)

  useEffect(() => {
    const root = document.documentElement
    if (previous.current !== theme) root.classList.add('theme-changing')
    previous.current = theme
    root.dataset.theme = theme
    const timer = setTimeout(() => root.classList.remove('theme-changing'), 200)
    try { localStorage.setItem('steritrack-theme', theme) } catch { /* Keep the toggle usable. */ }
    return () => { clearTimeout(timer); root.classList.remove('theme-changing') }
  }, [theme])

  return (
    <button
      className={`theme-toggle no-print${compact ? ' theme-toggle-header' : ''}`}
      title={`Switch to ${theme === 'dark' ? 'light' : 'dark'} mode`}
      aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} mode`}
      aria-pressed={theme === 'dark'}
      onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
    >
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
        {theme === 'dark' ? <><circle cx="12" cy="12" r="4" /><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5" /></> : <path d="M20.5 14A8.5 8.5 0 0 1 10 3.5 8.5 8.5 0 1 0 20.5 14Z" />}
      </svg>
      {!compact && <span>{theme === 'dark' ? 'Light mode' : 'Dark mode'}</span>}
    </button>
  )
}
