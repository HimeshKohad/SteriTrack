import Select from './Select'
import { useEffect, useState } from 'react'
import { api } from './api'
import ActionError from './ActionError'
import type { RefreshReporter } from './workspace'

type Stock = { id: string; lp_number: string; material_code: string; material_description: string; batch: string; quantity: string; unit: string; location_code: string; location_name: string; status: string; expiry_date: string | null; parent_mlp?: string | null }
type LedgerLine = { id: string; type: string; actor: string; at: string; reason: string; before_status: string; after_status: string; before_location: string; after_location: string; before_material: string; after_material: string; before_quantity: string; after_quantity: string }
type StockDetail = Stock & { ledger: LedgerLine[]; orders: { id: string; order_number: string; status: string }[] }
type StockPage = { items: Stock[]; total: number; quantities: { unit: string; quantity: string }[] }
const label = (value: string) => value.replaceAll('_', ' ').toLowerCase()

export default function InventoryExplorer({ onOrder, refreshVersion = 0, onRefreshSettled }: { onOrder: (id: string) => void; refreshVersion?: number; onRefreshSettled: RefreshReporter }) {
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState('')
  const [offset, setOffset] = useState(0)
  const [page, setPage] = useState<StockPage>({ items: [], total: 0, quantities: [] })
  const [selectedId, setSelectedId] = useState('')
  const [detail, setDetail] = useState<StockDetail | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    const timer = setTimeout(() => {
      api<StockPage>(`/api/inventory?q=${encodeURIComponent(search)}&stock_status=${status}&offset=${offset}&limit=25`)
        .then((data) => { if (!cancelled) { setPage(data); setError(''); onRefreshSettled('inventory', refreshVersion) } })
        .catch((cause) => { if (!cancelled) { setError(cause.message); onRefreshSettled('inventory', refreshVersion, cause.message) } })
        .finally(() => { if (!cancelled) setLoading(false) })
    }, 200)
    return () => { cancelled = true; clearTimeout(timer) }
  }, [search, status, offset, refreshVersion, onRefreshSettled])

  useEffect(() => {
    let cancelled = false
    setDetail(null)
    if (selectedId) api<StockDetail>(`/api/inventory/${selectedId}`)
      .then((data) => { if (!cancelled) setDetail(data) })
      .catch((cause) => { if (!cancelled) setError(cause.message) })
    return () => { cancelled = true }
  }, [selectedId, refreshVersion])

  return <section className="inventory-workspace">
    <div className="review-filters list-controls"><label>Find inventory<input value={search} onChange={(event) => { setSearch(event.target.value); setOffset(0) }} placeholder="LP, material, batch, or location" /></label><label>Stock status<Select label="Stock status" value={status} onChange={(event) => { setStatus(event); setOffset(0) }}><option value="">All statuses</option><option value="AVAILABLE">Available</option><option value="IN_PROCESS">In process</option><option value="QUALITY_HOLD">Quality hold</option><option value="DEPLETED">Depleted</option></Select></label></div>
    {error && <ActionError message={error} onDismiss={() => setError('')} />}
    <div className="inventory-summary" role="status" aria-atomic="true"><span>{page.total.toLocaleString()} matching LPs</span>{page.quantities.map((item) => <span key={item.unit}>{Number(item.quantity).toLocaleString()} {item.unit} across all matches</span>)}</div>
    <div className="panel inventory-table" aria-busy={loading}><table aria-label="Inventory license plates"><thead><tr><th>License plate</th><th>Material / batch</th><th>Location</th><th>Quantity</th><th>Stock status</th></tr></thead><tbody>{loading && !page.items.length && [0, 1, 2].map((row) => <tr key={`skeleton-${row}`} aria-hidden="true">{[0, 1, 2, 3, 4].map((cell) => <td key={cell}><span className="skeleton-line" /></td>)}</tr>)}{page.items.map((stock) => <tr key={stock.id} className={selectedId === stock.id ? 'selected-stock' : ''}><td><button className="text-button" onClick={() => setSelectedId(stock.id)}>{stock.lp_number}</button></td><td><strong>{stock.material_code}</strong><small>{stock.batch}</small></td><td><strong>{stock.location_code}</strong><small>{stock.location_name}</small></td><td>{Number(stock.quantity).toLocaleString()} {stock.unit}</td><td><span className={`status-pill ${stock.status === 'AVAILABLE' ? 'green' : stock.status === 'QUALITY_HOLD' ? 'amber' : 'blue'}`}>{label(stock.status)}</span></td></tr>)}</tbody></table>{!page.items.length && <div className="empty-state">{loading ? 'Loading inventory…' : 'No inventory matches these filters.'}</div>}</div>
    <div className="pagination inventory-pagination"><span>{page.total ? offset+1 : 0}–{Math.min(offset+25, page.total)} of {page.total.toLocaleString()}</span><button className="button button-quiet" disabled={!offset || loading} onClick={() => setOffset(Math.max(0, offset-25))}>← Previous</button><button className="button button-quiet" disabled={offset+25 >= page.total || loading} onClick={() => setOffset(offset+25)}>Next →</button></div>
    {selectedId && <section className="panel stock-detail motion-reveal"><div className="panel-header"><div><div className="eyebrow">LICENSE PLATE EXPLORER</div><h2>{detail?.lp_number || 'Loading LP…'}</h2></div><button className="button button-quiet" onClick={() => setSelectedId('')}>Close</button></div>{detail && <div className="detail-section"><p>{detail.material_description} · batch {detail.batch} · {Number(detail.quantity).toLocaleString()} {detail.unit}</p><p className="stock-expiry">Expiry: {detail.expiry_date ? new Date(detail.expiry_date).toLocaleDateString() : 'Not specified'}</p>{detail.parent_mlp && <p>Grouped under MLP: <strong>{detail.parent_mlp}</strong></p>}<h3>Linked process orders</h3><div className="stock-orders">{detail.orders.map((order) => <button key={order.id} className="button button-outline" onClick={() => onOrder(order.id)}>{order.order_number} · {label(order.status)} →</button>)}{!detail.orders.length && <p className="inline-empty">Warehouse stock — no process-order links.</p>}</div><h3>Transaction history</h3><p className="inline-empty">Up to 100 most recent recorded transactions. Quantities show the balance before and after each action.</p>{detail.ledger.map((event) => <article className="stock-event" key={event.id}><div><strong>{label(event.type)}</strong><small>{event.actor} · {new Date(event.at).toLocaleString()}</small></div><p>{event.before_quantity} → {event.after_quantity} {detail.unit} · {label(event.before_status)} → {label(event.after_status)}</p>{event.before_location !== event.after_location && <p>Location: {event.before_location} → {event.after_location}</p>}{event.before_material !== event.after_material && <p>Material: {event.before_material} → {event.after_material}</p>}<small>{event.reason}</small></article>)}{!detail.ledger.length && <p className="inline-empty">No ledger entries recorded for this LP.</p>}</div>}</section>}
  </section>
}
