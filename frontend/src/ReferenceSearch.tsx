import { useEffect, useState } from 'react'
import { api } from './api'
import type { ReferenceData } from './api'

export default function ReferenceSearch({ onResults }: { onResults: (data: ReferenceData) => void }) {
  const [query, setQuery] = useState('')
  const [error, setError] = useState('')
  useEffect(() => {
    let cancelled = false
    const timer = setTimeout(() => {
      api<ReferenceData>(`/api/reference-data?q=${encodeURIComponent(query)}&limit=50`)
        .then((data) => { if (!cancelled) { onResults(data); setError('') } })
        .catch((cause) => { if (!cancelled) setError(cause.message) })
    }, 250)
    return () => { cancelled = true; clearTimeout(timer) }
  }, [query, onResults])
  return <div className="reference-search"><label>Find LPs or production orders<input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="e.g. BULK-LP-00001 or BULK-PROD" /></label><small>Up to 50 matching records per list. Selected records remain available.</small>{error && <p className="form-error" role="alert">{error}</p>}</div>
}
