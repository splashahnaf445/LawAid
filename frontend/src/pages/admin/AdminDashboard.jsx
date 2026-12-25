import { useEffect, useState } from 'react'
import { getDashboard } from '../../api/admin'
import { useAuth } from '../../auth/AuthContext'

const taka = (n) => `৳ ${Number(n).toLocaleString('en-IN')}`

export default function AdminDashboard() {
  const { user } = useAuth()
  const [data, setData] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    getDashboard().then(setData).catch((e) => setError(e.message))
  }, [])

  if (error) return <main className="ad-main" role="alert">Could not load the dashboard: {error}</main>
  if (!data) return <main className="ad-main">Loading…</main>

  const { stats, monthly, top_lawyers, domains, finance } = data
  const max = Math.max(1, ...monthly.flatMap((m) => [m.cases, m.consultations]))
  const cards = [
    ['Registered clients', stats.total_clients],
    ['Verified lawyers', stats.verified_lawyers],
    ['Pending verifications', stats.pending_verifications],
    ["Today's consultations", stats.todays_consultations],
    ['Platform revenue', taka(stats.platform_revenue_bdt)],
    ['Held in escrow', taka(stats.escrow_held_bdt)],
    ['Open complaints', stats.open_reports],
    ['Suspended accounts', stats.suspended_accounts],
  ]

  return (
    <main className="ad-main">
      <h1>Welcome back, {user.full_name}</h1>

      <div className="ad-grid">
        {cards.map(([label, value]) => (
          <div className="ad-card" key={label}>
            <small>{label}</small>
            <div className="ad-value">{value}</div>
          </div>
        ))}
      </div>

      <div className="ad-card">
        <h3>Cases (gold) and consultations (green), last 6 months</h3>
        <div className="ad-chart">
          {monthly.map((m) => (
            <div className="ad-col" key={m.month}>
              <div className="ad-bars">
                <i title={`${m.cases} cases`} style={{ height: `${(m.cases / max) * 100}%` }} />
                <i title={`${m.consultations} consultations`} style={{ height: `${(m.consultations / max) * 100}%` }} />
              </div>
              <small>{m.month}</small>
            </div>
          ))}
        </div>
      </div>

      <div className="ad-grid" style={{ marginTop: 16 }}>
        <div className="ad-card">
          <h3>Top verified lawyers</h3>
          {top_lawyers.map((l) => (
            <div className="ad-row" key={l.lawyer_id}>
              <span>{l.full_name}<br /><small>{l.bar_council_no} · {l.practice_areas.join(', ')}</small></span>
              <span>★ {l.avg_rating}<br /><small>{l.review_count} reviews</small></span>
            </div>
          ))}
        </div>
        <div className="ad-card">
          <h3>Cases by area</h3>
          {domains.map((d) => <div className="ad-row" key={d.name}><span>{d.name}</span><b>{d.total}</b></div>)}
        </div>
        <div className="ad-card">
          <h3>Payments</h3>
          <div className="ad-row"><span>Total received</span><b>{taka(finance.gross)}</b></div>
          <div className="ad-row"><span>Lawyer share</span><b>{taka(finance.lawyer_share)}</b></div>
          <div className="ad-row"><span>Platform fee</span><b>{taka(finance.platform_fee)}</b></div>
        </div>
      </div>
    </main>
  )
}