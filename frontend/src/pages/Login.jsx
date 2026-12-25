import { useState } from 'react'
import { Link, Navigate, useLocation } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'
import { ROLE_HOME } from '../auth/roles'
import AuthShell from '../components/AuthShell.jsx'
import FormField from '../components/FormField.jsx'
import { validateEmail } from '../utils/validators'

export default function Login() {
  const { login, user, status, sessionExpired } = useAuth()
  const location = useLocation()
  const [values, setValues] = useState({ email: '', password: '' })
  const [errors, setErrors] = useState({})
  const [general, setGeneral] = useState('')
  const [submitting, setSubmitting] = useState(false)

  if (status === 'loading') return null
  if (user) {
    const from = location.state?.from?.pathname
    const home = user.role === 'admin' ? '/admin/verification' : ROLE_HOME[user.role]
    return <Navigate to={from?.startsWith(`/${user.role}/`) ? from : home} replace />
  }

  function update(field, value) {
    setValues((v) => ({ ...v, [field]: value }))
    setErrors({})
    setGeneral('')
  }

  async function onSubmit(e) {
    e.preventDefault()
    const found = {}
    if (validateEmail(values.email)) found.email = validateEmail(values.email)
    if (!values.password) found.password = 'Enter your password.'
    if (Object.keys(found).length) return setErrors(found)
    setSubmitting(true)
    try {
      await login(values.email.trim(), values.password)
    } catch (err) {
      const res = err.response
      if (!res) setGeneral('Cannot reach the server. Check your connection.')
      else if (res.status === 429) setGeneral('Too many login attempts. Please wait a minute and try again.')
      else setGeneral(res.data?.detail ?? 'Something went wrong. Please try again.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <AuthShell subtitle="LOG IN">
      <h2>Welcome back</h2>
      <small>Enter your email and password to access LawAid</small>

      <form onSubmit={onSubmit} noValidate>
        {sessionExpired && !general && <div className="alert" role="status">Your session expired. Please log in again.</div>}
        <FormField
          id="email"
          label="Email address"
          type="email"
          autoComplete="email"
          value={values.email}
          onChange={(e) => update('email', e.target.value)}
          error={errors.email}
        />
        <FormField
          id="password"
          label="Password"
          type="password"
          autoComplete="current-password"
          value={values.password}
          onChange={(e) => update('password', e.target.value)}
          error={errors.password}
        />
        <p className="foot" style={{ textAlign: 'right' }}>
          <Link to="/forgot-password">Forgot password?</Link>
        </p>
        {general && <div className="alert" role="alert">{general}</div>}
        <button type="submit" className="btn" disabled={submitting}>
          {submitting ? 'Logging in…' : 'Log in'}
        </button>
      </form>

      <hr />
      <p className="foot">
        Don't have an account? <Link to="/register">Create an account</Link>
      </p>
    </AuthShell>
  )
}
