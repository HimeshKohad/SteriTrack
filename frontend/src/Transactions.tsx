import { useEffect, useId, useState } from 'react'
import type { FormEvent } from 'react'
import { api } from './api'
import type { RefreshReporter } from './workspace'
import type { User } from './api'
import ErrorDialog from './ErrorDialog'
import TransactionMotion from './TransactionMotion'
import type { TransactionReceipt } from './TransactionMotion'

type Operation = 'MOVE_LP' | 'SPLIT_LP' | 'MERGE_LP' | 'UNPACK_LP' | 'MOVE_MLP'
type Reference = { value: string; label: string }
type Result = TransactionReceipt
type History = { total: number; items: { id: string; type: string; actor: string; at: string; reason: string; details: Record<string, string> }[] }
const operations: { value: Operation; label: string; description: string }[] = [
  { value: 'MOVE_LP', label: 'Move LP', description: 'Relocate one available, unpacked LP to an existing location.' },
  { value: 'SPLIT_LP', label: 'Split LP', description: 'Transfer part of an LP balance into a new LP. Material, batch, unit, and location remain the same.' },
  { value: 'MERGE_LP', label: 'Merge LP', description: 'Combine matching LP stock, or group an intact LP under an existing MLP.' },
  { value: 'UNPACK_LP', label: 'Unpack LP', description: 'Remove an LP from its MLP without changing its quantity or location.' },
  { value: 'MOVE_MLP', label: 'Move MLP', description: 'Move a container and every member LP together in one transaction.' },
]
const title = (value: string) => value.replaceAll('_', ' ')

function RecordInput({ label, kind, value, onChange, disabled }: { label: string; kind: 'LP' | 'MLP' | 'LOCATION'; value: string; onChange: (value: string) => void; disabled: boolean }) {
  const listId = useId()
  const [options, setOptions] = useState<Reference[]>([])
  const [error, setError] = useState('')
  useEffect(() => {
    let cancelled = false
    const timer = setTimeout(() => {
      api<Reference[]>(`/api/transactions/references?kind=${kind}&q=${encodeURIComponent(value)}`)
        .then((rows) => { if (!cancelled) { setOptions(rows); setError('') } })
        .catch((cause) => { if (!cancelled) setError(cause.message) })
    }, 200)
    return () => { cancelled = true; clearTimeout(timer) }
  }, [kind, value])
  return <label>{label}<input aria-required="true" list={listId} value={value} onChange={(event) => onChange(event.target.value)} disabled={disabled} maxLength={kind === 'LOCATION' ? 50 : 60} autoComplete="off" placeholder={`Enter an existing ${kind === 'LOCATION' ? 'location code' : kind}`} aria-describedby={error ? `${listId}-error` : undefined} /><datalist id={listId}>{options.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}</datalist>{error && <small id={`${listId}-error`} role="alert">{error}</small>}</label>
}

