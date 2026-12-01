import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import type { KeyboardEvent } from 'react'
import { createPortal } from 'react-dom'

type Option = { value: string; label: string }
type Placement = { left: number; width: number; maxHeight: number; top?: number; bottom?: number }

/** An editable, bounded lookup. Typed values are still validated by the server. */
export default function SearchCombobox({ label, value, onChange, options, loading = false, error = '', disabled = false, required = false, ariaRequired = false, placeholder, maxLength = 80 }: {
  label: string; value: string; onChange: (value: string) => void; options: Option[];
  loading?: boolean; error?: string; disabled?: boolean; required?: boolean; ariaRequired?: boolean; placeholder?: string; maxLength?: number
}) {
  const id = useId()
  const input = useRef<HTMLInputElement>(null)
  const wrapper = useRef<HTMLSpanElement>(null)
  const menu = useRef<HTMLDivElement>(null)
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(-1)
  const [placement, setPlacement] = useState<Placement | null>(null)
  const expanded = open && !disabled

  useLayoutEffect(() => {
    if (!expanded) return
    const position = () => {
      const element = input.current
      if (!element?.getClientRects().length) { setOpen(false); return }
      const rect = element.getBoundingClientRect()
      const viewport = window.visualViewport
      const viewTop = viewport?.offsetTop || 0
      const viewBottom = viewTop + (viewport?.height || window.innerHeight)
      const viewLeft = viewport?.offsetLeft || 0
      const viewWidth = viewport?.width || window.innerWidth
      if (rect.bottom < viewTop || rect.top > viewBottom) { setOpen(false); return }
      const below = Math.max(0, viewBottom - rect.bottom - 14)
      const above = Math.max(0, rect.top - viewTop - 14)
      const upwards = below < 180 && above > below
      const width = Math.min(rect.width, viewWidth - 16)
      setPlacement({ left: Math.max(viewLeft + 8, Math.min(rect.left, viewLeft + viewWidth - width - 8)), width,
        maxHeight: Math.min(280, upwards ? above : below),
        ...(upwards ? { bottom: window.innerHeight - rect.top + 6 } : { top: rect.bottom + 6 }) })
    }
    position()
    window.addEventListener('resize', position)
    window.addEventListener('scroll', position, true)
    window.visualViewport?.addEventListener('resize', position)
    window.visualViewport?.addEventListener('scroll', position)
    return () => {
      window.removeEventListener('resize', position)
      window.removeEventListener('scroll', position, true)
      window.visualViewport?.removeEventListener('resize', position)
      window.visualViewport?.removeEventListener('scroll', position)
    }
  }, [expanded])

  useEffect(() => {
    setActive(-1)
  }, [value, options, loading])

  useEffect(() => {
    if (!expanded) return
    const outside = (event: PointerEvent) => {
      const node = event.target as Node
      if (!wrapper.current?.contains(node) && !menu.current?.contains(node)) setOpen(false)
    }
    document.addEventListener('pointerdown', outside)
    return () => document.removeEventListener('pointerdown', outside)
  }, [expanded])

  useLayoutEffect(() => {
    const option = menu.current?.querySelectorAll<HTMLElement>('[role="option"]')[active]
    const list = option?.parentElement
    if (!option || !list) return
    const top = option.offsetTop - list.offsetTop
    if (top < list.scrollTop) list.scrollTop = top
    else if (top + option.offsetHeight > list.scrollTop + list.clientHeight) list.scrollTop = top + option.offsetHeight - list.clientHeight
  }, [active])

  const choose = (option: Option) => { onChange(option.value); setOpen(false); setActive(-1) }
  const keyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'Escape' && expanded) { event.preventDefault(); event.stopPropagation(); setOpen(false); return }
    if (event.key === 'Tab') { setOpen(false); return }
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault(); setOpen(true)
      if (!loading && !error && options.length) setActive((current) => event.key === 'ArrowDown'
        ? Math.min(current + 1, options.length - 1) : current < 0 ? options.length - 1 : Math.max(current - 1, 0))
    } else if (event.key === 'Enter' && expanded) {
      event.preventDefault()
      if (!loading && !error && active >= 0 && options[active]) choose(options[active])
      else setOpen(false)
    }
  }
  const host = wrapper.current?.closest<HTMLElement>('[role="dialog"], dialog') || document.body
  return <span ref={wrapper} className="search-combobox">
    <input ref={input} role="combobox" aria-label={label} aria-autocomplete="list" aria-haspopup="listbox"
      aria-expanded={expanded} aria-controls={expanded ? `${id}-list` : undefined}
      aria-activedescendant={expanded && active >= 0 && !loading ? `${id}-option-${active}` : undefined}
      aria-describedby={error ? `${id}-error` : undefined} aria-invalid={error ? true : undefined}
      aria-required={required || ariaRequired || undefined} required={required} disabled={disabled} value={value}
      maxLength={maxLength} placeholder={placeholder} autoComplete="off" spellCheck={false}
      onFocus={() => setOpen(true)} onClick={() => setOpen(true)} onBlur={() => setOpen(false)}
      onChange={(event) => { onChange(event.target.value); setOpen(true); setActive(-1) }} onKeyDown={keyDown} />
    <svg className="combobox-chevron" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true"><path d={expanded ? 'm7 14 5-5 5 5' : 'm7 10 5 5 5-5'} /></svg>
    {error && <small className="combobox-error" id={`${id}-error`} role="alert">{error}</small>}
    {expanded && placement && createPortal(<div ref={menu} className="combobox-menu" style={placement}>
      <div id={`${id}-list`} role="listbox" aria-label={`${label} matches`} aria-busy={loading} className="combobox-options">
        {loading || error || !options.length ? <div className="combobox-empty" role="status">{loading ? 'Searching…' : error ? 'Matches unavailable. Try typing again.' : 'No matches. Check the identifier or refine your search.'}</div>
          : options.map((option, index) => <div key={option.value} id={`${id}-option-${index}`} role="option"
            aria-selected={active === index} className={`combobox-option${active === index ? ' is-active' : ''}`}
            onPointerDown={(event) => event.preventDefault()} onClick={() => choose(option)}>
            <strong>{option.value}</strong>{option.label && <small>{option.label}</small>}
          </div>)}
      </div>
      <div className="combobox-footer">Type to search <span>↑↓ navigate · Enter select · Esc close</span></div>
    </div>, host)}
  </span>
}
