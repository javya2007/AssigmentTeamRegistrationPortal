import { Link, NavLink, Outlet, useNavigate } from 'react-router-dom'
import { GraduationCap, LayoutDashboard, LogOut, ShieldCheck, Users } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import BrandLogos from './BrandLogos'
import Footer from './Footer'

export default function FacultyLayout() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()

  const handleLogout = async () => {
    await logout()
    navigate('/faculty/login', { replace: true })
  }

  const navLinkClass = ({ isActive }) =>
    `inline-flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-bold transition ${
      isActive
        ? 'bg-[#FF6600] text-white shadow-sm'
        : 'text-slate-200 hover:bg-white/10 hover:text-white'
    }`

  return (
    <div className="min-h-screen flex flex-col bg-[#F5F7FC]">
      <header className="sticky top-0 z-40 border-b border-[#00FFFF]/25 bg-[#010D47] text-white shadow-md">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6 lg:px-8">
          <Link to="/faculty/dashboard" className="flex items-center gap-3 min-w-0">
            <BrandLogos />
            <div className="min-w-0">
              <p className="truncate text-sm font-extrabold tracking-tight text-white sm:text-base">
                Faculty Portal
              </p>
              <p className="hidden sm:block truncate text-xs text-[#00FFFF]/85">
                RGMCET CSE Assignment Supervision
              </p>
            </div>
          </Link>

          <nav className="flex flex-wrap items-center gap-1.5" aria-label="Faculty navigation">
            <NavLink to="/faculty/dashboard" className={navLinkClass}>
              <LayoutDashboard className="h-3.5 w-3.5" />
              Dashboard
            </NavLink>
            <NavLink to="/faculty/assigned-teams" className={navLinkClass}>
              <Users className="h-3.5 w-3.5" />
              My Assigned Teams
            </NavLink>
            <NavLink to="/faculty/profile" className={navLinkClass}>
              <ShieldCheck className="h-3.5 w-3.5" />
              Profile & Security
            </NavLink>
          </nav>

          <div className="flex items-center gap-3">
            {user && (
              <div className="hidden lg:flex items-center gap-2.5 text-right">
                <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-white/10 text-[#00FFFF]">
                  <GraduationCap className="h-4 w-4" />
                </div>
                <div>
                  <p className="text-xs font-bold text-white">{user.name}</p>
                  <p className="text-[11px] font-medium text-[#00FFFF]">
                    {user.identifier}
                  </p>
                </div>
              </div>
            )}
            <button
              type="button"
              onClick={handleLogout}
              className="inline-flex items-center gap-1.5 rounded-xl border border-[#00FFFF]/40 bg-white/10 px-3 py-1.5 text-xs font-bold text-white transition hover:border-[#FF6600] hover:bg-[#FF6600] cursor-pointer"
            >
              <LogOut className="h-3.5 w-3.5" />
              Logout
            </button>
          </div>
        </div>
      </header>

      <main className="flex-1">
        <Outlet />
      </main>

      <Footer />
    </div>
  )
}
