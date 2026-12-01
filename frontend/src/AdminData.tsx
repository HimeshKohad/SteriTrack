import Select from './Select'
import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { api } from './api'
import { CheckIcon } from './Motion'
import ActionError from './ActionError'
import SearchCombobox from './SearchCombobox'
import type { RefreshReporter } from './workspace'

type Row = { id: string; active: boolean; version?: number; [key: string]: string | number | boolean | null | undefined }
type Field = { key: string; label: string; type?: string; lookup?: string; options?: string[] }
const RESOURCES: Record<string, { label: string; fields: Field[] }> = {
  materials: { label: 'Materials', fields: [{ key: 'code', label: 'Material code' }, { key: 'description', label: 'Description' }] },
  batches: { label: 'Batches', fields: [{ key: 'lot_code', label: 'Lot code' }, { key: 'expiry_date', label: 'Expiry date', type: 'datetime-local' }] },
  locations: { label: 'Warehouse locations', fields: [{ key: 'code', label: 'Location code' }, { key: 'name', label: 'Location name' }] },
  'production-orders': { label: 'Production orders', fields: [{ key: 'order_number', label: 'Order number' }, { key: 'planned_quantity', label: 'Planned quantity', type: 'number' }, { key: 'actual_quantity', label: 'Actual quantity', type: 'number' }, { key: 'status', label: 'Status', options: ['PLANNED', 'IN_PROGRESS', 'COMPLETED'] }] },
  'process-orders': { label: 'Process orders', fields: [{ key: 'order_number', label: 'Order number' }] },
  mlps: { label: 'Master license plates', fields: [{ key: 'mlp_number', label: 'MLP number' }, { key: 'location_code', label: 'Location code', lookup: 'locations' }] },
  lps: { label: 'License plates', fields: [{ key: 'lp_number', label: 'LP number' }, { key: 'material_code', label: 'Material code', lookup: 'materials' }, { key: 'lot_code', label: 'Batch / lot code', lookup: 'batches' }, { key: 'location_code', label: 'Location code', lookup: 'locations' }, { key: 'quantity', label: 'Quantity', type: 'number' }, { key: 'unit', label: 'Unit', options: ['EA'] }] },
  'material-mappings': { label: 'Material transformations', fields: [{ key: 'from_material', label: 'Non-sterile material', lookup: 'materials' }, { key: 'to_material', label: 'Sterilized material', lookup: 'materials' }] },
}
const nameOf = (row: Row) => String(row.mlp_number || row.lp_number || row.code || row.lot_code || row.order_number || `${row.from_material} → ${row.to_material}`)
const label = (value: string) => value.replaceAll('_', ' ').toLowerCase()
type Edit = { action: 'create' | 'edit' | 'archive' | 'restore' | 'adjust'; row?: Row }

