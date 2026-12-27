import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ArrowRight, Eye, EyeOff, GraduationCap, Mail } from 'lucide-react'
import { useAuth } from '../../context/AuthContext'
import AlertBanner from '../../components/AlertBanner'

export default function FacultyLoginPage() {
  const { user, loginFaculty } = useAuth()
  const navigate = useNavigate()

  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [showForgotInfo, setShowForgotInfo] = useState(false)
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  useEffect(() => {
    if (user?.role === 'faculty') {
      navigate('/faculty/assigned-teams', { replace: true })
    } else if (user?.role === 'admin') {
      navigate('/admin/dashboard', { replace: true })
    } else if (user?.role === 'student') {
      navigate(user.has_submitted_team ? '/status' : '/rules', { replace: true })
    }
  }, [user, navigate])

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')

    const cleanedUsername = username.trim().toLowerCase()
    if (!cleanedUsername || !password) {
      setError('Enter your faculty username and password.')
      return
    }
    if (!cleanedUsername.endsWith('@rgmcet.edu.in')) {
      setError('Faculty username must use the @rgmcet.edu.in domain (e.g., name@rgmcet.edu.in).')
      return
    }

    setSubmitting(true)
    try {
      await loginFaculty(cleanedUsername, password)
      navigate('/faculty/assigned-teams', { replace: true })
    } catch (err) {
      setError(err.message || 'Invalid faculty credentials.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="mx-auto max-w-md px-4 py-14">
      <div className="rounded-3xl border border-slate-200 bg-white p-8 shadow-xl">
        <div className="flex items-center gap-3 mb-6">
          <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-[#010D47] text-[#00FFFF] shadow-sm">
            <GraduationCap className="h-6 w-6" />
          </div>
          <div>
            <h1 className="text-xl font-extrabold text-[#010D47]">
              Faculty Portal Login
            </h1>
            <p className="text-xs font-medium text-slate-500">
              Authorized RGMCET CSE Faculty Members Only
            </p>
          </div>
        </div>

        {error && (
          <AlertBanner type="error" className="mb-5">
            {error}
          </AlertBanner>
        )}

        <form onSubmit={handleSubmit} autoComplete="off" className="space-y-4">
          <div>
            <label
              htmlFor="faculty-username"
              className="block text-xs font-bold uppercase tracking-wide text-[#010D47] mb-1.5"
            >
              Faculty Username
            </label>
            <div className="relative">
              <input
                id="faculty-username"
                name="portal_faculty_username"
                type="email"
                autoComplete="off"
                data-lpignore="true"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="e.g., mskreddy@rgmcet.edu.in"
                className="w-full rounded-xl border border-slate-300 bg-white px-4 py-2.5 pr-10 text-sm text-[#010D47] focus:border-[#010D47] focus:outline-none focus:ring-2 focus:ring-[#00FFFF]/30"
              />
              <Mail className="h-4 w-4 text-slate-400 absolute right-3.5 top-3" />
            </div>
          </div>

          <div>
            <div className="flex items-center justify-between mb-1.5">
              <label
                htmlFor="faculty-password"
                className="block text-xs font-bold uppercase tracking-wide text-[#010D47]"
              >
                Password
              </label>
              <button
                type="button"
                onClick={() => setShowForgotInfo((v) => !v)}
                className="text-xs font-semibold text-[#010D47] hover:text-[#FF6600] transition cursor-pointer"
              >
                Forgot password?
              </button>
            </div>
            <div className="relative">
              <input
                id="faculty-password"
                name="portal_faculty_password"
                type={showPassword ? 'text' : 'password'}
                autoComplete="new-password"
                data-lpignore="true"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter your faculty password"
                className="w-full rounded-xl border border-slate-300 bg-white px-4 py-2.5 pr-10 text-sm text-[#010D47] focus:border-[#010D47] focus:outline-none focus:ring-2 focus:ring-[#00FFFF]/30"
              />
              <button
                type="button"
                onClick={() => setShowPassword((v) => !v)}
                aria-label={showPassword ? 'Hide password' : 'Show password'}
                className="absolute right-3 top-2.5 text-slate-400 hover:text-[#010D47] transition cursor-pointer"
              >
                {showPassword ? (
                  <EyeOff className="h-4 w-4" />
                ) : (
                  <Eye className="h-4 w-4" />
                )}
              </button>
            </div>
            <p className="mt-1.5 text-[11px] text-slate-500">
              First-time users will be prompted to set a personal password after signing in.
            </p>
          </div>

          {showForgotInfo && (
            <AlertBanner type="info">
              To reset your faculty password, please contact the Department Portal Administrator. They can reset your <code>@rgmcet.edu.in</code> account from Faculty Management so you can set a new personal password on next login.
            </AlertBanner>
          )}

          <button
            type="submit"
            disabled={submitting}
            className="w-full btn-primary py-3"
          >
            {submitting ? 'Signing in...' : 'Sign In to Faculty Portal'}
            <ArrowRight className="h-4 w-4" />
          </button>
        </form>

        <div className="mt-6 border-t border-slate-200 pt-4 text-center text-xs text-slate-500">
          <Link to="/login" className="font-bold text-[#010D47] hover:text-[#FF6600] transition">
            ← Back to Student Login
          </Link>
        </div>
      </div>
    </div>
  )
}