export default function Transactions({ user, onChanged, refreshVersion = 0, active = true, onRefreshSettled }: { user: User; onChanged: () => Promise<void>; refreshVersion?: number; active?: boolean; onRefreshSettled: RefreshReporter }) {
  const [operation, setOperation] = useState<Operation>('MOVE_LP')
  const [source, setSource] = useState('')
  const [destinationType, setDestinationType] = useState<'LP' | 'MLP'>('LP')
  const [destination, setDestination] = useState('')
  const [location, setLocation] = useState('')
  const [quantity, setQuantity] = useState('')
  const [newLP, setNewLP] = useState('')
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState<Result | null>(null)
  const [revision, setRevision] = useState(0)
  const [history, setHistory] = useState<History>({ items: [], total: 0 })
  const [search, setSearch] = useState('')
  const [offset, setOffset] = useState(0)
  const [historyError, setHistoryError] = useState('')
  const [loading, setLoading] = useState(false)
  const canWrite = ['ADMINISTRATOR', 'PRODUCTION_OPERATOR'].includes(user.role)
  useEffect(() => {
    let cancelled = false
    setLoading(true)
    const timer = setTimeout(() => {
      api<History>(`/api/transactions?q=${encodeURIComponent(search)}&offset=${offset}`)
        .then((data) => { if (!cancelled) { setHistory(data); setHistoryError(''); onRefreshSettled('transactions', refreshVersion) } })
        .catch((cause) => { if (!cancelled) { setHistoryError(cause.message); onRefreshSettled('transactions', refreshVersion, cause.message) } })
        .finally(() => { if (!cancelled) setLoading(false) })
    }, 200)
    return () => { cancelled = true; clearTimeout(timer) }
  }, [search, offset, revision, refreshVersion, onRefreshSettled])
  function choose(next: Operation) {
    setOperation(next); setSource(''); setDestination(''); setLocation(''); setQuantity(''); setNewLP(''); setReason(''); setResult(null); setError('')
  }
  async function submit(event: FormEvent) {
    event.preventDefault()
    setResult(null)
    const required = [[operation === 'MOVE_MLP' ? 'MLP' : 'Source LP', source], ['Reason', reason]]
    if (operation === 'MOVE_LP' || operation === 'MOVE_MLP') required.push(['Destination location', location])
    if (operation === 'MERGE_LP') required.push(['Destination LP or MLP', destination])
    if (operation === 'SPLIT_LP') required.push(['New LP number', newLP], ['Split quantity', quantity])
    const missing = required.filter(([, value]) => !value.trim()).map(([label]) => label)
    if (missing.length) { setError(`Enter all required fields: ${missing.join(', ')}.`); return }
    if (reason.trim().length < 5) { setError('Reason must contain at least five non-space characters.'); return }
    if (operation === 'SPLIT_LP' && (!Number.isFinite(Number(quantity)) || Number(quantity) <= 0)) { setError('Enter a positive split quantity.'); return }
    setBusy(true)
    try {
      const response = await api<Result>('/api/transactions', { method: 'POST', body: JSON.stringify({ operation,
        source_lp: operation === 'MOVE_MLP' ? '' : source.trim(), source_mlp: operation === 'MOVE_MLP' ? source.trim() : '',
        destination_type: destinationType, destination: destination.trim(), destination_location: location.trim(),
        new_lp: newLP.trim(), quantity: operation === 'SPLIT_LP' ? quantity : null, reason: reason.trim() }) })
      setResult(response); setSource(''); setDestination(''); setLocation(''); setQuantity(''); setNewLP(''); setReason('')
      setOffset(0); setRevision((current) => current + 1)
      try { await onChanged() } catch { setHistoryError('Transaction saved. Refresh the workspace to update summary counts.') }
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Transaction could not be completed') }
    finally { setBusy(false) }
  }
  return <section className="transactions-workspace">
    <div className="panel"><div className="panel-header"><div><h2>LP transactions</h2><p>Controlled warehouse operations with an inventory ledger and recorded reason.</p></div></div>
      <form className="transaction-form" onSubmit={submit} noValidate aria-busy={busy}>
        <label className="wide-label">Transaction<select value={operation} disabled={busy} onChange={(event) => choose(event.target.value as Operation)}>{operations.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}</select></label>
        <p className="wide-label inline-empty">{operations.find((item) => item.value === operation)?.description}</p>
        <RecordInput label={operation === 'MOVE_MLP' ? 'MLP' : 'Source LP'} kind={operation === 'MOVE_MLP' ? 'MLP' : 'LP'} value={source} onChange={setSource} disabled={busy || !canWrite} />
        {operation === 'MERGE_LP' && <><label>Destination type<select value={destinationType} disabled={busy || !canWrite} onChange={(event) => { setDestinationType(event.target.value as 'LP' | 'MLP'); setDestination('') }}><option value="LP">LP · combine quantities</option><option value="MLP">MLP · group intact LP</option></select></label><RecordInput key={destinationType} label={`Destination ${destinationType}`} kind={destinationType} value={destination} onChange={setDestination} disabled={busy || !canWrite} /></>}
        {(operation === 'MOVE_LP' || operation === 'MOVE_MLP') && <RecordInput label="Destination location" kind="LOCATION" value={location} onChange={setLocation} disabled={busy || !canWrite} />}
        {operation === 'SPLIT_LP' && <><label>New LP number<input aria-required="true" value={newLP} maxLength={60} placeholder="Enter a new, unique LP number" disabled={busy || !canWrite} onChange={(event) => setNewLP(event.target.value)} /></label><label>Split quantity<input aria-required="true" type="number" step="0.001" min="0.001" value={quantity} disabled={busy || !canWrite} onChange={(event) => setQuantity(event.target.value)} /></label></>}
        <label className="wide-label">Reason<textarea aria-required="true" maxLength={200} value={reason} disabled={busy || !canWrite} onChange={(event) => setReason(event.target.value)} placeholder="Explain why this transaction is required" /></label>
        <p className="wide-label inline-empty">All fields shown are required. LP merges require matching material, batch, unit, and location. In-process and quality-held stock must use Load management.</p>
        {canWrite ? <button className="button button-primary" type="submit" disabled={busy}>{busy ? 'Processing…' : 'Perform transaction'}</button> : <p className="permission-note">Transactions are read-only for your role. An Administrator or Production Operator can perform them.</p>}
      </form>
    </div>
    {active && error && <ErrorDialog key={error} message={error} onClose={() => setError('')} />}
    {result && <section className="panel transaction-result" role="status"><div className="detail-section"><h2>Transaction completed</h2><p>{title(result.type)} · {result.id}</p><TransactionMotion key={result.id} receipt={result} />{result.balances.map((lp) => <p key={lp.lp_number}><strong>{lp.lp_number}</strong> · {Number(lp.quantity).toLocaleString()} {lp.unit} · {lp.location} · {title(lp.status)}</p>)}</div></section>}
    <section className="panel"><div className="panel-header"><div><h2>Transaction history</h2><p>Actor, reason, source, and destination are retained for each operation.</p></div></div><div className="detail-section"><label className="transaction-search">Find transaction<input value={search} onChange={(event) => { setSearch(event.target.value); setOffset(0) }} placeholder="LP, MLP, location, or reason" /></label>{historyError && <p role="alert" className="form-error">{historyError}</p>}<div aria-busy={loading}>{history.items.map((item) => <article className="stock-event" key={item.id}><div><strong>{title(item.type)}</strong><small>{item.actor} · {new Date(item.at).toLocaleString()}</small></div><p>{item.details.source}{item.details.destination ? ` → ${item.details.destination}` : ''}{item.details.destination_location ? ` → ${item.details.destination_location}` : ''}{item.details.from_mlp ? ` · unpacked from ${item.details.from_mlp}` : ''}</p><p>{item.reason}</p><small>{item.id}</small></article>)}{!history.items.length && <p className="inline-empty">{loading ? 'Loading transactions…' : 'No transactions match this search.'}</p>}</div><div className="pagination inventory-pagination"><span>{history.total ? offset + 1 : 0}–{Math.min(offset + 25, history.total)} of {history.total}</span><button className="button button-quiet" disabled={!offset || loading} onClick={() => setOffset(Math.max(0, offset - 25))}>← Previous</button><button className="button button-quiet" disabled={offset + 25 >= history.total || loading} onClick={() => setOffset(offset + 25)}>Next →</button></div></div></section>
  </section>
}