function Lookup({ field, value, onChange }: { field: Field; value: string; onChange: (value: string) => void }) {
  const [rows, setRows] = useState<Row[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  useEffect(() => {
    let cancelled = false
    setLoading(true)
    const timer = setTimeout(() => {
      api<{ items: Row[] }>(`/api/admin/${field.lookup}?q=${encodeURIComponent(value)}&limit=50`)
        .then((data) => { if (!cancelled) { setRows(data.items); setError('') } })
        .catch((cause) => { if (!cancelled) { setRows([]); setError(cause.message) } })
        .finally(() => { if (!cancelled) setLoading(false) })
    }, 200)
    return () => { cancelled = true; clearTimeout(timer) }
  }, [value, field.lookup])
  return <SearchCombobox label={field.label} value={value} onChange={onChange} required options={rows.map((row) => ({ value: String(row.code || row.lot_code), label: String(row.description || row.name || '') }))} loading={loading} error={error} placeholder="Type to search existing records" />
}

export default function AdminData({ onChanged, onOrder, canEdit, refreshVersion = 0, onRefreshSettled }: { canEdit: boolean; onChanged: () => Promise<void>; onOrder: (id: string) => void; refreshVersion?: number; onRefreshSettled: RefreshReporter }) {
  const [resource, setResource] = useState('materials')
  const [search, setSearch] = useState('')
  const [archived, setArchived] = useState(false)
  const [offset, setOffset] = useState(0)
  const [page, setPage] = useState<{ items: Row[]; total: number }>({ items: [], total: 0 })
  const [revision, setRevision] = useState(0)
  const [edit, setEdit] = useState<Edit | null>(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [savedRecord, setSavedRecord] = useState('')
  const [loading, setLoading] = useState(false)
  const [historyId, setHistoryId] = useState('')
  const [history, setHistory] = useState<{ id: string; action: string; actor: string; at: string; details: Record<string, unknown> }[]>([])
  const [historyError, setHistoryError] = useState('')
  useEffect(() => {
    let cancelled = false; setHistory([]); setHistoryError('')
    if (historyId) api<typeof history>(`/api/admin/${resource}/${historyId}/history`).then((data) => { if (!cancelled) setHistory(data) }).catch((cause) => { if (!cancelled) setHistoryError(cause.message) })
    return () => { cancelled = true }
  }, [historyId, resource, revision, refreshVersion])
  const config = RESOURCES[resource]
  useEffect(() => {
    let cancelled = false
    setLoading(true)
    const timer = setTimeout(() => {
      api<{ items: Row[]; total: number }>(`/api/admin/${resource}?q=${encodeURIComponent(search)}&offset=${offset}&include_archived=${archived}`)
        .then((data) => { if (!cancelled) { setPage(data); setError(''); onRefreshSettled('admin', refreshVersion) } }).catch((cause) => { if (!cancelled) { setError(cause.message); onRefreshSettled('admin', refreshVersion, cause.message) } })
        .finally(() => { if (!cancelled) setLoading(false) })
    }, 200)
    return () => { cancelled = true; clearTimeout(timer) }
  }, [resource, search, offset, archived, revision, refreshVersion, onRefreshSettled])
  return <section className="admin-workspace">
    <nav className="admin-tabs" aria-label="Master data resources">{Object.entries(RESOURCES).map(([key, item]) => <button aria-pressed={resource === key} className={`button ${resource === key ? 'button-primary' : 'button-quiet'}`} key={key} onClick={() => { setResource(key); setHistoryId(''); setOffset(0); setSearch(''); setNotice(''); setError(''); setEdit(null) }}>{item.label}</button>)}</nav>
    <div className="review-filters list-controls"><label>Search {config.label.toLowerCase()}<input value={search} onChange={(event) => { setSearch(event.target.value); setOffset(0) }} placeholder="Search identifiers or descriptions" /></label><label className="admin-checkbox"><input type="checkbox" checked={archived} onChange={(event) => { setArchived(event.target.checked); setOffset(0) }} />Include archived records</label>{canEdit && <button className="button button-primary" onClick={() => setEdit({ action: 'create' })}>＋ Add record</button>}</div>
    {error && <ActionError message={error} onDismiss={() => setError('')} />}{notice && <div className="alert alert-success" role="status"><CheckIcon />{notice}</div>}
    <div className="panel admin-records" aria-busy={loading}><div className="panel-header"><div><h2>{config.label}</h2><p>{page.total.toLocaleString()} records · changes require a reason and are audited</p></div></div>{page.items.map((row) => <article className="admin-record" key={row.id}>{savedRecord === row.id && <span className="saved-record-flash" key={revision} aria-hidden="true" />}<div><strong>{nameOf(row)}</strong><p>{String(row.description || row.name || row.status || (row.active ? 'Active' : 'Archived'))}{['lps', 'mlps'].includes(resource) && ` · ${row.quantity} ${row.unit} · ${row.location_code}`}{resource === 'mlps' && ` · ${row.member_count} LPs`}</p>{resource === 'mlps' && <details><summary>Member LPs</summary>{((row.members || []) as unknown as { lp_number: string; quantity: string; unit: string }[]).map((member) => <p key={member.lp_number}>{member.lp_number} · {member.quantity} {member.unit}</p>)}</details>}{!row.active && <span className="status-pill amber">Archived</span>}</div><div className="admin-actions"><button className="button button-quiet" onClick={() => setHistoryId(historyId === row.id ? '' : row.id)}>History</button>{canEdit && (row.active ? <>{resource === 'lps' ? <button className="button button-outline" onClick={() => setEdit({ action: 'adjust', row })}>Adjust stock</button> : !['material-mappings', 'process-orders'].includes(resource) && <button className="button button-outline" onClick={() => setEdit({ action: 'edit', row })}>Edit</button>}{resource === 'process-orders' && <button className="button button-outline" onClick={() => onOrder(row.id)}>Open / assign LPs →</button>}<button className="button button-danger-outline" onClick={() => setEdit({ action: 'archive', row })}>Remove / archive</button></> : <button className="button button-outline" onClick={() => setEdit({ action: 'restore', row })}>Restore</button>)}</div>{historyId === row.id && <div className="admin-history">{historyError && <p className="form-error">{historyError}</p>}{history.map((event) => <div className="stock-event" key={event.id}><div><strong>{label(event.action)}</strong><small>{event.actor} · {new Date(event.at).toLocaleString()}</small></div><p>Reason: {String(event.details.reason || 'Workflow action')}</p><details><summary>Before / after details</summary><pre>{JSON.stringify(event.details, null, 2)}</pre></details></div>)}{!history.length && !historyError && <p className="inline-empty">No recorded admin history loaded for this record.</p>}</div>}</article>)}{!page.items.length && <div className="empty-state">{loading ? 'Loading records…' : 'No matching records.'}</div>}</div>
    <div className="pagination inventory-pagination"><span>{page.total ? offset+1 : 0}–{Math.min(offset+25, page.total)} of {page.total.toLocaleString()}</span><button className="button button-quiet" disabled={!offset || loading} onClick={() => setOffset(Math.max(0, offset-25))}>← Previous</button><button className="button button-quiet" disabled={offset+25 >= page.total || loading} onClick={() => setOffset(offset+25)}>Next →</button></div>
    <p className="inline-empty">Remove archives the record and preserves its references and history. Started process orders and their manufacturing records are protected. LP adjustments use a ledger transaction.</p>
    {edit && <Editor key={`${resource}/${edit.action}/${edit.row?.id || 'new'}`} resource={resource} config={config} edit={edit} onClose={() => setEdit(null)} onSaved={async (id) => { setSavedRecord(id || ''); setEdit(null); setRevision((value) => value+1); setNotice('Change saved with audit history.'); await onChanged() }} />}
  </section>
}

function Editor({ resource, config, edit, onClose, onSaved }: { resource: string; config: { label: string; fields: Field[] }; edit: Edit; onClose: () => void; onSaved: (id?: string) => Promise<void> }) {
  const dialog = useRef<HTMLElement>(null)
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null
    const oldOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    const focusable = () => Array.from(dialog.current?.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled), select:not(:disabled):not([aria-hidden="true"]), textarea:not(:disabled)') || [])
    const initial = dialog.current?.querySelector<HTMLElement>('input:not(:disabled), button[role="combobox"]:not(:disabled), select:not(:disabled):not([aria-hidden="true"]), textarea:not(:disabled)') || focusable()[0]
    initial?.focus()
    const trap = (event: KeyboardEvent) => {
      if (event.key !== 'Tab') return
      const targets = focusable()
      const first = targets[0], last = targets[targets.length-1]
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus() }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus() }
    }
    document.addEventListener('keydown', trap)
    return () => { document.removeEventListener('keydown', trap); document.body.style.overflow = oldOverflow; previous?.focus() }
  }, [])
  const fields: Field[] = edit.action === 'adjust' ? [{ key: 'quantity', label: 'New quantity', type: 'number' }, { key: 'location_code', label: 'New location', lookup: 'locations' }] : config.fields
  const [values, setValues] = useState<Record<string, string>>(() => Object.fromEntries(fields.map((field) => {
    let initial = edit.row?.[field.key]
    if (initial && field.type === 'datetime-local') initial = String(initial).slice(0,16)
    return [field.key, String(initial ?? field.options?.[0] ?? '')]
  })))
  const [reason, setReason] = useState('')
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  useEffect(() => {
    const listener = (event: KeyboardEvent) => { if (event.key === 'Escape' && !saving) onClose() }
    document.addEventListener('keydown', listener)
    return () => document.removeEventListener('keydown', listener)
  }, [saving, onClose])
  async function save(event: FormEvent) {
    event.preventDefault(); setError(''); setSaving(true)
    try {
      const cleaned = { ...values } as Record<string, string | null>
      if ('expiry_date' in cleaned) cleaned.expiry_date = cleaned.expiry_date ? new Date(String(cleaned.expiry_date)).toISOString() : null
      const base = `/api/admin/${resource}${edit.row ? '/' + edit.row.id : ''}`
      const url = ['archive', 'restore', 'adjust'].includes(edit.action) ? `${base}/${edit.action}` : base
      const body = edit.action === 'adjust' ? { ...cleaned, expected_version: edit.row?.version, reason } : { values: cleaned, reason }
      const saved = await api<{ id?: string }>(url, { method: edit.action === 'edit' ? 'PUT' : 'POST', body: JSON.stringify(body) })
      await onSaved(saved.id || edit.row?.id)
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Unable to save') } finally { setSaving(false) }
  }
  const editing = ['create', 'edit', 'adjust'].includes(edit.action)
  return <div className="admin-modal-backdrop"><section ref={dialog} className="panel admin-modal" role="dialog" aria-modal="true" aria-labelledby="admin-editor-title"><div className="panel-header"><div><div className="eyebrow">MASTER DATA · {config.label}</div><h2 id="admin-editor-title">{label(edit.action)} {edit.row ? nameOf(edit.row) : 'record'}</h2></div><button className="button button-quiet" disabled={saving} onClick={onClose} aria-label="Close editor">×</button></div><form className="admin-form" onSubmit={save}>{editing ? fields.map((field) => <label key={field.key}>{field.label}{field.lookup ? <Lookup field={field} value={values[field.key]} onChange={(value) => setValues({ ...values, [field.key]: value })} /> : field.options ? <Select label={field.label} value={values[field.key]} onChange={(event) => setValues({ ...values, [field.key]: event })}>{field.options.map((value) => <option key={value} value={value}>{label(value)}</option>)}</Select> : <input disabled={edit.action === 'edit' && ['code', 'order_number', 'lot_code', 'mlp_number'].includes(field.key)} type={field.type || 'text'} step={field.type === 'number' ? '0.001' : undefined} min={field.type === 'number' ? '0' : undefined} value={values[field.key]} required={field.key !== 'expiry_date'} onChange={(event) => setValues({ ...values, [field.key]: event.target.value })} />}</label>) : <p>{edit.action === 'archive' ? 'This removes the record from active use while retaining its history. Referenced stock and started manufacturing records are protected.' : 'This restores the record for active use.'}</p>}{resource === 'process-orders' && edit.action === 'create' && <p className="inline-empty">The order starts in Assigned status. Open it in Load management to link production orders and LPs.</p>}<label>Reason<textarea required minLength={5} maxLength={200} value={reason} onChange={(event) => setReason(event.target.value)} placeholder="Explain why this change is needed" /></label>{error && <p className="form-error" role="alert">{error}</p>}<div className="button-pair"><button className="button button-primary" disabled={saving || reason.trim().length < 5}>{saving ? 'Saving…' : 'Confirm change'}</button><button className="button button-quiet" type="button" disabled={saving} onClick={onClose}>Cancel</button></div></form></section></div>
}
