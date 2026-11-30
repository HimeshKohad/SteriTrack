export type User = {
  id: string
  username: string
  display_name: string
  role: string
}

export type LP = {
  id: string
  lp_number: string
  material_code: string
  material_description: string
  batch: string
  expiry_date?: string | null
  quantity: string
  unit: string
  location_code: string
  status: string
}

export type ProcessOrder = {
  id: string
  order_number: string
  version: number
  status: string
  room_code: string
  review_status: string
  review_revision: number | null
  rejection_reason: string | null
  completed_at: string | null
  released_at: string | null
  cycle_status: string
  production_orders: { id: string; order_number: string; status: string; planned_quantity: string; actual_quantity: string }[]
  lps: LP[]
  form: null | { version_name: string; version_number: number; revision: number; status: string; responses: { field_key: string; value: string }[] }
  cycle_attempts: { attempt: number; outcome: string; parameters?: string; occurred_at: string | null; disposition: null | { comments: string; retry_authorized: boolean } }[]
  transformations: { lp_id: string; lp_number?: string; from_material: string; to_material: string; batch: string; quantity: string; occurred_at: string | null }[]
}

export type ReferenceData = {
  production_orders: { id: string; order_number: string; status: string }[]
  lps: { id: string; lp_number: string; material: string; status: string; location: string }[]
}

function csrfToken() {
  const entry = document.cookie.split('; ').find((part) => part.startsWith('steritrack_csrf='))
  return entry ? decodeURIComponent(entry.split('=').slice(1).join('=')) : ''
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method || 'GET').toUpperCase()
  const headers = new Headers(init.headers)
  if (init.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method) && path !== '/api/auth/login') {
    headers.set('X-CSRF-Token', csrfToken())
  }
  let response: Response
  try {
    response = await fetch(path, { ...init, method, headers, credentials: 'include' })
  } catch {
    throw new Error('Cannot reach the API. Check that the Python backend is running on port 8000.')
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    const detail = body.detail
    const extra = detail?.conflicting_orders || detail?.lps || detail?.orders || detail?.materials
    const message = typeof detail === 'string' ? detail
      : Array.isArray(detail) ? detail.map((item) => `${item.loc?.slice(1).join('.') || 'Field'}: ${item.msg}`).join('; ')
      : detail?.message ? `${detail.message}${extra?.length ? ': ' + extra.join(', ') : ''}`
      : response.status >= 500 ? 'The API is unavailable. Check the backend terminal for details.'
      : `Request failed (${response.status})`
    throw new Error(message || `Request failed (${response.status})`)
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

