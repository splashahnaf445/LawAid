import { Link, NavLink, Outlet } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'
import '../styles/admin.css'

const LINKS = [
  ['Dashboard', '/admin/dashboard'],
  ['Client Accounts', '/admin/clients'],
  ['Lawyer Verification', '/admin/verification'],
  ['Appointments & Hearings', '/admin/appointments'],
  ['Payments', '/admin/payments'],
  ['Complaints', '/admin/complaints'],
  ['Reviews', '/admin/reviews'],
]

export default function AdminLayout() {
  const { user, logout } = useAuth()
  return (
    <div className="ad">
      <header className="ad-nav">
        <Link className="ad-brand" to="/admin/dashboard">⚖ LawAid</Link>
        <nav>
          {LINKS.map(([label, to]) => <NavLink key={to} to={to}>{label}</NavLink>)}
        </nav>
        <span className="ad-user">{user.full_name}</span>
        <button onClick={logout}>Log out</button>
      </header>
      <Outlet />
    </div>
  )
}