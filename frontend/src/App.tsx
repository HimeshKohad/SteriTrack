import Select from './Select'
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { api } from './api'
import type { LP, ProcessOrder, ReferenceData, User } from './api'
import ProcessMap from './ProcessMap'
import type { GroupTransfer } from './ProcessMap'
import ActionError from './ActionError'
import ApprovalProgress from './ApprovalProgress'
import { CheckIcon, useMotion } from './Motion'
import BatchReview from './BatchReview'
import InventoryExplorer from './InventoryExplorer'
import Checklist from './Checklist'
import AdminData from './AdminData'
import Transactions from './Transactions'
import ReportStatus from './ReportStatus'
import ReferenceSearch from './ReferenceSearch'
import LPSelection from './LPSelection'
import OrderHistory, { AuditTrail } from './OrderHistory'
import BrandMark from './BrandMark'
import ThemeToggle from './ThemeToggle'
import AccountMenu, { ProfileDialog, userInitials } from './AccountMenu'
import type { RefreshReporter, Workspace } from './workspace'

const DEMO_LOGINS = [
  { username: 'admin', password: 'SteriAdmin!2026', role: 'Administrator' },
  { username: 'operator', password: 'SteriOperator!2026', role: 'Production Operator' },
  { username: 'qa', password: 'SteriQA!2026', role: 'QA Supervisor' },
  { username: 'production', password: 'SteriProd!2026', role: 'Production Supervisor' },
  { username: 'qa-viewer', password: 'SteriView!2026', role: 'QA Officer · view only' },
]

const titleFor = (value: string) => value.replaceAll('_', ' ').toLowerCase().replace(/\b\w/g, (c) => c.toUpperCase())
const roomName = (code: string) => ({ ROOM_1: 'Room 1 · Precell', ROOM_2: 'Room 2 · Sterilization', ROOM_3: 'Room 3 · Postcell' }[code] || code)

const emptyRefreshVersions = () => ({ loads: 0, review: 0, inventory: 0, admin: 0, transactions: 0 })
type RefreshState = { version: number; dataPending: boolean; metricsPending: boolean; error?: string }

