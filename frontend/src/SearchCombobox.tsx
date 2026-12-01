import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import type { KeyboardEvent } from 'react'
import { createPortal } from 'react-dom'

type Option = { value: string; label: string; disabled?: boolean }
type Placement = { left: number; width: number; maxHeight: number; top?: number; bottom?: number }

/** Bounded Joined menu for editable lookups and fixed choices. Typed identifiers are validated by the server. */
export default function SearchCombobox({ label, value, onChange, options, loading = false, error = '', disabled = false, required = false, ariaRequired = false, placeholder, maxLength = 80, selectOnly = false }: {
  label: string; value: string; onChange: (value: string) => void; options: Option[];
  loading?: boolean; error?: string; disabled?: boolean; required?: boolean; ariaRequired?: boolean; placeholder?: string; maxLength?: number; selectOnly?: boolean
}) {
  const id = useId()
  const input = useRef<HTMLInputElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  const wrapper = useRef<HTMLSpanElement>(null)
  const menu = useRef<HTMLDivElement>(null)
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(-1)
  const [placement, setPlacement] = useState<Placement | null>(null)
  const expanded = open && !disabled

  useLayoutEffect(() => {
    if (!expanded) return
    const position = () => {
      const element = selectOnly ? trigger.current : input.current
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
        ...(upwards ? { bottom: window.innerHeight - rect.top } : { top: rect.bottom }) })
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
  }, [expanded, selectOnly])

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

  const choose = (option: Option) => { if (option.disabled) return; onChange(option.value); setOpen(false); setActive(-1) }
  const typeahead = useRef({ text: '', time: 0 })
  const keyDown = (event: KeyboardEvent<HTMLInputElement | HTMLButtonElement>) => {
    if (event.key === 'Escape' && expanded) { event.preventDefault(); event.stopPropagation(); setOpen(false); return }
    if (event.key === 'Tab') { setOpen(false); return }
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault(); setOpen(true)
      if (!loading && !error && options.length) setActive((current) => {
        const step = event.key === 'ArrowDown' ? 1 : -1
        let next = current < 0 ? (step > 0 ? 0 : options.length - 1) : current + step
        while (next >= 0 && next < options.length && options[next].disabled) next += step
        return next >= 0 && next < options.length ? next : current
      })
    } else if (selectOnly && (event.key === 'Home' || event.key === 'End')) {
      event.preventDefault(); setOpen(true)
      const indices = options.flatMap((option, index) => option.disabled ? [] : [index])
      setActive(event.key === 'Home' ? indices[0] ?? -1 : indices.at(-1) ?? -1)
    } else if ((event.key === 'Enter' || (selectOnly && event.key === ' ')) && expanded) {
      event.preventDefault()
      if (!loading && !error && active >= 0 && options[active]) choose(options[active])
      else setOpen(false)
    } else if (selectOnly && event.key.length === 1 && !event.ctrlKey && !event.metaKey && !event.altKey && event.key !== ' ') {
      event.preventDefault()
      const now = Date.now()
      typeahead.current = { text: (now - typeahead.current.time < 500 ? typeahead.current.text : '') + event.key.toLowerCase(), time: now }
      const match = options.findIndex((option) => !option.disabled && option.label.toLowerCase().startsWith(typeahead.current.text))
      if (match >= 0) { setOpen(true); setActive(match) }
    }
  }
  const host = wrapper.current?.closest<HTMLElement>('[role="dialog"], dialog') || document.body
  const direction = placement?.bottom !== undefined ? 'up' : 'down'
  return <span ref={wrapper} className={`search-combobox${expanded && placement ? ` is-open opens-${direction}` : ''}`}>
    {selectOnly ? <>
      <button ref={trigger} type="button" className="select-trigger" role="combobox" aria-label={label}
        aria-haspopup="listbox" aria-autocomplete="none" aria-expanded={expanded} aria-controls={expanded ? `${id}-list` : undefined}
        aria-activedescendant={expanded && active >= 0 ? `${id}-option-${active}` : undefined}
        aria-required={required || undefined} disabled={disabled} onClick={() => { setOpen(!expanded); setActive(options.findIndex((option) => option.value === value)) }}
        onBlur={() => setOpen(false)} onKeyDown={keyDown}>
        {options.find((option) => option.value === value)?.label || placeholder || 'Select an option'}
      </button>
      <select className="select-validation" tabIndex={-1} aria-hidden="true" value={value} required={required} disabled={disabled}
        onChange={(event) => onChange(event.target.value)} onInvalid={(event) => { event.preventDefault(); trigger.current?.focus(); setOpen(true) }}>
        {options.map((option) => <option key={option.value} value={option.value} disabled={option.disabled}>{option.label}</option>)}
      </select>
    </> : <input ref={input} role="combobox" aria-label={label} aria-autocomplete="list" aria-haspopup="listbox"
      aria-expanded={expanded} aria-controls={expanded ? `${id}-list` : undefined}
      aria-activedescendant={expanded && active >= 0 && !loading ? `${id}-option-${active}` : undefined}
      aria-describedby={error ? `${id}-error` : undefined} aria-invalid={error ? true : undefined}
      aria-required={required || ariaRequired || undefined} required={required} disabled={disabled} value={value}
      maxLength={maxLength} placeholder={placeholder} autoComplete="off" spellCheck={false}
      onFocus={() => setOpen(true)} onClick={() => setOpen(true)} onBlur={() => setOpen(false)}
      onChange={(event) => { onChange(event.target.value); setOpen(true); setActive(-1) }} onKeyDown={keyDown} />}
    <svg className="combobox-chevron" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true"><path d={expanded ? 'm7 14 5-5 5 5' : 'm7 10 5 5 5-5'} /></svg>
    {error && <small className="combobox-error" id={`${id}-error`} role="alert">{error}</small>}
    {expanded && placement && createPortal(<div ref={menu} className={`combobox-menu joined-${direction}${selectOnly ? ' select-menu' : ''}`} style={placement}>
      <div id={`${id}-list`} role="listbox" aria-label={`${label} matches`} aria-busy={loading} className="combobox-options">
        {loading || error || !options.length ? <div className="combobox-empty" role="status">{loading ? 'Searching…' : error ? 'Matches unavailable. Try typing again.' : 'No matches. Check the identifier or refine your search.'}</div>
          : options.map((option, index) => <div key={option.value} id={`${id}-option-${index}`} role="option"
            aria-selected={selectOnly ? value === option.value : active === index} aria-disabled={option.disabled || undefined} className={`combobox-option${active === index ? ' is-active' : ''}${selectOnly && value === option.value ? ' is-selected' : ''}`}
            onPointerDown={(event) => event.preventDefault()} onClick={() => choose(option)}>
            {selectOnly ? <><span>{option.label}</span>{value === option.value && <span aria-hidden="true">✓</span>}</> : <><strong>{option.value}</strong>{option.label && <small>{option.label}</small>}</>}
          </div>)}
      </div>
      {!selectOnly && <div className="combobox-footer">Type to search <span>↑↓ navigate · Enter select · Esc close</span></div>}
    </div>, host)}
  </span>
}
