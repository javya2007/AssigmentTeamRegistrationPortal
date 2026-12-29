import { Suspense, useEffect, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import {
  CalendarCheck,
  Camera,
  ChevronLeft,
  ChevronRight,
  ClipboardList,
  GraduationCap,
  LogOut,
  Menu,
  ShieldCheck,
  Users,
  X,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import BrandLogos from './BrandLogos'
import Footer from './Footer'
import { PageSessionSkeleton } from './Skeletons'

const NAV_ITEMS = [
  { to: '/faculty/assigned-teams', label: 'My Assigned Teams', icon: Users },
  { to: '/faculty/meetings', label: 'Meeting Tracking', icon: CalendarCheck },
  { to: '/faculty/weekly-activities', label: 'Weekly Activities', icon: ClipboardList },
  { to: '/faculty/visits', label: 'Visit Tracking', icon: Camera },
  { to: '/faculty/profile', label: 'Profile & Security', icon: ShieldCheck },
]

export default function FacultyLayout() {
  const { user, loading, logout } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()

  const [collapsed, setCollapsed] = useState(false)
  const [mobileOpen, setMobileOpen] = useState(false)

  useEffect(() => {
    setMobileOpen(false)
  }, [location.pathname])

  const handleLogout = async () => {
    await logout()
    navigate('/faculty/login', { replace: true })
  }

  const renderNavLinks = (isCollapsed = false) =>
    NAV_ITEMS.map((item) => {
      const Icon = item.icon
      return (
        <NavLink
          key={item.to}
          to={item.to}
          className={({ isActive }) =>
            `flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-semibold transition ${
              isActive
                ? 'bg-[#FF6600] text-white shadow-sm'
                : 'text-slate-200 hover:bg-white/10 hover:text-white'
            } ${isCollapsed ? 'justify-center px-2.5' : ''}`
          }
          title={isCollapsed ? item.label : undefined}
        >
          <Icon className="h-4 w-4 shrink-0" />
          {!isCollapsed && <span className="truncate">{item.label}</span>}
        </NavLink>
      )
    })

  return (
    <div className="min-h-screen flex bg-[#F5F7FC]">
      {/* Desktop / Tablet Collapsible Left Sidebar */}
      <aside
        className={`hidden md:flex md:flex-col md:sticky md:top-0 md:h-screen shrink-0 bg-[#010D47] text-white border-r border-[#00FFFF]/20 transition-all duration-200 z-30 ${
          collapsed ? 'w-[78px]' : 'w-[260px]'
        }`}
      >
        <div className="px-3.5 py-4 border-b border-white/10">
          <div className="flex items-center justify-between gap-2">
            {!collapsed && <BrandLogos size="sm" />}
            <button
              type="button"
              onClick={() => setCollapsed((c) => !c)}
              aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
              className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-white/15 bg-white/5 text-[#00FFFF] hover:bg-white/15 transition cursor-pointer"
            >
              {collapsed ? (
                <ChevronRight className="h-4 w-4" />
              ) : (
                <ChevronLeft className="h-4 w-4" />
              )}
            </button>
          </div>
          {!collapsed && (
            <div className="mt-3">
              <div className="text-sm font-bold text-white leading-tight">
                Assignment Team Registration
              </div>
              <div className="text-[11px] font-medium text-[#00FFFF] mt-0.5">
                Faculty Portal
              </div>
            </div>
          )}
        </div>

        <nav
          className="flex-1 overflow-y-auto px-3 py-4 space-y-1.5"
          aria-label="Faculty Navigation"
        >
          {renderNavLinks(collapsed)}
        </nav>

        <div className="border-t border-white/10 p-3 space-y-2.5">
          {!collapsed && user && (
            <div className="flex items-center gap-2.5 rounded-xl bg-white/5 px-3 py-2">
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-white/10 text-[#00FFFF]">
                <GraduationCap className="h-4 w-4" />
              </div>
              <div className="min-w-0">
                <p className="truncate text-xs font-bold text-white">{user.name}</p>
                <p className="truncate text-[11px] text-[#00FFFF]">{user.identifier}</p>
              </div>
            </div>
          )}
          <button
            type="button"
            onClick={handleLogout}
            title={collapsed ? 'Logout' : undefined}
            className={`w-full flex items-center gap-3 rounded-xl border border-[#00FFFF]/30 bg-white/10 px-3.5 py-2.5 text-sm font-bold text-white transition hover:border-[#FF6600] hover:bg-[#FF6600] cursor-pointer ${
              collapsed ? 'justify-center px-2.5' : ''
            }`}
          >
            <LogOut className="h-4 w-4 shrink-0" />
            {!collapsed && <span>Logout</span>}
          </button>
        </div>
      </aside>

      {/* Mobile Slide-Over Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex md:hidden">
          <div
            className="fixed inset-0 bg-slate-950/60 backdrop-blur-xs"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="relative z-10 flex w-[270px] flex-col bg-[#010D47] text-white shadow-2xl">
            <div className="flex items-center justify-between px-4 py-4 border-b border-white/10">
              <div>
                <BrandLogos size="sm" />
                <div className="mt-2 text-xs font-bold text-[#00FFFF]">
                  Faculty Portal
                </div>
              </div>
              <button
                type="button"
                onClick={() => setMobileOpen(false)}
                aria-label="Close navigation menu"
                className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-white/15 bg-white/5 text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <nav
              className="flex-1 overflow-y-auto px-3 py-4 space-y-1.5"
              aria-label="Mobile Faculty Navigation"
            >
              {renderNavLinks(false)}
            </nav>
            <div className="border-t border-white/10 p-3 space-y-2.5">
              {user && (
                <div className="rounded-xl bg-white/5 px-3 py-2">
                  <p className="truncate text-xs font-bold text-white">{user.name}</p>
                  <p className="truncate text-[11px] text-[#00FFFF]">{user.identifier}</p>
                </div>
              )}
              <button
                type="button"
                onClick={handleLogout}
                className="w-full flex items-center gap-3 rounded-xl border border-[#00FFFF]/30 bg-white/10 px-3.5 py-2.5 text-sm font-bold text-white hover:bg-[#FF6600] cursor-pointer"
              >
                <LogOut className="h-4 w-4" />
                <span>Logout</span>
              </button>
            </div>
          </aside>
        </div>
      )}

      {/* Main Content Area */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="md:hidden sticky top-0 z-20 flex items-center justify-between gap-3 border-b border-[#00FFFF]/20 bg-[#010D47] px-4 py-3 text-white shadow-sm">
          <div className="flex items-center gap-2.5 min-w-0">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open faculty menu"
              className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-white/20 bg-white/10 text-white"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div className="min-w-0">
              <p className="truncate text-sm font-extrabold">Faculty Portal</p>
              {user && (
                <p className="truncate text-[11px] text-[#00FFFF]">{user.name}</p>
              )}
            </div>
          </div>
          <button
            type="button"
            onClick={handleLogout}
            className="inline-flex items-center gap-1 rounded-xl border border-white/20 bg-white/10 px-2.5 py-1.5 text-xs font-bold text-white"
          >
            <LogOut className="h-3.5 w-3.5" />
            Logout
          </button>
        </header>

        <main className="flex-1">
          <Suspense fallback={<PageSessionSkeleton />}>
            {loading || !user ? <PageSessionSkeleton /> : <Outlet />}
          </Suspense>
        </main>

        <Footer />
      </div>
    </div>
  )
}