function App() {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [profileOpen, setProfileOpen] = useState(false)
  const [sidebarCollapsed, setSidebarCollapsed] = useState(() => {
    try {
      const saved = localStorage.getItem('steritrack-sidebar-collapsed')
      if (saved !== null) return saved === 'true'
    } catch { /* The layout works without storage. */ }
    return window.matchMedia('(max-width: 1050px)').matches
  })
  useEffect(() => {
    try { localStorage.setItem('steritrack-sidebar-collapsed', String(sidebarCollapsed)) } catch { /* Storage is optional. */ }
  }, [sidebarCollapsed])
  const [signingOut, setSigningOut] = useState(false)
  const [workspace, setWorkspace] = useState<Workspace>('loads')
  const [visited, setVisited] = useState(() => new Set<Workspace>(['loads']))
  const [refreshVersions, setRefreshVersions] = useState(emptyRefreshVersions)
  const [refreshStates, setRefreshStates] = useState<Partial<Record<Workspace, RefreshState>>>({})
  const [metrics, setMetrics] = useState<Metrics>({ active: 0, awaiting_review: 0, released: 0 })
  const [orderRequest, setOrderRequest] = useState<OrderRequest | null>(null)
  const workspaceHeading = useRef<HTMLHeadingElement>(null)
  const scrollPositions = useRef<Partial<Record<Workspace, number>>>({})

  useLayoutEffect(() => {
    if (user) {
      workspaceHeading.current?.focus({ preventScroll: true })
      window.scrollTo(0, scrollPositions.current[workspace] || 0)
    }
  }, [workspace, user?.id])

  useEffect(() => {
    let cancelled = false
    api<User>('/api/auth/me').then((current) => { if (!cancelled) setUser(current) })
      .catch(() => { if (!cancelled) setUser(null) })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [])

  const sessionGeneration = useRef(0)
  useEffect(() => {
    const expire = () => {
      sessionGeneration.current += 1
      setUser(null); setProfileOpen(false); setWorkspace('loads'); setVisited(new Set(['loads']))
      setRefreshVersions(emptyRefreshVersions()); setOrderRequest(null); setRefreshStates({})
      setMetrics({ active: 0, awaiting_review: 0, released: 0 }); scrollPositions.current = {}
      setError('Your session has expired. Please sign in again.'); setBusy(false); setSigningOut(false)
    }
    window.addEventListener('steritrack-session-expired', expire)
    return () => window.removeEventListener('steritrack-session-expired', expire)
  }, [])
  async function refreshMetrics() {
    const generation = sessionGeneration.current
    const page = await api<{ metrics: Metrics }>('/api/process-orders?limit=1')
    if (generation === sessionGeneration.current) setMetrics(page.metrics)
  }

  const settleRefresh = useCallback((target: Workspace, version: number, part: 'data' | 'metrics', failure?: string) => {
    setRefreshStates((current) => {
      const status = current[target]
      if (!status || status.version !== version || !status[part === 'data' ? 'dataPending' : 'metricsPending']) return current
      return { ...current, [target]: { ...status, [part === 'data' ? 'dataPending' : 'metricsPending']: false, error: status.error || failure } }
    })
  }, [])
  const reportRefresh: RefreshReporter = useCallback((target, version, failure) => settleRefresh(target, version, 'data', failure), [settleRefresh])

  function navigate(next: Workspace) {
    if (next === workspace) return
    scrollPositions.current[workspace] = window.scrollY
    setVisited((current) => new Set([...current, next]))
    setWorkspace(next)
  }

  function refreshWorkspace() {
    const target = workspace
    const version = refreshVersions[target] + 1
    const generation = sessionGeneration.current
    if (target === 'loads') setOrderRequest(null)
    setError('')
    scrollPositions.current[target] = 0
    window.scrollTo(0, 0)
    setRefreshStates((current) => ({ ...current, [target]: { version, dataPending: true, metricsPending: true } }))
    setRefreshVersions((current) => ({ ...current, [target]: version }))
    refreshMetrics().then(() => {
      if (generation === sessionGeneration.current) settleRefresh(target, version, 'metrics')
    }).catch((cause) => {
      if (generation === sessionGeneration.current) settleRefresh(target, version, 'metrics', cause.message)
    })
  }

  function openOrder(id: string) {
    setOrderRequest((current) => ({ id, sequence: (current?.sequence || 0) + 1 }))
    scrollPositions.current.loads = 0
    navigate('loads')
  }

  async function signIn(username: string, password: string) {
    setError(''); setBusy(true)
    try { setUser(await api<User>('/api/auth/login', { method: 'POST', body: JSON.stringify({ username, password }) })) }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Unable to sign in') }
    finally { setBusy(false) }
  }

  async function signOut() {
    if (signingOut) return
    setSigningOut(true)
    try {
      await api('/api/auth/logout', { method: 'POST' })
      sessionGeneration.current += 1
      setUser(null); setProfileOpen(false); setWorkspace('loads'); setVisited(new Set(['loads']))
      setRefreshVersions(emptyRefreshVersions()); setOrderRequest(null); setError('')
      setRefreshStates({})
      setMetrics({ active: 0, awaiting_review: 0, released: 0 }); scrollPositions.current = {}
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Unable to sign out. Please try again.') }
    finally { setSigningOut(false) }
  }

  const workspaceLabel = { loads: 'Load management', review: 'Batch review', inventory: 'Inventory explorer', admin: 'Master Data', transactions: 'Transactions' }[workspace]
  const refreshState = refreshStates[workspace]
  const refreshing = !!refreshState && (refreshState.dataPending || refreshState.metricsPending)
  if (loading) return <div className="boot-screen"><BrandMark /><span>Opening SteriTrack…</span><ThemeToggle /></div>
  if (!user) return <><LoginScreen onSignIn={signIn} busy={busy} error={error} /><ThemeToggle /></>

  return (
    <div className={`app-shell${sidebarCollapsed ? ' sidebar-collapsed' : ''}`}>
      <a className="skip-link no-print" href="#workspace-content">Skip to workspace content</a>
      <aside className="sidebar" aria-label="Workspace sidebar">
        <button className="sidebar-toggle no-print" onClick={() => setSidebarCollapsed((current) => !current)} aria-label={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'} title={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'} aria-expanded={!sidebarCollapsed} aria-controls="workspace-navigation">
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="3" /><path d="M9 4v16" />{sidebarCollapsed ? <path d="m13 9 3 3-3 3" /> : <path d="m16 9-3 3 3 3" />}</svg>
        </button>
        <div className="brand-lockup"><BrandMark /><div><strong>SteriTrack</strong><small>MANUFACTURING INTELLIGENCE</small></div></div>
        <div className="side-label">WORKSPACE</div>
        <nav id="workspace-navigation" aria-label="Workspaces">
        <button title="Load management" className={`nav-item ${workspace === 'loads' ? 'active' : ''}`} aria-current={workspace === 'loads' ? 'page' : undefined} onClick={() => navigate('loads')}><span className="nav-icon" aria-hidden="true">▦</span>Load management</button>
        <button title="Batch review" className={`nav-item ${workspace === 'review' ? 'active' : ''}`} aria-current={workspace === 'review' ? 'page' : undefined} onClick={() => navigate('review')}><span className="nav-icon" aria-hidden="true">◷</span>Batch review</button>
        <button title="Transactions" className={`nav-item ${workspace === 'transactions' ? 'active' : ''}`} aria-current={workspace === 'transactions' ? 'page' : undefined} onClick={() => navigate('transactions')}><span className="nav-icon" aria-hidden="true">⇄</span>Transactions</button>
        <button title="Inventory" className={`nav-item ${workspace === 'inventory' ? 'active' : ''}`} aria-current={workspace === 'inventory' ? 'page' : undefined} onClick={() => navigate('inventory')}><span className="nav-icon" aria-hidden="true">▤</span>Inventory</button>
        <button title="Master Data" className={`nav-item ${workspace === 'admin' ? 'active' : ''}`} aria-current={workspace === 'admin' ? 'page' : undefined} onClick={() => navigate('admin')}><span className="nav-icon" aria-hidden="true">⚙</span>Master Data</button>
        </nav>
        <div className="sidebar-bottom">
          <div className="demo-note"><span className="note-dot" />Demo environment<small>Fictional data · not for production use</small></div>
          <button className="user-menu" onClick={() => setProfileOpen(true)} aria-label={`View profile for ${user.display_name}`} title="View profile"><span className="avatar">{userInitials(user)}</span><span className="user-name"><strong>{user.display_name}</strong><small>{titleFor(user.role)}</small></span><span className="logout" aria-hidden="true">⋯</span></button>
        </div>
      </aside>

      <main className="main-area" id="workspace-content" tabIndex={-1}>
        <header className="topbar"><div className="breadcrumb">Operations <span>/</span> {workspaceLabel}</div><div className="topbar-right"><span className="environment"><i /> DEMO</span><ThemeToggle compact /><AccountMenu user={user} onProfile={() => setProfileOpen(true)} onSignOut={signOut} signingOut={signingOut} /></div></header>
        <div className="page-wrap">
          <section className="page-heading"><div><div className="eyebrow">MANUFACTURING EXECUTION</div><h1 ref={workspaceHeading} tabIndex={-1}>{workspaceLabel}</h1><p>{workspace === 'transactions' ? 'Move, split, merge, and group stock with complete inventory traceability.' : workspace === 'admin' ? 'Browse master records. Administrators can maintain them with a recorded reason.' : workspace === 'inventory' ? 'Explore stock, trace material changes, and inspect LP transaction history.' : workspace === 'loads' ? 'Track process orders, sterilization, and quality release in one view.' : 'Review completed records, track corrections, and approve quality release.'}</p></div><button className="button button-quiet" onClick={refreshWorkspace} disabled={refreshing} aria-busy={refreshing}><span aria-hidden="true">↻</span><span>{refreshing ? 'Refreshing…' : 'Refresh'}</span></button></section>
          {error && <ActionError message={error} onDismiss={() => setError('')} />}
          {refreshState && <div className={`alert ${refreshState.error ? 'alert-error' : refreshing ? 'refresh-progress' : 'alert-success'}`} role={refreshState.error ? 'alert' : 'status'}>
            {refreshState.error ? `Refresh could not finish: ${refreshState.error}` : refreshing ? `Refreshing ${workspaceLabel.toLowerCase()}…` : `${workspaceLabel} refreshed. Filters and unfinished inputs have been cleared.`}
          </div>}
          <section className="metric-row">
            <Metric label="ACTIVE PROCESS ORDERS" value={metrics.active} icon="↗" tone="blue" />
            <Metric label="AWAITING QUALITY REVIEW" value={metrics.awaiting_review} icon="◷" tone="amber" />
            <Metric label="RELEASED ORDERS" value={metrics.released} icon="✓" tone="green" />
          </section>

          {visited.has('loads') && <div hidden={workspace !== 'loads'}><OrderWorkspace key={refreshVersions.loads} onRefreshSettled={reportRefresh} user={user} workspace="loads" refreshVersion={refreshVersions.loads} orderRequest={orderRequest} onMetrics={setMetrics} openOrder={openOrder} /></div>}
          {visited.has('review') && <div hidden={workspace !== 'review'}><OrderWorkspace key={refreshVersions.review} onRefreshSettled={reportRefresh} user={user} workspace="review" refreshVersion={refreshVersions.review} onMetrics={setMetrics} openOrder={openOrder} /></div>}
          {visited.has('inventory') && <div hidden={workspace !== 'inventory'}><InventoryExplorer key={refreshVersions.inventory} onRefreshSettled={reportRefresh} refreshVersion={refreshVersions.inventory} onOrder={openOrder} /></div>}
          {visited.has('transactions') && <div hidden={workspace !== 'transactions'}><Transactions key={refreshVersions.transactions} onRefreshSettled={reportRefresh} active={workspace === 'transactions'} refreshVersion={refreshVersions.transactions} user={user} onChanged={refreshMetrics} /></div>}
          {visited.has('admin') && <div hidden={workspace !== 'admin'}><AdminData key={refreshVersions.admin} onRefreshSettled={reportRefresh} refreshVersion={refreshVersions.admin} canEdit={user.role === 'ADMINISTRATOR'} onChanged={refreshMetrics} onOrder={openOrder} /></div>}
          <footer className="page-footer"><span>STERITRACK PORTFOLIO DEMONSTRATION</span><span>Fictional workflow · No regulatory claim</span></footer>
        </div>
      </main>
      {profileOpen && <ProfileDialog user={user} onClose={() => setProfileOpen(false)} />}
    </div>
  )
}

type Metrics = { active: number; awaiting_review: number; released: number }
type OrderRequest = { id: string; sequence: number }

function OrderWorkspace({ user, workspace, refreshVersion, orderRequest, onMetrics, openOrder, onRefreshSettled }: {
  user: User; workspace: 'loads' | 'review'; refreshVersion: number; orderRequest?: OrderRequest | null;
  onMetrics: (metrics: Metrics) => void; openOrder: (id: string) => void; onRefreshSettled: RefreshReporter
}) {
  const [selected, setSelected] = useState<ProcessOrder | null>(null)
  const [offset, setOffset] = useState(0)
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [lifecycleFilter, setLifecycleFilter] = useState('')
  const [roomFilter, setRoomFilter] = useState('')
  const latestLoad = useRef(0)
  const requestedSelection = useRef<string | null>(null)
  const [total, setTotal] = useState(0)
  const [orders, setOrders] = useState<ProcessOrder[]>([])
  const [references, setReferences] = useState<ReferenceData | null>(null)
  const [selectedId, setSelectedId] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [showReport, setShowReport] = useState(false)
  const [revision, setRevision] = useState(0)
  useEffect(() => () => { latestLoad.current += 1 }, [])
  const refresh = useCallback(async (selectId?: string) => {
    const requestId = ++latestLoad.current
    const [nextOrders, nextReferences] = await Promise.all([
      api<{ items: ProcessOrder[]; total: number; metrics: Metrics }>(`/api/process-orders?limit=25&offset=${offset}&q=${encodeURIComponent(search)}&review_status=${statusFilter}&completed_only=${workspace === 'review'}&lifecycle=${lifecycleFilter}&room=${roomFilter}`),
      api<ReferenceData>('/api/reference-data'),
    ])
    if (requestId !== latestLoad.current) return
    setOrders(nextOrders.items)
    setTotal(nextOrders.total)
    onMetrics(nextOrders.metrics)
    setReferences(nextReferences)
    const explicitSelection = selectId || requestedSelection.current
    requestedSelection.current = null
    setSelectedId((current) => explicitSelection || (nextOrders.items.some((order) => order.id === current) ? current : nextOrders.items[0]?.id || ''))
  }, [offset, search, statusFilter, workspace, lifecycleFilter, roomFilter, onMetrics])

  useEffect(() => {
    let cancelled = false
    const timer = setTimeout(() => {
      refresh().then(() => { if (!cancelled) onRefreshSettled(workspace, refreshVersion) })
        .catch((cause) => { if (!cancelled) { setError(cause.message); onRefreshSettled(workspace, refreshVersion, cause.message) } })
    }, 200)
    return () => { cancelled = true; clearTimeout(timer) }
  }, [refresh, refreshVersion, revision, user.id, workspace, onRefreshSettled])

  useEffect(() => { let cancelled = false; if (!selectedId) { setSelected(null); return }
    setSelected((current) => current?.id === selectedId ? current : null)
    api<ProcessOrder>(`/api/process-orders/${selectedId}`).then((order) => { if (!cancelled) setSelected(order) }).catch((cause) => { if (!cancelled) setError(cause.message) }); return () => { cancelled = true }
  }, [selectedId, orders])


  useEffect(() => {
    if (!orderRequest) return
    requestedSelection.current = orderRequest.id
    setSelectedId(orderRequest.id)
    setSearch(''); setStatusFilter(''); setLifecycleFilter(''); setRoomFilter(''); setOffset(0); setShowReport(false)
    setRevision((value) => value + 1)
  }, [orderRequest])
  async function act(action: () => Promise<unknown>, message: string) {
    setError('')
    setNotice('')
    setBusy(true)
    try {
      const result = await action() as { id?: string } | undefined
      await refresh(result?.id || selectedId)
      setNotice(message)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Action could not be completed')
    } finally {
      setBusy(false)
    }
  }

  return <>
          {error && <ActionError message={error} onDismiss={() => setError('')} />}
          {notice && <div className="alert alert-success" role="status"><CheckIcon /><div>{notice}</div><button aria-label="Dismiss notification" onClick={() => setNotice('')}>×</button></div>}
          <div className="review-filters list-controls"><label>Find process order<input value={search} onChange={(e) => { setSearch(e.target.value); setOffset(0) }} placeholder="Search all order numbers" /></label><label>Lifecycle<Select label="Lifecycle" value={lifecycleFilter} onChange={(e) => { setLifecycleFilter(e); setOffset(0) }}><option value="">All order states</option>{(workspace === 'review' ? ['COMPLETED', 'RELEASED'] : ['ASSIGNED', 'IN_PROGRESS', 'COMPLETED', 'RELEASED']).map((state) => <option key={state} value={state}>{titleFor(state)}</option>)}</Select></label><label>Room<Select label="Room" value={roomFilter} onChange={(e) => { setRoomFilter(e); setOffset(0) }}><option value="">All rooms</option>{['ROOM_1','ROOM_2','ROOM_3'].map((room) => <option key={room} value={room}>{roomName(room)}</option>)}</Select></label><button className="button button-quiet" onClick={() => { setSearch(''); setLifecycleFilter(''); setRoomFilter(''); setStatusFilter(''); setOffset(0) }}>Clear filters</button>{workspace === 'review' && <label>Quality status<Select label="Quality status" value={statusFilter} onChange={(e) => { setStatusFilter(e); setOffset(0) }}><option value="">All statuses</option><option value="PENDING_QA">Pending QA</option><option value="PENDING_PRODUCTION">Pending Production</option><option value="CORRECTION_REQUIRED">Correction required</option><option value="APPROVED">Approved</option></Select></label>}<div className="pagination"><span>{total ? offset + 1 : 0}–{Math.min(offset + 25, total)} of {total.toLocaleString()}</span><button className="button button-quiet" disabled={offset === 0 || busy} onClick={() => setOffset(Math.max(0, offset - 25))}>← Previous</button><button className="button button-quiet" disabled={offset + 25 >= total || busy} onClick={() => setOffset(offset + 25)}>Next →</button></div></div>
          {workspace === 'review' ? <BatchReview orders={orders} onOpen={(order) => openOrder(order.id)} /> : <section className="content-grid">
            <div className="panel order-panel">
              <div className="panel-header"><div><h2>Process orders</h2><p>{orders.length} orders on this page</p></div><span className="panel-kicker">LIVE STATUS</span></div>
              <div className="order-list">
                {orders.map((order) => <button key={order.id} className={`order-row ${selectedId === order.id ? 'selected' : ''}`} aria-pressed={selectedId === order.id} onClick={() => { setSelectedId(order.id); setShowReport(false) }}>
                  <span className="row-glyph">{order.status === 'RELEASED' ? '✓' : order.status === 'COMPLETED' ? '◷' : '▣'}</span>
                  <span className="row-main"><strong>{order.order_number}</strong><small>{order.lps.length} LPs · {order.production_orders.length} production order{order.production_orders.length === 1 ? '' : 's'}</small></span>
                  <StatusPill value={order.status} /><span className="row-chevron">›</span>
                </button>)}
                {!orders.length && <div className="empty-state">{search || lifecycleFilter || roomFilter || statusFilter ? 'No process orders match these filters.' : 'No process orders yet.'}</div>}
              </div>
              {user.role === 'ADMINISTRATOR' && references && <CreateOrder references={references} busy={busy} onCreate={(payload) => act(
                () => api<ProcessOrder>('/api/process-orders', { method: 'POST', body: JSON.stringify(payload) }),
                'Assigned process order created.',
              )} />}
            </div>

            <div className="detail-column">
              {showReport && selected ? <EdhrPanel order={selected} user={user} onClose={() => setShowReport(false)} /> : selected ? <OrderDetail key={selected.id} order={selected} user={user} references={references} busy={busy} onReport={() => setShowReport(true)} act={act} /> : <div className="panel empty-detail">Choose a process order to see its details.</div>}
            </div>
          </section>}
  </>
}

function LoginScreen({ onSignIn, busy, error }: { onSignIn: (u: string, p: string) => void; busy: boolean; error: string }) {
  const [username, setUsername] = useState('operator')
  const [password, setPassword] = useState('SteriOperator!2026')
  const submit = (event: FormEvent) => { event.preventDefault(); onSignIn(username, password) }
  return <div className="login-page">
    <div className="login-left"><div className="brand-lockup"><BrandMark /><div><strong>SteriTrack</strong><small>MANUFACTURING INTELLIGENCE</small></div></div><div className="login-story"><div className="eyebrow">DIGITAL TRACEABILITY, END TO END</div><h1>From material<br />to <em>manufacturing record.</em></h1><p>A fictional MedTech execution workflow for demonstrating material traceability, operator records, and quality approvals.</p><div className="story-points"><div><b>01</b><span>Material &amp; LP traceability</span></div><div><b>02</b><span>Controlled process execution</span></div><div><b>03</b><span>Sequential quality release</span></div></div></div><div className="login-disclaimer">Portfolio demonstration only · Not validated or intended for manufacturing use</div></div>
    <div className="login-right"><div className="login-card"><div className="eyebrow">WELCOME BACK</div><h2>Sign in to SteriTrack</h2><p>Use one of the seeded demo roles to explore the workflow.</p><form onSubmit={submit}><label>Username<input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" required disabled={busy} /></label><label>Password<input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required disabled={busy} /></label>{error && <div className="form-error" role="alert">{error}</div>}<button className="button button-primary full-width" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'} <span>→</span></button></form><div className="demo-account-title">QUICK DEMO ACCOUNTS</div><div className="account-list">{DEMO_LOGINS.map((demo) => <button key={demo.username} disabled={busy} onClick={() => { setUsername(demo.username); setPassword(demo.password) }}><span className="account-dot">{demo.role[0]}</span><span><strong>{demo.role}</strong><small>{demo.username}</small></span><span className="account-use">Use</span></button>)}</div><div className="login-secure">▣ <span>Role-based access · HttpOnly session cookie</span></div></div><div className="login-foot">SteriTrack <span>·</span> Product and workflow are fictional</div></div>
  </div>
}

function Metric({ label, value, icon, tone }: { label: string; value: number; icon: string; tone: string }) {
  return <div className="metric-card"><div className={`metric-icon ${tone}`}>{icon}</div><div><div className="metric-label">{label}</div><div className="metric-value">{value.toString().padStart(2, '0')}</div></div></div>
}

function StatusPill({ value }: { value: string }) {
  const tone = value === 'RELEASED' || value === 'APPROVED' ? 'green' : value === 'COMPLETED' || value.includes('PENDING') ? 'amber' : value === 'IN_PROGRESS' ? 'blue' : 'neutral'
  return <span className={`status-pill ${tone}`}><i />{titleFor(value)}</span>
}

function CreateOrder({ references, busy, onCreate }: { references: ReferenceData; busy: boolean; onCreate: (payload: object) => void }) {
  const [matches, setMatches] = useState(references)
  const [number, setNumber] = useState('PROC-26003')
  const [poIds, setPoIds] = useState<string[]>([])
  const [lpIds, setLpIds] = useState<string[]>([])
  const toggle = (value: string, values: string[], setter: (next: string[]) => void) => setter(values.includes(value) ? values.filter((item) => item !== value) : [...values, value])
  const [options, setOptions] = useState(references)
  const receiveResults = useCallback((data: ReferenceData) => {
    setOptions((previous) => ({
      production_orders: [...new Map([...previous.production_orders, ...data.production_orders].map((item) => [item.id, item])).values()],
      lps: [...new Map([...previous.lps, ...data.lps].map((item) => [item.id, item])).values()],
    }))
    setMatches(data)
  }, [])
  const visiblePOs = options.production_orders.filter((item) => poIds.includes(item.id) || matches.production_orders.some((match) => match.id === item.id))
  const visibleLPs = options.lps.filter((item) => lpIds.includes(item.id) || matches.lps.some((match) => match.id === item.id))

  const submit = () => onCreate({ order_number: number, production_order_ids: poIds, lp_ids: lpIds })
  return <div className="create-box"><div className="create-box-title"><span>＋</span><div><strong>Create assigned order</strong><small>Links can be updated until the order starts.</small></div></div><label className="compact-label">PROCESS ORDER ID<input value={number} onChange={(e) => setNumber(e.target.value)} /></label><ReferenceSearch onResults={receiveResults} /><div className="selection-group"><span className="compact-label">PRODUCTION ORDERS</span>{visiblePOs.map((po) => <label className="check-row" key={po.id}><input type="checkbox" checked={poIds.includes(po.id)} onChange={() => toggle(po.id, poIds, setPoIds)} /><span>{po.order_number}</span><small>{titleFor(po.status)}</small></label>)}</div><div className="selection-group"><span className="compact-label">LICENSE PLATES</span>{visibleLPs.map((lp) => <LPSelection key={lp.id} lp={lp} checked={lpIds.includes(lp.id)} onToggle={() => toggle(lp.id, lpIds, setLpIds)} />)}</div><button className="button button-outline full-width" disabled={busy || !number || !poIds.length || !lpIds.length} onClick={submit}>Create assigned order <span>→</span></button></div>
}

function EditAssignments({ order, references, busy, act }: { order: ProcessOrder; references: ReferenceData; busy: boolean; act: (action: () => Promise<unknown>, message: string) => void }) {
  const initial = { production_orders: [...references.production_orders, ...order.production_orders.filter((item) => !references.production_orders.some((ref) => ref.id === item.id))], lps: [...references.lps, ...order.lps.filter((item) => !references.lps.some((ref) => ref.id === item.id)).map((lp) => ({ ...lp, material: lp.material_code, location: lp.location_code }))] }
  const [matches, setMatches] = useState<ReferenceData>(initial)
  const [poIds, setPoIds] = useState(order.production_orders.map((po) => po.id))
  const [lpIds, setLpIds] = useState(order.lps.map((lp) => lp.id))
  const toggle = (value: string, values: string[], setter: (next: string[]) => void) => setter(values.includes(value) ? values.filter((item) => item !== value) : [...values, value])
  const [options, setOptions] = useState<ReferenceData>(initial)
  const receiveResults = useCallback((data: ReferenceData) => {
    setOptions((previous) => ({
      production_orders: [...new Map([...previous.production_orders, ...data.production_orders].map((item) => [item.id, item])).values()],
      lps: [...new Map([...previous.lps, ...data.lps].map((item) => [item.id, item])).values()],
    }))
    setMatches(data)
  }, [])
  const visiblePOs = options.production_orders.filter((item) => poIds.includes(item.id) || matches.production_orders.some((match) => match.id === item.id))
  const visibleLPs = options.lps.filter((item) => lpIds.includes(item.id) || matches.lps.some((match) => match.id === item.id))

  return <div className="detail-section assignment-editor">
    <div className="section-title"><div><h3>Assigned order links</h3><p>LP links are not reserved until start; overlap is checked at start.</p></div></div>
    <ReferenceSearch onResults={receiveResults} />
    <div className="edit-link-grid">
      <div className="assignment-column">
        <h4>PRODUCTION ORDERS</h4>
        <div className="assignment-options" role="group" aria-label="Production order assignments" tabIndex={0}>
          {visiblePOs.map((po) => <label className="check-row" key={po.id}><input type="checkbox" checked={poIds.includes(po.id)} onChange={() => toggle(po.id, poIds, setPoIds)} /><span>{po.order_number}</span><small>{titleFor(po.status)}</small></label>)}
        </div>
      </div>
      <div className="assignment-column">
        <h4>LICENSE PLATES</h4>
        <div className="assignment-options" role="group" aria-label="License plate assignments" tabIndex={0}>
          {visibleLPs.map((lp) => <LPSelection key={lp.id} lp={lp} checked={lpIds.includes(lp.id)} onToggle={() => toggle(lp.id, lpIds, setLpIds)} />)}
        </div>
      </div>
    </div>
    <button className="button button-primary" disabled={busy || !poIds.length || !lpIds.length} onClick={() => act(() => api(`/api/process-orders/${order.id}/links`, { method: 'PUT', body: JSON.stringify({ production_order_ids: poIds, lp_ids: lpIds }) }), 'Order links updated.')}>Save order links</button>
  </div>
}

function OrderDetail({ order, user, references, busy, onReport, act }: { order: ProcessOrder; user: User; references: ReferenceData | null; busy: boolean; onReport: () => void; act: (action: () => Promise<unknown>, message: string) => void }) {
  const [transfer, setTransfer] = useState<GroupTransfer | null>(null)
  const [travelling, setTravelling] = useState(false)
  const { enabled: motionEnabled } = useMotion()
  const onArrived = useCallback(() => setTravelling(false), [])
  const [cycleNote, setCycleNote] = useState('Cycle exception reviewed. Retest authorized for demonstration.')
  const [reviewNote, setReviewNote] = useState('Reviewed against the submitted execution record.')
  const canOperate = user.role === 'PRODUCTION_OPERATOR'
  const canQa = user.role === 'QA_SUPERVISOR'
  const canProduction = user.role === 'PRODUCTION_SUPERVISOR'
  const correction = order.status === 'COMPLETED' && order.review_status === 'CORRECTION_REQUIRED'
  const lastCycle = order.cycle_attempts[order.cycle_attempts.length - 1]
  const pendingCycleDisposition = order.cycle_status === 'FAILED' && !lastCycle?.disposition
  const responseMap = Object.fromEntries((order.form?.responses || []).map((entry) => [entry.field_key, entry.value]))
  const formAlreadySubmitted = order.form?.status === 'SUBMITTED' && !correction && responseMap.visual_check === 'PASS' && responseMap.packaging_check === 'PASS' && responseMap.count_confirmed === 'true'

  const action = (url: string, body: object | undefined, message: string) => act(
    async () => {
      const result = await api<ProcessOrder>(url, { method: 'POST', ...(body ? { body: JSON.stringify(body) } : {}) })
      if (url.endsWith('/next-location')) {
        const rooms = ['ROOM_1', 'ROOM_2', 'ROOM_3']
        setTransfer((previous) => ({ sequence: (previous?.sequence || 0) + 1, from: rooms.indexOf(order.room_code), to: rooms.indexOf(result.room_code) }))
        setTravelling(motionEnabled)
      }
      return result
    }, message,
  )

  return <div className="panel detail-panel">
    <ProcessMap order={order} transfer={transfer} onArrived={onArrived} />
    <div className="detail-header"><div><div className="eyebrow">PROCESS ORDER</div><h2>{order.order_number}</h2><div className="detail-pills"><StatusPill value={order.status} /><span className="room-chip"><i />{roomName(order.room_code)}</span></div></div><button className="button button-quiet" onClick={onReport}>View eDHR <span>↗</span></button></div>
    <div className="progress-track"><div className={`step ${['IN_PROGRESS', 'COMPLETED', 'RELEASED'].includes(order.status) ? 'done' : 'current'}`}><b>1</b><span>Assigned</span></div><i className={['IN_PROGRESS', 'COMPLETED', 'RELEASED'].includes(order.status) ? 'filled' : ''} /><div className={`step ${['IN_PROGRESS', 'COMPLETED', 'RELEASED'].includes(order.status) ? (order.status === 'IN_PROGRESS' ? 'current' : 'done') : ''}`}><b>2</b><span>In process</span></div><i className={['COMPLETED', 'RELEASED'].includes(order.status) ? 'filled' : ''} /><div className={`step ${['COMPLETED', 'RELEASED'].includes(order.status) ? (order.status === 'COMPLETED' ? 'current' : 'done') : ''}`}><b>3</b><span>Review</span></div><i className={order.status === 'RELEASED' ? 'filled' : ''} /><div className={`step ${order.status === 'RELEASED' ? 'done' : ''}`}><b>4</b><span>Released</span></div></div>

    {['COMPLETED', 'RELEASED'].includes(order.status) && <div className="approval-section"><ApprovalProgress order={order} /></div>}
    <div className="detail-section"><div className="section-title"><div><h3>Order contents</h3><p>Associations freeze when the order starts.</p></div><span className="count-tag">{order.lps.length} LPs</span></div><div className="summary-strip"><span>Production orders</span><strong>{order.production_orders.map((po) => po.order_number).join(' · ') || '—'}</strong><span>Total quantity</span><strong>{order.lps.reduce((sum, lp) => sum + Number(lp.quantity), 0).toLocaleString()} EA</strong></div><div className="lp-table"><div className="lp-table-head"><span>LICENSE PLATE</span><span>MATERIAL / BATCH</span><span>QTY</span><span>STATUS</span></div>{order.lps.map((lp: LP) => <div className="lp-row" key={lp.id}><div><b>{lp.lp_number}</b><small>{lp.location_code.replace('_', ' ')}</small></div><div><b>{lp.material_code}</b><small>{lp.batch}</small></div><span>{Number(lp.quantity).toLocaleString()} {lp.unit}</span><StatusPill value={lp.status} /></div>)}</div></div>


    <div className="detail-section"><div className="section-title"><div><h3>Process flow</h3><p>Each transition moves every linked LP together.</p></div></div><div className="room-route">{['ROOM_1', 'ROOM_2', 'ROOM_3'].map((room, index) => <div key={room} className={`room-node ${order.room_code === room ? 'active' : index < ['ROOM_1', 'ROOM_2', 'ROOM_3'].indexOf(order.room_code) ? 'visited' : ''}`}><div className="room-marker">{index < ['ROOM_1', 'ROOM_2', 'ROOM_3'].indexOf(order.room_code) ? '✓' : `0${index + 1}`}</div><div><b>{roomName(room)}</b><small>{index === 1 ? `Cycle ${titleFor(order.cycle_status)}` : index === 2 ? 'Final inspection' : 'Pre-process'}</small></div>{index < 2 && <div className="room-connector" />}</div>)}</div>
      {correction && order.rejection_reason && <div className="alert alert-error" role="alert"><div><strong>Correction requested · review revision {order.review_revision}</strong><p>{order.rejection_reason}</p></div></div>}
      <ActionArea order={order} busy={busy || travelling} correction={correction} canOperate={canOperate} canQa={canQa} canProduction={canProduction} pendingCycleDisposition={pendingCycleDisposition} lastCycle={lastCycle} formAlreadySubmitted={formAlreadySubmitted} cycleNote={cycleNote} setCycleNote={setCycleNote} reviewNote={reviewNote} setReviewNote={setReviewNote} action={action} />
    </div>

    {order.status === 'ASSIGNED' && ['ADMINISTRATOR', 'PRODUCTION_OPERATOR'].includes(user.role) && references && <EditAssignments order={order} references={references} busy={busy} act={act} />}
    <div className="detail-section"><div className="section-title"><div><h3>Traceability</h3><p>Cycle attempts and controlled material transformations.</p></div></div>{order.cycle_attempts.length ? <div className="history-list">{order.cycle_attempts.map((cycle) => <div className="history-row" key={cycle.attempt}><span className={`history-icon ${cycle.outcome.toLowerCase()}`}>{cycle.outcome === 'PASS' ? '✓' : '!'}</span><div><b>Cycle attempt {cycle.attempt} · {cycle.outcome}</b><small>{cycle.disposition ? `QA disposition: ${cycle.disposition.comments}` : cycle.outcome === 'FAIL' ? 'Awaiting QA Supervisor disposition' : 'Simulated cycle result'}</small></div><time>{cycle.occurred_at ? new Date(cycle.occurred_at).toLocaleString() : ''}</time></div>)}</div> : <div className="inline-empty">No sterilization attempt recorded yet.</div>}{order.transformations.length > 0 && <div className="transform-banner"><span>⇄</span><div><b>Controlled material transformation</b>{order.transformations.map((item) => <small key={item.lp_id}>{item.lp_number || order.lps.find((lp) => lp.id === item.lp_id)?.lp_number || item.lp_id}: {item.from_material} → {item.to_material} · Batch {item.batch} · {Number(item.quantity).toLocaleString()} EA</small>)}</div></div>}</div>
    <OrderHistory orderId={order.id} version={order.version} />
    <div className="detail-bottom"><div><span className="quality-dot" /><strong>Quality status</strong><span>{titleFor(order.review_status)}</span></div><div className="bottom-actions"><button className="text-button" onClick={onReport}>Open eDHR record ↗</button></div></div>
  </div>
}

function ActionArea({ order, busy, correction, canOperate, canQa, canProduction, pendingCycleDisposition, lastCycle, formAlreadySubmitted, cycleNote, setCycleNote, reviewNote, setReviewNote, action }: any) {
  const actionUrl = `/api/process-orders/${order.id}`
  if (order.status === 'ASSIGNED') return <div className="action-card"><div className="action-copy"><div className="action-symbol blue">▶</div><div><b>Ready to start</b><p>Start validates non-sterile NS materials and active transformation mappings, Room 1, LP availability, production completion, and conflicts with other started orders.</p></div></div>{canOperate ? <button className="button button-primary" disabled={busy} onClick={() => action(`${actionUrl}/start`, undefined, 'Process order started. LP links are now frozen.')}>Start process order <span>→</span></button> : <span className="permission-note">Production Operator can start this order</span>}</div>
  if (order.status === 'IN_PROGRESS' && order.room_code === 'ROOM_1') return <div className="action-card"><div className="action-copy"><div className="action-symbol blue">→</div><div><b>Move group to Room 2</b><p>All linked LPs move in one transaction after the user action.</p></div></div>{canOperate ? <button className="button button-primary" disabled={busy} onClick={() => action(`${actionUrl}/next-location`, undefined, 'LP group moved to Room 2.')}>Move to next location <span>→</span></button> : <span className="permission-note">Production Operator can move this group</span>}</div>
  if (order.status === 'IN_PROGRESS' && order.room_code === 'ROOM_2') {
    if (pendingCycleDisposition) return <div className="action-card stacked"><div className="action-copy"><div className="action-symbol amber">!</div><div><b>Cycle failed · QA disposition required</b><p>The LP group is on quality hold in Room 2. A QA Supervisor must authorize a retry.</p></div></div>{canQa && <><textarea value={cycleNote} onChange={(e) => setCycleNote(e.target.value)} aria-label="QA cycle disposition"/><button className="button button-primary" disabled={busy} onClick={() => action(`${actionUrl}/cycle-disposition`, { comments: cycleNote }, 'QA authorized a new cycle attempt.')}>Authorize retry</button></>}{!canQa && <span className="permission-note">Waiting for QA Supervisor disposition</span>}</div>
    const mayRun = !lastCycle || lastCycle.outcome === 'PASS' || !!lastCycle.disposition?.retry_authorized
    if (order.cycle_status !== 'PASSED') return <div className="action-card stacked"><div className="action-copy"><div className="action-symbol blue">◉</div><div><b>{lastCycle ? 'Retry authorized' : 'Simulated sterilization'}</b><p>Choose a deterministic outcome. A failed attempt stays in the cycle history.</p></div></div>{canOperate && mayRun && <div className="button-pair"><button className="button button-outline" disabled={busy} onClick={() => action(`${actionUrl}/cycle-attempt`, { outcome: 'PASS' }, 'Simulated cycle passed. Material identities were transformed.')}>Simulate pass</button><button className="button button-danger-outline" disabled={busy} onClick={() => action(`${actionUrl}/cycle-attempt`, { outcome: 'FAIL' }, 'Cycle failed. LP group is on quality hold.')}>Simulate fail</button></div>}{!canOperate && <span className="permission-note">Production Operator runs the simulation</span>}</div>
    return <div className="action-card"><div className="action-copy"><div className="action-symbol green">✓</div><div><b>Sterilization passed</b><p>Material transformation is recorded. The group may advance.</p></div></div>{canOperate ? <button className="button button-primary" disabled={busy} onClick={() => action(`${actionUrl}/next-location`, undefined, 'LP group moved to Room 3.')}>Move to next location <span>→</span></button> : <span className="permission-note">Production Operator can move this group</span>}</div>
  }
  if (order.status === 'IN_PROGRESS' && order.room_code === 'ROOM_3') return <div className="action-card stacked"><div className="action-copy"><div className="action-symbol blue">✓</div><div><b>Room 3 quality checklist</b><p>Complete the versioned checklist before the process order can be completed.</p></div></div>{formAlreadySubmitted ? <div className="submitted-banner">Checklist submitted · {order.form?.version_name} v{order.form?.version_number}</div> : canOperate ? <Checklist order={order} busy={busy} correction={false} onSubmit={(responses) => action(`${actionUrl}/submit-checklist`, responses, 'Checklist submission saved.')} /> : <span className="permission-note">Production Operator completes the checklist</span>}{canOperate && formAlreadySubmitted && <button className="button button-primary" disabled={busy} onClick={() => action(`${actionUrl}/complete`, undefined, 'Order completed and placed on quality hold.')}>Complete process order <span>→</span></button>}</div>
  if (order.status === 'COMPLETED' && correction) return <div className="action-card stacked"><div className="action-copy"><div className="action-symbol amber">↺</div><div><b>Correction required</b><p>Submit a new checklist revision. The record returns to QA, then Production review.</p></div></div>{canOperate ? <Checklist order={order} busy={busy} correction onSubmit={(responses) => action(`${actionUrl}/submit-checklist`, responses, 'Correction revision saved. Passing checks return the record to QA review.')} /> : <span className="permission-note">Waiting for Production Operator correction</span>}</div>
  if (order.status === 'COMPLETED' && order.review_status === 'PENDING_QA') return <ReviewAction stage="QA Supervisor review" userCanAct={canQa} busy={busy} note={reviewNote} setNote={setReviewNote} approve={() => action(`${actionUrl}/review/qa`, { decision: 'APPROVE', comments: reviewNote }, 'QA approved. Production Supervisor review is next.')} reject={() => action(`${actionUrl}/review/qa`, { decision: 'REJECT', comments: reviewNote }, 'QA rejected the record. Correction is required.')} />
  if (order.status === 'COMPLETED' && order.review_status === 'PENDING_PRODUCTION') return <ReviewAction stage="Production Supervisor approval" userCanAct={canProduction} busy={busy} note={reviewNote} setNote={setReviewNote} approve={() => action(`${actionUrl}/review/production`, { decision: 'APPROVE', comments: reviewNote }, 'Production approved. Process order released.')} reject={() => action(`${actionUrl}/review/production`, { decision: 'REJECT', comments: reviewNote }, 'Production rejected the record. Correction is required.')} />
  if (order.status === 'RELEASED') return <div className="release-banner"><span>✓</span><div><b>Process order released</b><p>Both approvals are complete. LPs are available at Room 3.</p></div></div>
  return <div className="inline-empty">{order.status === 'COMPLETED' ? `Quality status: ${titleFor(order.review_status)}` : 'No action is currently available for this role.'}</div>
}

function ReviewAction({ stage, userCanAct, busy, note, setNote, approve, reject }: any) {
  return <div className="action-card stacked"><div className="action-copy"><div className="action-symbol amber">◷</div><div><b>{stage}</b><p>Decision is recorded with actor, timestamp, comments, and revision.</p></div></div>{userCanAct ? <><textarea value={note} onChange={(e) => setNote(e.target.value)} aria-label="Review comments"/><div className="button-pair"><button className="button button-primary" disabled={busy} onClick={approve}>Approve</button><button className="button button-danger-outline" disabled={busy} onClick={reject}>Reject · correction required</button></div></> : <span className="permission-note">Waiting for {stage}</span>}</div>
}

function EdhrPanel({ order, user, onClose }: { order: ProcessOrder; user: User; onClose: () => void }) {
  const [report, setReport] = useState<any>(null)
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  async function saveSnapshot() {
    setSaving(true); setError('')
    try { setReport(await api(`/api/process-orders/${order.id}/edhr/snapshot`, { method: 'POST' })) }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Unable to save snapshot') }
    finally { setSaving(false) }
  }
  useEffect(() => { api(`/api/process-orders/${order.id}/edhr`).then(setReport).catch((e) => setError(e.message)) }, [order.id])
  if (error) return <div className="panel"><button className="text-button" onClick={onClose}>← Back to order</button><p role="alert">{error}</p></div>
  if (!report) return <div className="panel report-panel" role="status">Loading eDHR…</div>
  const responses = report.form?.responses || []
  return <div className="panel report-panel"><div className="report-toolbar no-print"><button className="text-button" onClick={onClose}>← Back to order</button><button className="button button-primary" onClick={() => window.print()}>Print eDHR <span>↗</span></button></div><div className="report-brand"><BrandMark /><div><b>SteriTrack</b><small>ELECTRONIC DEVICE HISTORY RECORD · DEMO</small></div><span className="report-stamp">FICTIONAL RECORD</span></div><div className="report-title"><div className="eyebrow">PROCESS ORDER RECORD</div><h1>{report.order_number}</h1><p>{report.report_metadata?.state === 'FINAL' ? 'Saved' : 'Preview generated'} {new Date(report.report_metadata?.generated_at || Date.now()).toLocaleString()} · Fictional manufacturing record</p></div><ReportStatus metadata={report.report_metadata} integrity={report.document_integrity} orderId={order.id} canSave={['ADMINISTRATOR', 'PRODUCTION_SUPERVISOR'].includes(user.role)} saving={saving} onSave={saveSnapshot} /><div className="report-grid"><ReportField label="Process order status" value={titleFor(report.status)} /><ReportField label="Quality status" value={titleFor(report.review_status)} /><ReportField label="Current room" value={roomName(report.room_code)} /><ReportField label="Cycle state" value={titleFor(report.cycle_status)} /></div><ReportSection title="Production orders">{report.production_orders.map((po: any) => <p key={po.id}>{po.order_number} · {titleFor(po.status)} · actual {po.actual_quantity}</p>)}</ReportSection><ReportSection title="License plates & material genealogy">{report.lps.map((lp: LP) => <p key={lp.id}><b>{lp.lp_number}</b> · {lp.material_code} · Lot {lp.batch} · {lp.quantity} {lp.unit} · {titleFor(lp.status)} · Expiry {lp.expiry_date ? new Date(lp.expiry_date).toLocaleDateString() : 'not specified'}</p>)}{report.transformations.map((t: any, i: number) => <p key={i} className="report-subline">Transformation: {t.lp_number || report.lps.find((lp: LP) => lp.id === t.lp_id)?.lp_number || t.lp_id} {t.from_material} → {t.to_material} · same batch {t.batch} · {t.quantity} EA</p>)}</ReportSection><ReportSection title="Room movement history">{report.movement_history.map((m: any, i: number) => <p key={i}>{roomName(m.from)} → {roomName(m.to)} · {m.actor} · {m.at ? new Date(m.at).toLocaleString() : ''}</p>)}</ReportSection><ReportSection title="Simulated sterilization attempts">{report.cycle_attempts.map((c: any) => <div key={c.attempt}><p>Attempt {c.attempt}: <b>{c.outcome}</b> · {c.resource_code || 'Sterilizer'} · {c.actor || 'Operator'}{c.disposition ? ` · QA disposition: ${c.disposition.comments}` : ''} · {c.occurred_at ? new Date(c.occurred_at).toLocaleString() : ''}</p><p className="report-subline">Fictional parameters: {c.parameters}</p></div>)}</ReportSection><ReportSection title="Operator checklist history">{report.form_history?.length ? report.form_history.map((item: any) => <div key={item.revision}><p>{item.version_name} v{item.version_number} · response revision {item.revision} · {item.submitted_by || 'Operator'} · {item.submitted_at ? new Date(item.submitted_at).toLocaleString() : ''}</p>{item.responses.map((r: any) => <p key={r.field_key} className="report-subline">{titleFor(r.field_key)}: {r.value}</p>)}</div>) : responses.length ? responses.map((r: any) => <p key={r.field_key}>{titleFor(r.field_key)}: {r.value}</p>) : <p>No checklist submitted.</p>}</ReportSection><ReportSection title="Approvals & correction history">{report.approvals?.length ? report.approvals.map((a: any, i: number) => <p key={i}>Revision {a.revision} · {titleFor(a.stage)} · {a.decision} · {a.actor} · {a.comments} · {a.decided_at ? new Date(a.decided_at).toLocaleString() : ''}</p>) : <p>No approval decision recorded.</p>}</ReportSection><ReportSection title="Audit history"><AuditTrail events={report.audit || []} /></ReportSection><div className="report-disclaimer">This is a fictional portfolio demonstration. It is not validated, certified, or intended for manufacturing use.</div></div>
}

function ReportField({ label, value }: { label: string; value: string }) { return <div className="report-field"><small>{label}</small><b>{value}</b></div> }
function ReportSection({ title, children }: { title: string; children: ReactNode }) { return <section className="report-section"><h3>{title}</h3><div>{children}</div></section> }

export default App

