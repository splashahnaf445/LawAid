import { Navigate, Route, Routes, useNavigate } from 'react-router-dom'
import { AuthProvider, useAuth } from './auth/AuthContext'
import ProtectedRoute from './auth/ProtectedRoute'
import { ROLE_HOME } from './auth/roles'
import ClientLayout from './components/ClientLayout'
import Footer from './components/Footer.jsx'
import Navbar from './components/Navbar.jsx'
import AdminVerification from './pages/AdminVerification.jsx'
import Landing from './pages/Landing.jsx'
import Lawyers from './pages/Lawyers.jsx'
import Login from './pages/Login.jsx'
import { ComingSoon, PortalHome } from './pages/Placeholders'
import RegisterClient from './pages/RegisterClient.jsx'
import RegisterLawyer from './pages/RegisterLawyer.jsx'
import RoleSelect from './pages/RoleSelect.jsx'
import ClientDashboard from './pages/client/ClientDashboard'
import CaseDetail from './pages/client/CaseDetail'
import MyCases from './pages/client/MyCases'
import Messages from './pages/client/Messages'
import Notifications from './pages/client/Notifications'
import LawyerAppointments from './pages/lawyer/LawyerAppointments'
import LawyerAvailability from './pages/lawyer/LawyerAvailability'
import LawyerCaseDetail from './pages/lawyer/LawyerCaseDetail'
import LawyerCaseNew from './pages/lawyer/LawyerCaseNew'
import LawyerCases from './pages/lawyer/LawyerCases'
import LawyerDashboard from './pages/lawyer/LawyerDashboard'
import LawyerMessages from './pages/lawyer/LawyerMessages'
import AdminLayout from './components/AdminLayout'
import AdminDashboard from './pages/admin/AdminDashboard'
import ClientAccounts from './pages/admin/ClientAccounts'

// Saker: client portal pages that belong to later tasks
const CLIENT_PAGES = ['find-lawyers', 'appointments', 'messages', 'ai-assistant', 'payments', 'notifications']
const CLIENT_PAGES = ['find-lawyers', 'appointments', 'my-cases', 'ai-assistant', 'payments', 'notifications']

// Ahnaf's tab names -> routes
const TAB_PATHS = {
  landing: '/',
  lawyers: '/lawyers',
  'admin-verification': '/admin/verification',
  login: '/login',
  'role-select': '/register',
  'register-client': '/register/client',
  'register-lawyer': '/register/lawyer',
}

function VerificationLayout({ children }) {
  return (
    <>
      <Navbar />
      <div className="lv" style={{ display: 'flex', flexDirection: 'column' }}>
        <main style={{ flex: 1 }}>{children}</main>
        <Footer />
      </div>
    </>
  )
}

// Saker's Home (signed-in users go to their portal) showing Usama's landing page otherwise.
function Home() {
  const { user, status } = useAuth()
  if (status === 'loading') return null
  return user ? <Navigate to={ROLE_HOME[user.role]} replace /> : <Landing />
}

function AppRoutes() {
  const navigate = useNavigate()
  const { user } = useAuth()

  const onNavigate = (tab) => {
    navigate(TAB_PATHS[tab] ?? '/')
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  return (
    <Routes>
      <Route path="/" element={<Home />} />

      {/* Usama (SYS-18): registration */}
      <Route path="/register" element={<RoleSelect />} />
      <Route path="/register/client" element={<RegisterClient />} />
      <Route path="/register/lawyer" element={<RegisterLawyer />} />

      {/* One login page for every role; old addresses redirect to it */}
      <Route path="/login" element={<Login />} />
      {['/role-access', '/client/login', '/lawyer/login', '/admin/login'].map((path) => (
        <Route key={path} path={path} element={<Navigate to="/login" replace />} />
      ))}
      <Route path="/forgot-password" element={<ComingSoon title="Forgot password" />} />

      {/* Lawyer directory and admin verification queue */}
      <Route path="/lawyers" element={<VerificationLayout><Lawyers onNavigate={onNavigate} /></VerificationLayout>} />
      <Route
        path="/admin/verification"
        element={(
          <VerificationLayout>
            <AdminVerification currentUser={user} onNavigate={onNavigate} />
          </VerificationLayout>
        )}
      />

      {/* Saker (SYS-19): protected areas */}
      <Route element={<ProtectedRoute roles={['client']} />}>
        <Route element={<ClientLayout />}>
          <Route path="/client/dashboard" element={<ClientDashboard />} />
          <Route path="/client/my-cases" element={<MyCases />} />
          <Route path="/client/my-cases/:id" element={<CaseDetail />} />
          <Route path="/client/messages" element={<Messages />} />
          {CLIENT_PAGES.map((p) => p === 'notifications' ? <Route key={p} path={`/client/${p}`} element={<Notifications />} /> : <Route key={p} path={`/client/${p}`} element={<ComingSoon title={p} />} />)}
        </Route>
      </Route>
      <Route element={<ProtectedRoute roles={['lawyer']} />}>
        <Route path="/lawyer/dashboard" element={<LawyerDashboard />} />
        <Route path="/lawyer/appointments" element={<LawyerAppointments />} />
        <Route path="/lawyer/availability" element={<LawyerAvailability />} />
        <Route path="/lawyer/cases" element={<LawyerCases />} />
        <Route path="/lawyer/cases/new" element={<LawyerCaseNew />} />
        <Route path="/lawyer/cases/:id" element={<LawyerCaseDetail />} />
        <Route path="/lawyer/messages" element={<LawyerMessages />} />
      </Route>
      <Route element={<ProtectedRoute roles={['admin']} />}>
        <Route element={<AdminLayout />}>
          <Route path="/admin/dashboard" element={<AdminDashboard />} />
          {['appointments', 'payments', 'complaints', 'reviews'].map((p) => (
            <Route key={p} path={`/admin/${p}`} element={<ComingSoon title={p} />} />
          ))}
        </Route>
                  <Route path="/admin/clients" element={<ClientAccounts />} />
          {['appointments', 'payments', 'complaints', 'reviews'].map((p) => (
            <Route key={p} path={`/admin/${p}`} element={<ComingSoon title={p} />} />
          ))}
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}

export default function App() {
  return (
    <AuthProvider>
      <AppRoutes />
    </AuthProvider>
  )
}
