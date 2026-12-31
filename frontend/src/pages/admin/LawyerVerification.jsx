import { useCallback, useEffect, useState } from 'react'
import { getVerificationQueue, getVerificationStats } from '../../api/admin'
import { approveLawyer, fetchDecryptedDocumentBlob, rejectLawyer } from '../../api/lawyers'

const REASONS = ['Documents unclear or incomplete', 'Bar Council number not found', 'Documents failed verification']
const DOC_NAMES = { nid: 'NID', bar_certificate: 'Bar certificate' }

export default function LawyerVerification() {
  const [tab, setTab] = useState('pending')
  const [stats, setStats] = useState(null)
  const [list, setList] = useState(null)
  const [error, setError] = useState('')
  const [modal, setModal] = useState(null) // { type: 'approve' | 'reject' | 'doc', ... }
  const [checks, setChecks] = useState({ nid: false, bar: false })
  const [reason, setReason] = useState(REASONS[0])
  const [busy, setBusy] = useState(false)

  const load = useCallback(() => {
    Promise.all([getVerificationStats(), getVerificationQueue(tab)])
      .then(([s, q]) => { setStats(s); setList(q.applications); setError('') })
      .catch((e) => setError(e.message))
  }, [tab])

  useEffect(load, [load])

  function close() {
    if (modal?.url) URL.revokeObjectURL(modal.url)
    setModal(null)
  }

  async function openDoc(doc) {
    try {
      const { blobUrl, contentType } = await fetchDecryptedDocumentBlob(doc.id)
      setModal({ type: 'doc', url: blobUrl, contentType, name: doc.original_filename })
    } catch (e) {
      setError(e.message)
    }
  }

  function open(type, lawyer) {
    setChecks({ nid: false, bar: false })
    setReason(REASONS[0])
    setModal({ type, lawyer })
  }

  async function decide() {
    setBusy(true)
    try {
      if (modal.type === 'approve') await approveLawyer(modal.lawyer.lawyer_id)
      else await rejectLawyer(modal.lawyer.lawyer_id, reason)
      close()
      load()
    } catch (e) {
      setError(e.message)
      close()
    } finally {
      setBusy(false)
    }
  }

  if (!stats || !list) return <main className="ad-main">{error || 'Loading…'}</main>

  const cards = [
    ['Pending review', stats.pending],
    ['Verified lawyers', stats.verified],
    ['Rejected this month', stats.rejected_this_month],
    ['Average review time', stats.avg_review_hours == null ? '—' : `${stats.avg_review_hours} hrs`],
  ]

  return (
    <main className="ad-main">
      <h1>Lawyer Verification</h1>
      {error && <p className="ad-error" role="alert">{error}</p>}

      <div className="ad-grid">
        {cards.map(([label, value]) => (
          <div className="ad-card" key={label}><small>{label}</small><div className="ad-value">{value}</div></div>
        ))}
      </div>

      <div className="ad-filter">
        {['pending', 'approved', 'rejected'].map((s) => (
          <button key={s} className={`ad-btn ${tab === s ? 'on' : ''}`} onClick={() => setTab(s)}>{s}</button>
        ))}
      </div>

      <div className="ad-card ad-scroll">
        <table className="ad-table">
          <thead>
            <tr><th>Advocate</th><th>Bar Council no.</th><th>Documents</th><th>Status</th><th>Decision</th></tr>
          </thead>
          <tbody>
            {list.map((l) => (
              <tr key={l.lawyer_id}>
                <td><b>{l.full_name}</b><br /><small>{l.bar_association} · {l.email}</small></td>
                <td>{l.bar_council_no}</td>
                <td>
                  {l.documents.map((d) => (
                    <button key={d.id} className="ad-btn" onClick={() => openDoc(d)}>
                      {DOC_NAMES[d.doc_type] || d.doc_type}
                    </button>
                  ))}
                </td>
                <td>{l.verification_status}{l.rejection_reason && <><br /><small>{l.rejection_reason}</small></>}</td>
                <td>
                  {l.verification_status !== 'approved' &&
                    <button className="ad-btn" onClick={() => open('approve', l)}>Approve</button>}
                  {l.verification_status !== 'rejected' &&
                    <button className="ad-btn danger" onClick={() => open('reject', l)}>Reject</button>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {list.length === 0 && <p>No {tab} applications.</p>}
      </div>

      {modal && (
        <div className="ad-modal" onClick={close}>
          <div className={`ad-card ${modal.type === 'doc' ? 'wide' : ''}`} role="dialog" aria-modal="true"
               onClick={(e) => e.stopPropagation()}>
            {modal.type === 'doc' && (
              <>
                <h3>{modal.name}</h3>
                {modal.contentType.startsWith('image/')
                  ? <img src={modal.url} alt={modal.name} style={{ maxWidth: '100%' }} />
                  : <iframe src={modal.url} title={modal.name} style={{ width: '100%', height: '65vh' }} />}
                <div className="ad-actions">
                  <a className="ad-btn" href={modal.url} download={modal.name}>Download</a>
                  <button className="ad-btn" onClick={close}>Close</button>
                </div>
              </>
            )}

            {modal.type === 'approve' && (
              <>
                <h3>Approve {modal.lawyer.full_name}?</h3>
                <p><label><input type="checkbox" checked={checks.nid}
                  onChange={(e) => setChecks({ ...checks, nid: e.target.checked })} /> NID matches the identity</label></p>
                <p><label><input type="checkbox" checked={checks.bar}
                  onChange={(e) => setChecks({ ...checks, bar: e.target.checked })} /> Bar certificate matches the registry</label></p>
                <div className="ad-actions">
                  <button className="ad-btn" disabled={busy || !checks.nid || !checks.bar} onClick={decide}>Approve</button>
                  <button className="ad-btn" onClick={close}>Cancel</button>
                </div>
              </>
            )}

            {modal.type === 'reject' && (
              <>
                <h3>Reject {modal.lawyer.full_name}?</h3>
                <select value={reason} onChange={(e) => setReason(e.target.value)}>
                  {REASONS.map((r) => <option key={r}>{r}</option>)}
                </select>
                <div className="ad-actions">
                  <button className="ad-btn danger" disabled={busy} onClick={decide}>Reject</button>
                  <button className="ad-btn" onClick={close}>Cancel</button>
                </div>
              </>
            )}
          </div>
        </div>
      )}
    </main>
  )
}