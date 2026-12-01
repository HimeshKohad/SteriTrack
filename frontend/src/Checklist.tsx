import Select from './Select'
import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { api } from './api'
import type { ProcessOrder } from './api'

type Field = { key: string; label: string; type: 'pass_fail' | 'checkbox' | 'text'; required: boolean }
type Definition = { id: string; name: string; version: number; fields: Field[] }

export default function Checklist({ order, busy, correction, onSubmit }: {
  order: ProcessOrder; busy: boolean; correction: boolean; onSubmit: (responses: Record<string, string | boolean>) => void
}) {
  const [definition, setDefinition] = useState<Definition | null>(null)
  const [values, setValues] = useState<Record<string, string | boolean>>({})
  const [error, setError] = useState('')
  useEffect(() => {
    let cancelled = false
    setDefinition(null)
    setError('')
    setValues({})
    api<Definition>(`/api/process-orders/${order.id}/checklist`).then((result) => {
      if (!cancelled) {
        setDefinition(result)
        setValues(Object.fromEntries(result.fields.map((field) => [field.key, field.type === 'checkbox' ? false : ''])))
      }
    }).catch((cause) => { if (!cancelled) setError(cause.message) })
    return () => { cancelled = true }
  }, [order.id])
  if (error) return <p className="form-error" role="alert">{error}</p>
  if (!definition) return <p className="inline-empty" role="status">Loading checklist definition…</p>
  const submit = (event: FormEvent) => { event.preventDefault(); onSubmit(values) }
  return <form className="checklist-form" onSubmit={submit}>
    <div className="wide-label eyebrow">{definition.name} · VERSION {definition.version}</div>
    {definition.fields.map((field) => <label key={field.key} className={field.type === 'checkbox' ? 'checkbox-label' : field.type === 'text' ? 'wide-label' : ''}>
      {field.type === 'checkbox' ? <><input type="checkbox" checked={values[field.key] === true} onChange={(event) => setValues({ ...values, [field.key]: event.target.checked })} required={field.required} disabled={busy} />{field.label}</> : <>{field.label}{field.required && <span className="field-required">Required</span>}{field.type === 'pass_fail' ? <Select label={field.label} value={String(values[field.key] || '')} onChange={(event) => setValues({ ...values, [field.key]: event })} required={field.required} disabled={busy}><option value="" disabled>Select a result</option><option value="PASS">Pass</option><option value="FAIL">Fail</option></Select> : <textarea value={String(values[field.key] || '')} onChange={(event) => setValues({ ...values, [field.key]: event.target.value })} minLength={2} maxLength={500} required={field.required} disabled={busy} placeholder={correction ? 'Describe the correction and checks performed.' : 'Record the inspection and count checks performed.'} />}</>}
    </label>)}
    <p className="wide-label checklist-hint">Submit records your identity and the current form version. Every check must pass before completion or resubmission for approval.</p>
    <button className={`button ${correction ? 'button-primary' : 'button-outline'}`} disabled={busy} type="submit">{busy ? 'Saving…' : correction ? 'Submit correction revision' : 'Submit checklist'} <span>→</span></button>
  </form>
}
