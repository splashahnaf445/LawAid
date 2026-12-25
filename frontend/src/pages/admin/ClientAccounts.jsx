import { useCallback, useEffect, useState } from 'react'
import { clientAction, getClient, getClients } from '../../api/admin'

const REASONS = ['Violation of platform policy', 'Failed NID / KYC verification', 'Fraud or abuse report']

export default function ClientAccounts() {
  const [filters, setFilters] = useState({ q: '', status: '', page: 1 })
  const [search, setSearch] = useState('')
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [modal, setModal] = useState(null) // { type, client }
  const [reason, setReason] = useState(REASONS[0])
  const [busy, setBusy] = useState(false)

  const load = useCallback(() => {
    getClients(filters)
      .then((d) => { setData(d); setError('') })
      .catch((e) => setError(e.message))
  }, [filters])

  useEffect(load, [load])

  async function view(client) {
    try {
      setModal({ type: 'view', client: await getClient(client.id) })
    } catch (e) {
      setError(e.message)
    }
  }

  async function run(type, client) {
    setBusy(true)
    try {
      await clientAction(client.id, type, reason)
      setModal(null)
      load()
    } catch (e) {
      setError(e.message)
      setModal(null)
    } finally {
      setBusy(false)
    }
  }

  const open = (type, client) => { setReason(REASONS[0]); setModal({ type, client }) }

  if (!data) return <main className="ad-main">{error || 'Loading…'}</main>

  const c = modal?.client

  return (
    <main className="ad-main">
      <h1>Client Accounts</h1>
      {error && <p className="ad-error" role="alert">{error}</p>}

      <div className="ad-grid">
        {[['Total clients', data.stats.total], ['Active', data.stats.active],
          ['Suspended', data.stats.suspended], ['New today', data.stats.new_today]].map(([label, value]) => (
          <div className="ad-card" key={label}><small>{label}</small><div className="ad-value">{value}</div></div>
        ))}
      </div>

      <form className="ad-filter" onSubmit={(e) => { e.preventDefault(); setFilters({ ...filters, q: search, page: 1 }) }}>
        <input placeholder="Search name, email or phone" value={search} onChange={(e) => setSearch(e.target.value)} />
        <select value={filters.status} onChange={(e) => setFilters({ ...filters, status: e.target.value, page: 1 })}>
          <option value="">All statuses</option>
          <option value="active">Active</option>
          <option value="suspended">Suspended</option>
        </select>
        <button className="ad-btn">Search</button>
      </form>

      {data.results.length === 0 && <p>No clients found.</p>}
      <div className="ad-grid">
        {data.results.map((u) => (
          <div className="ad-card" key={u.id}>
            <div className="ad-row">
              <b>{u.full_name}</b>
              <span className={u.status === 'active' ? 'ad-ok' : 'ad-bad'}>● {u.status}</span>
            </div>
            <p>{u.email}<br />{u.phone || '—'}<br /><small>{u.district || 'No district'} · NID {u.nid || '—'}</small></p>
            <div className="ad-actions">
              <button className="ad-btn" onClick={() => view(u)}>View</button>
              {u.status === 'suspended'
                ? <button className="ad-btn" disabled={busy} onClick={() => run('reinstate', u)}>Reinstate</button>
                : <button className="ad-btn danger" onClick={() => open('suspend', u)}>Suspend</button>}
              <button className="ad-btn danger" onClick={() => open('remove', u)}>Remove</button>
            </div>
          </div>
        ))}
      </div>

      <div className="ad-actions">
        <button className="ad-btn" disabled={data.page <= 1} onClick={() => setFilters({ ...filters, page: data.page - 1 })}>Previous</button>
        <span>Page {data.page} of {data.pages} ({data.count})</span>
        <button className="ad-btn" disabled={data.page >= data.pages} onClick={() => setFilters({ ...filters, page: data.page + 1 })}>Next</button>
      </div>

      {modal && (
        <div className="ad-modal" onClick={() => setModal(null)}>
          <div className="ad-card" role="dialog" aria-modal="true" onClick={(e) => e.stopPropagation()}>
            {modal.type === 'view' ? (
              <>
                <h3>{c.full_name}</h3>
                {[['Email', c.email], ['Phone', c.phone], ['Organization', c.organization], ['Address', c.address],
                  ['Joined', new Date(c.joined).toLocaleDateString()], ['Cases', c.cases],
                  ['Appointments', c.appointments], ['Total paid (৳)', c.paid],
                  ['Suspension reason', c.suspended_reason]].map(([k, v]) => (
                  <div className="ad-row" key={k}><small>{k}</small><span>{v ?? '—'}</span></div>
                ))}
                <button className="ad-btn" onClick={() => setModal(null)}>Close</button>
              </>
            ) : (
              <>
                <h3>{modal.type === 'suspend' ? 'Suspend' : 'Permanently remove'} {c.full_name}?</h3>
                <p><small>{modal.type === 'suspend'
                  ? 'The client is signed out and cannot log in until reinstated.'
                  : 'The account is closed and hidden. This cannot be undone from this page.'}</small></p>
                <select value={reason} onChange={(e) => setReason(e.target.value)}>
                  {REASONS.map((r) => <option key={r}>{r}</option>)}
                </select>
                <div className="ad-actions">
                  <button className="ad-btn danger" disabled={busy} onClick={() => run(modal.type, c)}>Confirm</button>
                  <button className="ad-btn" onClick={() => setModal(null)}>Cancel</button>
                </div>
              </>
            )}
          </div>
        </div>
      )}
    </main>
  )
}