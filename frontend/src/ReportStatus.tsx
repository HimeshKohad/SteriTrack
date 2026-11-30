type Metadata = { state: 'DRAFT' | 'RELEASED_UNSAVED' | 'FINAL'; generated_at: string; report_number: string | null; version: number; created_by: string | null; source?: string }

export default function ReportStatus({ metadata, integrity, orderId, canSave, saving, onSave }: {
  metadata: Metadata; integrity?: { sha256: string; valid: boolean }; orderId: string; canSave: boolean; saving: boolean; onSave: () => void
}) {
  return <section className={`report-status ${metadata.state === 'FINAL' ? 'final' : 'draft'}`}>
    <div><div className="eyebrow">{metadata.state === 'FINAL' ? 'SAVED FINAL RECORD' : metadata.state === 'DRAFT' ? 'DRAFT · LIVE PREVIEW' : 'RELEASED · SNAPSHOT NOT SAVED'}</div>
      <p>{metadata.state === 'FINAL' ? `${metadata.report_number} · Version ${metadata.version} · Saved by ${metadata.created_by}` : metadata.state === 'DRAFT' ? 'This preview reflects the current workflow. A final record is saved when both approvals release the order.' : 'This order was released before snapshots were available or was seeded as demo data. Save its current record once to preserve it.'}</p>
      {metadata.source === 'saved_after_release' && <p className="report-capture-note">Captured after release from the records available at the saved timestamp.</p>}
    </div>
    {metadata.state === 'RELEASED_UNSAVED' && canSave && <button className="button button-outline no-print" disabled={saving} onClick={onSave}>{saving ? 'Saving…' : 'Save final snapshot'}</button>}
    {metadata.state === 'FINAL' && integrity?.valid && <a className="button button-outline no-print" href={`/api/process-orders/${orderId}/edhr/download`} download>Download record JSON ↗</a>}
    {metadata.state === 'FINAL' && integrity?.valid && <a className="button button-primary no-print" href={`/api/process-orders/${orderId}/edhr/pdf`} download>Download PDF ↗</a>}
    {integrity && <details className="report-integrity"><summary>{integrity.valid ? 'Stored record integrity verified' : 'Record integrity check failed'}</summary><p>SHA-256 of the stored JSON download</p><code>{integrity.sha256}</code></details>}
  </section>
}
