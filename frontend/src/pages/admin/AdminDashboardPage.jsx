import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  FileSpreadsheet,
  GraduationCap,
  Layers,
  Loader2,
  Mail,
  Play,
  RefreshCw,
  Send,
  Server,
  ShieldCheck,
  Square,
  Upload,
  UserCheck,
  UserMinus,
  Users,
} from 'lucide-react'
import { api } from '../../services/api'
import { useAutoRefresh } from '../../hooks/useAutoRefresh'
import { EMAIL_REGEX, normalizeEmail, ALL_SECTIONS } from '../../services/validation'
import { AdminDashboardSkeleton } from '../../components/Skeletons'
import AlertBanner from '../../components/AlertBanner'
import ConfirmDialog from '../../components/ConfirmDialog'

export default function AdminDashboardPage() {
  const [stats, setStats] = useState(null)
  const [monitoring, setMonitoring] = useState(null)
  const [facultyAnalytics, setFacultyAnalytics] = useState(null)
  const [analyticsFilters, setAnalyticsFilters] = useState({
    academic_year: '',
    faculty_name: '',
    department: '',
    section: '',
    approval_status: '',
    meeting_status: '',
    project_status: '',
  })
  const [weeklyMonitoring, setWeeklyMonitoring] = useState(null)
  const [weeklyFilters, setWeeklyFilters] = useState({
    academic_year: '',
    faculty_name: '',
    team_number: '',
    section: '',
    week_number: '',
    activity_status: '',
  })
  const [selectedActivityDetail, setSelectedActivityDetail] = useState(null)
  const [facultyOverview, setFacultyOverview] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [retryingEmails, setRetryingEmails] = useState(false)
  const [sendingAllEmails, setSendingAllEmails] = useState(false)
  const [confirmSendAllOpen, setConfirmSendAllOpen] = useState(false)
  const [bulkPreview, setBulkPreview] = useState(null)
  const [loadingBulkPreview, setLoadingBulkPreview] = useState(false)
  const [retryFeedback, setRetryFeedback] = useState('')
  const [testEmailAddress, setTestEmailAddress] = useState('')
  const [testingEmail, setTestingEmail] = useState(false)
  const [emailTestFeedback, setEmailTestFeedback] = useState(null)
  const [serverStatus, setServerStatus] = useState(null)
  const [serverActionKey, setServerActionKey] = useState('')
  const [serverFeedback, setServerFeedback] = useState(null)
  const [confirmStopTarget, setConfirmStopTarget] = useState(null)

  const analyticsFiltersRef = useRef(analyticsFilters)
  const weeklyFiltersRef = useRef(weeklyFilters)
  useEffect(() => {
    analyticsFiltersRef.current = analyticsFilters
  }, [analyticsFilters])
  useEffect(() => {
    weeklyFiltersRef.current = weeklyFilters
  }, [weeklyFilters])

  const loadStats = useCallback(({ silent = false } = {}) => {
    if (!silent) setLoading(true)

    // Secondary modules load independently without blocking primary dashboard LCP
    api.getAdminMonitoringOverview()
      .then((monData) => {
        if (monData) setMonitoring(monData)
      })
      .catch(() => null)
    api.getAdminFacultyMonitoringAnalytics(analyticsFiltersRef.current)
      .then((faData) => {
        if (faData) setFacultyAnalytics(faData)
      })
      .catch(() => null)
    api.getAdminWeeklyActivityMonitoring(weeklyFiltersRef.current)
      .then((wmData) => {
        if (wmData) setWeeklyMonitoring(wmData)
      })
      .catch(() => null)
    api.getFacultyOverview()
      .then((facData) => {
        setFacultyOverview(facData)
      })
      .catch(() => null)

    return Promise.all([
      api.getAdminStats(),
      api.getAdminServerStatus().catch(() => null),
    ])
      .then(([stData, srvData]) => {
        setStats(stData)
        if (srvData) setServerStatus(srvData)
      })
      .catch((err) => {
        if (!silent) setError(err.message || 'Failed to load dashboard statistics.')
      })
      .finally(() => {
        if (!silent) setLoading(false)
      })
  }, [])

  const analyticsMountRef = useRef(false)
  useEffect(() => {
    if (!analyticsMountRef.current) {
      analyticsMountRef.current = true
      return undefined
    }
    let active = true
    api.getAdminFacultyMonitoringAnalytics(analyticsFilters)
      .then((faData) => {
        if (active && faData) setFacultyAnalytics(faData)
      })
      .catch(() => null)
    return () => {
      active = false
    }
  }, [analyticsFilters])

  const weeklyMountRef = useRef(false)
  useEffect(() => {
    if (!weeklyMountRef.current) {
      weeklyMountRef.current = true
      return undefined
    }
    let active = true
    api.getAdminWeeklyActivityMonitoring(weeklyFilters)
      .then((wmData) => {
        if (active && wmData) setWeeklyMonitoring(wmData)
      })
      .catch(() => null)
    return () => {
      active = false
    }
  }, [weeklyFilters])

  const refreshServerStatus = async () => {
    const srvData = await api.getAdminServerStatus().catch(() => null)
    if (srvData) {
      setServerStatus(srvData)
      setStats((prev) =>
        prev
          ? {
              ...prev,
              portal_status: srvData.team_selection_status || srvData.portal_status,
              team_selection_status: srvData.team_selection_status || srvData.portal_status,
              faculty_selection_status: srvData.faculty_selection_status || 'RUNNING',
            }
          : prev
      )
    }
  }

  const handleStartServerTarget = async (target) => {
    setServerActionKey(`${target}:start`)
    setServerFeedback(null)
    try {
      const res =
        target === 'faculty_selection'
          ? await api.startFacultySelectionServer()
          : await api.startTeamSelectionServer()
      setServerFeedback({ ok: true, message: res.message })
      await refreshServerStatus()
    } catch (err) {
      setServerFeedback({
        ok: false,
        message: err.message || 'Failed to start server.',
      })
    } finally {
      setServerActionKey('')
    }
  }

  const handleConfirmedStopTarget = async () => {
    if (!confirmStopTarget) return
    const target = confirmStopTarget
    setServerActionKey(`${target}:stop`)
    setServerFeedback(null)
    try {
      const res =
        target === 'faculty_selection'
          ? await api.stopFacultySelectionServer()
          : await api.stopTeamSelectionServer()
      setServerFeedback({ ok: true, message: res.message })
      setConfirmStopTarget(null)
      await refreshServerStatus()
    } catch (err) {
      setServerFeedback({
        ok: false,
        message: err.message || 'Failed to stop server.',
      })
      setConfirmStopTarget(null)
    } finally {
      setServerActionKey('')
    }
  }

  useEffect(() => {
    loadStats()
  }, [loadStats])

  useAutoRefresh(() => loadStats({ silent: true }), { intervalMs: 30000 })

  const handleRetryFailedEmails = async () => {
    setRetryingEmails(true)
    setRetryFeedback('')
    try {
      const res = await api.retryFailedEmails()
      setRetryFeedback(
        `Retried ${res.teams_processed} team(s): ${res.sent_now} sent, ${res.failed_now} failed (${res.skipped_already_sent} already-sent skipped).`
      )
      loadStats()
    } catch (err) {
      setRetryFeedback(err.message || 'Retry failed.')
    } finally {
      setRetryingEmails(false)
    }
  }

  const handleSendAllTeams = async () => {
    setSendingAllEmails(true)
    setRetryFeedback('')
    try {
      const res = await api.sendAllTeamEmails()
      setConfirmSendAllOpen(false)
      setRetryFeedback(
        `Processed ${res.teams_processed} registered team(s): ${res.sent_now} sent, ${res.failed_now} failed (${res.skipped_already_sent} already-sent skipped).`
      )
      loadStats()
    } catch (err) {
      setConfirmSendAllOpen(false)
      setRetryFeedback(err.message || 'Bulk email send failed.')
    } finally {
      setSendingAllEmails(false)
    }
  }

  const handleTestResendEmail = async (e) => {
    if (e) e.preventDefault()
    const trimmed = normalizeEmail(testEmailAddress)
    if (testEmailAddress.trim() && !EMAIL_REGEX.test(trimmed)) {
      setEmailTestFeedback({
        ok: false,
        message: 'Enter a valid recipient email address (e.g., name@domain.com).',
      })
      return
    }
    setTestingEmail(true)
    setEmailTestFeedback(null)
    try {
      const res = await api.testAdminResendEmail(trimmed || null)
      setEmailTestFeedback({ ok: res.ok, message: res.message })
    } catch (err) {
      setEmailTestFeedback({ ok: false, message: err.message || 'Gmail API test email failed.' })
    } finally {
      setTestingEmail(false)
    }
  }

  if (loading) return <AdminDashboardSkeleton />
  if (error) return <div className="mx-auto max-w-6xl p-6"><AlertBanner type="error">{error}</AlertBanner></div>
  if (!stats) return <div className="mx-auto max-w-6xl p-6"><AlertBanner type="error">Unable to load dashboard statistics.</AlertBanner></div>

  const primaryCards = [
    {
      label: 'Total Students',
      value: stats.total_students,
      icon: Users,
      tone: 'bg-[#010D47] text-[#00FFFF]',
    },
    {
      label: 'Total Teams',
      value: stats.total_teams,
      icon: ShieldCheck,
      tone: 'bg-[#010D47] text-[#00FFFF]',
    },
    {
      label: 'Registered Students',
      value: stats.total_registered_students,
      icon: UserCheck,
      tone: 'bg-emerald-50 text-emerald-700 border border-emerald-200',
    },
    {
      label: 'Not Registered Students',
      value: stats.students_not_registered,
      icon: UserMinus,
      tone: 'bg-[#FF6600]/12 text-[#FF6600] border border-[#FF6600]/30',
    },
  ]

  const progressPct =
    stats.total_students > 0
      ? Math.round((stats.total_registered_students / stats.total_students) * 100)
      : 0

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8 space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-extrabold text-[#010D47]">
            Admin Dashboard
          </h1>
          <p className="text-sm text-slate-500">
            Live college registration metrics from PostgreSQL
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <Link
            to="/admin/server"
            className={`inline-flex items-center gap-2 rounded-xl border px-3.5 py-2 text-xs font-bold transition ${
              stats.portal_status === 'STOPPED'
                ? 'border-red-200 bg-red-50 text-red-800 hover:bg-red-100'
                : 'border-emerald-200 bg-emerald-50 text-emerald-800 hover:bg-emerald-100'
            }`}
          >
            <span
              className={`h-2.5 w-2.5 rounded-full ${
                stats.portal_status === 'STOPPED' ? 'bg-red-500' : 'bg-emerald-500'
              }`}
            />
            Student Portal: {stats.portal_status || 'RUNNING'}
          </Link>
          <Link to="/admin/upload" className="btn-secondary py-2 px-4 text-xs sm:text-sm">
            <Upload className="h-4 w-4 text-[#00FFFF]" />
            Upload Students
          </Link>
          <Link to="/admin/reports" className="btn-primary py-2 px-4 text-xs sm:text-sm">
            <FileSpreadsheet className="h-4 w-4" />
            Excel Reports
          </Link>
        </div>
      </div>

      {/* 4 Primary Stat Cards in One Row on Desktop */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {primaryCards.map((card) => {
          const Icon = card.icon
          return (
            <div
              key={card.label}
              className="portal-card flex items-center justify-between p-5 hover:border-[#010D47]/35 transition"
            >
              <div>
                <p className="text-xs font-bold uppercase tracking-wide text-slate-500">
                  {card.label}
                </p>
                <p className="mt-1.5 text-3xl font-black text-[#010D47]">
                  {card.value}
                </p>
              </div>
              <div
                className={`flex h-12 w-12 items-center justify-center rounded-2xl shrink-0 ${card.tone}`}
              >
                <Icon className="h-6 w-6" />
              </div>
            </div>
          )
        })}
      </div>

      {/* Batch-wise Student & Faculty Counts */}
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-5">
        {[
          { label: 'III-II CSE Students', value: stats.iii_ii_students ?? 0 },
          { label: 'II-II CSE Students', value: stats.ii_ii_students ?? 0 },
          { label: 'Total Faculty', value: stats.total_faculty ?? 0 },
          { label: 'Active Faculty', value: stats.active_faculty ?? 0 },
          {
            label: 'Faculty w/ Teams',
            value: stats.faculty_with_allocated_teams ?? 0,
          },
        ].map((item) => (
          <div
            key={item.label}
            className="portal-card p-4 flex flex-col justify-between border-slate-200"
          >
            <p className="text-[11px] font-bold uppercase tracking-wide text-slate-500">
              {item.label}
            </p>
            <p className="mt-1 text-2xl font-black text-[#010D47]">{item.value}</p>
          </div>
        ))}
      </div>

      {/* Registration Progress Bar */}
      <div className="portal-card p-6">
        <div className="flex items-center justify-between text-sm font-bold text-[#010D47] mb-2.5">
          <span>Overall Student Registration Progress</span>
          <span className="text-[#FF6600]">
            {stats.total_registered_students} / {stats.total_students} ({progressPct}%)
          </span>
        </div>
        <div className="h-3 w-full rounded-full bg-[#F5F7FC] border border-slate-200 overflow-hidden">
          <div
            className="h-full rounded-full bg-[#010D47] transition-all"
            style={{ width: `${progressPct}%` }}
          />
        </div>
      </div>

      {/* Independent Server Controls: Team Selection Server & Faculty Selection Server */}
      {(() => {
        const teamStatus = (
          serverStatus?.team_selection_status ||
          serverStatus?.portal_status ||
          stats.team_selection_status ||
          stats.portal_status ||
          'RUNNING'
        ).toUpperCase()
        const facultyStatus = (
          serverStatus?.faculty_selection_status ||
          stats.faculty_selection_status ||
          'RUNNING'
        ).toUpperCase()

        const serverCards = [
          {
            key: 'team_selection',
            title: 'Team Selection Server',
            description:
              'Controls Student Portal login, team formation, and team registration/modification APIs.',
            status: teamStatus,
            lastStarted: serverStatus?.last_started_at,
            lastStopped: serverStatus?.last_stopped_at,
          },
          {
            key: 'faculty_selection',
            title: 'Faculty Selection Server',
            description:
              'Controls Faculty Selection, team allocation, and editable faculty team count operations.',
            status: facultyStatus,
            lastStarted: serverStatus?.faculty_last_started_at,
            lastStopped: serverStatus?.faculty_last_stopped_at,
          },
        ]

        return (
          <div className="space-y-3">
            {serverFeedback && (
              <AlertBanner type={serverFeedback.ok ? 'success' : 'error'}>
                {serverFeedback.message}
              </AlertBanner>
            )}
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              {serverCards.map((srv) => {
                const isRunning = srv.status === 'RUNNING'
                const isStopped = srv.status === 'STOPPED'
                const isBusy = serverActionKey.startsWith(`${srv.key}:`)
                return (
                  <div key={srv.key} className="portal-card p-5 space-y-4">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="flex items-start gap-3">
                        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-[#010D47] text-[#00FFFF]">
                          <Server className="h-5 w-5" />
                        </div>
                        <div>
                          <div className="flex flex-wrap items-center gap-2">
                            <h2 className="text-base font-bold text-[#010D47]">
                              {srv.title}
                            </h2>
                            <span
                              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-extrabold ${
                                isRunning
                                  ? 'bg-emerald-100 text-emerald-800 border-emerald-200'
                                  : 'bg-red-100 text-red-800 border-red-200'
                              }`}
                            >
                              <span
                                className={`h-2 w-2 rounded-full ${
                                  isRunning ? 'bg-emerald-600' : 'bg-red-600'
                                }`}
                              />
                              {isRunning ? 'Running' : 'Stopped'}
                            </span>
                          </div>
                          <p className="mt-1 text-xs text-slate-500">
                            {srv.description}
                          </p>
                        </div>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-3">
                      <div className="text-[11px] text-slate-500 space-y-0.5">
                        <p>
                          Last Started:{' '}
                          <strong className="text-[#010D47]">
                            {srv.lastStarted
                              ? new Date(srv.lastStarted).toLocaleString()
                              : 'Not recorded'}
                          </strong>
                        </p>
                        <p>
                          Last Stopped:{' '}
                          <strong className="text-[#010D47]">
                            {srv.lastStopped
                              ? new Date(srv.lastStopped).toLocaleString()
                              : 'Not recorded'}
                          </strong>
                        </p>
                      </div>

                      <div className="flex flex-wrap items-center gap-2.5">
                        <button
                          type="button"
                          disabled={Boolean(serverActionKey) || isRunning}
                          onClick={() => handleStartServerTarget(srv.key)}
                          className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-4 py-2 text-xs sm:text-sm font-bold text-white shadow-xs hover:bg-emerald-700 disabled:bg-slate-200 disabled:text-slate-500 disabled:cursor-not-allowed transition cursor-pointer"
                        >
                          {isBusy && serverActionKey.endsWith(':start') ? (
                            <Loader2 className="h-4 w-4 animate-spin" />
                          ) : (
                            <Play className="h-4 w-4" />
                          )}
                          Start Server
                        </button>
                        <button
                          type="button"
                          disabled={Boolean(serverActionKey) || isStopped}
                          onClick={() => setConfirmStopTarget(srv.key)}
                          className="inline-flex items-center gap-1.5 rounded-xl bg-red-600 px-4 py-2 text-xs sm:text-sm font-bold text-white shadow-xs hover:bg-red-700 disabled:bg-slate-200 disabled:text-slate-500 disabled:cursor-not-allowed transition cursor-pointer"
                        >
                          {isBusy && serverActionKey.endsWith(':stop') ? (
                            <Loader2 className="h-4 w-4 animate-spin" />
                          ) : (
                            <Square className="h-4 w-4" />
                          )}
                          Stop Server
                        </button>
                      </div>
                    </div>
                  </div>
                )
              })}
            </div>
          </div>
        )
      })()}

      {/* Confirmation Email Delivery & Gmail API Test */}
      <div className="portal-card p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-[#010D47] text-[#00FFFF]">
              <Mail className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-base font-bold text-[#010D47]">
                Confirmation Email Delivery (Gmail API)
              </h2>
              <p className="text-xs text-slate-500">
                Admin-triggered individual emails per recipient (no CC/BCC) via Gmail REST API (HTTPS). Already-sent recipients are skipped automatically.
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <div className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-[#F5F7FC] px-4 py-2 text-sm font-bold">
              <span className="text-emerald-700">
                {stats.email_sent_count} Successful
              </span>
              <span className="text-slate-300">|</span>
              <span className={stats.email_failed_count > 0 ? 'text-[#FF6600]' : 'text-slate-600'}>
                {stats.email_failed_count} Failed
              </span>
              {stats.email_pending_count > 0 && (
                <>
                  <span className="text-slate-300">|</span>
                  <span className="text-amber-700">
                    {stats.email_pending_count} Pending
                  </span>
                </>
              )}
            </div>

            <button
              type="button"
              disabled={sendingAllEmails || stats.total_teams === 0}
              onClick={() => {
                setConfirmSendAllOpen(true)
                setLoadingBulkPreview(true)
                api.previewBulkEmails()
                  .then((p) => setBulkPreview(p))
                  .catch(() => setBulkPreview(null))
                  .finally(() => setLoadingBulkPreview(false))
              }}
              className="btn-secondary py-2 px-4 text-xs sm:text-sm disabled:opacity-50"
            >
              <Send className="h-3.5 w-3.5 text-[#00FFFF]" />
              {sendingAllEmails ? 'Queuing...' : 'Send Emails to All Registered Students'}
            </button>

            <button
              type="button"
              disabled={
                retryingEmails ||
                (stats.email_failed_count === 0 && stats.email_pending_count === 0)
              }
              onClick={handleRetryFailedEmails}
              className="btn-primary py-2 px-4 text-xs sm:text-sm disabled:bg-slate-200 disabled:text-slate-500"
            >
              <RefreshCw className="h-4 w-4" />
              {retryingEmails ? 'Retrying...' : 'Retry Failed Emails'}
            </button>
          </div>
        </div>

        <form
          onSubmit={handleTestResendEmail}
          className="flex flex-col sm:flex-row items-stretch sm:items-center gap-3 rounded-xl border border-slate-200 bg-[#F5F7FC] p-3.5"
        >
          <input
            type="email"
            value={testEmailAddress}
            onChange={(e) => setTestEmailAddress(e.target.value)}
            placeholder="Enter test recipient email to verify Gmail API delivery..."
            className="flex-1 rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-xs sm:text-sm text-[#010D47] focus:border-[#010D47] focus:outline-none"
          />
          <button
            type="submit"
            disabled={testingEmail}
            className="btn-secondary py-2 px-4 text-xs sm:text-sm shrink-0"
          >
            <Send className="h-3.5 w-3.5 text-[#00FFFF]" />
            {testingEmail ? 'Sending Test...' : 'Send Test Email'}
          </button>
        </form>

        {emailTestFeedback && (
          <AlertBanner type={emailTestFeedback.ok ? 'success' : 'error'}>
            {emailTestFeedback.message}
          </AlertBanner>
        )}

        {retryFeedback && (
          <AlertBanner type={stats.email_failed_count > 0 ? 'warning' : 'success'}>
            {retryFeedback}
          </AlertBanner>
        )}
      </div>

      {/* Faculty Management & Allocation Overview */}
      <div className="portal-card p-6 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-[#010D47] text-[#00FFFF]">
              <GraduationCap className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-base font-bold text-[#010D47]">
                Faculty Management &amp; Team Allocation
              </h2>
              <p className="text-xs text-slate-500">
                Live faculty workload, 2P/3P/4P team allocation counts, and unallocated teams.
              </p>
            </div>
          </div>
          <Link to="/admin/faculty" className="btn-secondary py-2 px-4 text-xs sm:text-sm">
            <Layers className="h-4 w-4 text-[#00FFFF]" />
            Open Faculty Management
          </Link>
        </div>

      {monitoring && (
        <div className="portal-card p-6 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-base font-bold text-[#010D47]">
                Academic Year, Project Titles, Weekly Progress &amp; Faculty Visits
              </h2>
              <p className="text-xs text-slate-500">
                Live portal monitoring across Second Year (25CSE), Third Year (24CSE), title approvals, weekly milestones, and GPS visit uploads.
              </p>
            </div>
            <Link to="/admin/reports" className="btn-secondary py-2 px-4 text-xs sm:text-sm">
              <FileSpreadsheet className="h-4 w-4 text-[#00FFFF]" />
              Export Activity Workbook
            </Link>
          </div>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-2xl border border-slate-200 bg-[#F5F7FC] p-4 space-y-2">
              <p className="text-xs font-extrabold uppercase text-[#010D47]">Year-Wise Teams</p>
              <div className="text-xs text-slate-700 space-y-1">
                <p>Second Year (25CSE): <strong>{monitoring.second_year_teams}</strong></p>
                <p>Third Year (24CSE): <strong>{monitoring.third_year_teams}</strong></p>
                {monitoring.unclassified_teams > 0 && (
                  <p>Unclassified: <strong>{monitoring.unclassified_teams}</strong></p>
                )}
              </div>
            </div>

            <div className="rounded-2xl border border-slate-200 bg-[#F5F7FC] p-4 space-y-2">
              <p className="text-xs font-extrabold uppercase text-[#010D47]">Project Title Reviews</p>
              <div className="text-xs text-slate-700 space-y-1">
                <p>Approved: <strong className="text-emerald-700">{monitoring.titles_approved}</strong></p>
                <p>Pending: <strong className="text-amber-700">{monitoring.titles_pending}</strong></p>
                <p>Rejected: <strong className="text-red-700">{monitoring.titles_rejected}</strong></p>
                <p>Not Submitted: <strong>{monitoring.titles_not_submitted}</strong></p>
              </div>
            </div>

            <div className="rounded-2xl border border-slate-200 bg-[#F5F7FC] p-4 space-y-2">
              <p className="text-xs font-extrabold uppercase text-[#010D47]">Weekly Activities</p>
              <div className="text-xs text-slate-700 space-y-1">
                <p>Total Milestones: <strong>{monitoring.total_weekly_activities}</strong></p>
                <p>Completed: <strong className="text-emerald-700">{monitoring.activities_completed}</strong></p>
                <p>In Progress: <strong className="text-blue-700">{monitoring.activities_in_progress}</strong></p>
                <p>Overdue: <strong className="text-red-700">{monitoring.activities_overdue}</strong></p>
              </div>
            </div>

            <div className="rounded-2xl border border-slate-200 bg-[#F5F7FC] p-4 space-y-2">
              <p className="text-xs font-extrabold uppercase text-[#010D47]">Faculty Visits</p>
              <div className="text-xs text-slate-700 space-y-1">
                <p>Total Visit Records: <strong>{monitoring.total_visit_records}</strong></p>
                <p>Teams With Visits: <strong className="text-emerald-700">{monitoring.teams_with_visits}</strong></p>
                <p>Teams Pending Visit: <strong className="text-amber-700">{monitoring.teams_without_visits}</strong></p>
              </div>
            </div>
          </div>

          {monitoring.recent_visits?.length > 0 && (
            <div className="space-y-2">
              <p className="text-xs font-extrabold uppercase text-[#010D47]">
                Recent Faculty Visit Logs
              </p>
              <div className="overflow-x-auto rounded-2xl border border-slate-200">
                <table className="min-w-full divide-y divide-slate-200 text-xs">
                  <thead className="bg-slate-50 text-left font-bold text-slate-600">
                    <tr>
                      <th className="px-3 py-2">Team</th>
                      <th className="px-3 py-2">Year</th>
                      <th className="px-3 py-2">Faculty</th>
                      <th className="px-3 py-2">Uploaded</th>
                      <th className="px-3 py-2">GPS</th>
                      <th className="px-3 py-2">Remarks</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 bg-white">
                    {monitoring.recent_visits.map((v) => (
                      <tr key={v.id}>
                        <td className="px-3 py-2 font-bold text-[#010D47]">{v.team_number}</td>
                        <td className="px-3 py-2 text-slate-600">{v.academic_year}</td>
                        <td className="px-3 py-2 text-slate-700">{v.faculty_name}</td>
                        <td className="px-3 py-2 text-slate-500">
                          {new Date(v.uploaded_at).toLocaleString()}
                        </td>
                        <td className="px-3 py-2">
                          {v.device_latitude != null && v.device_longitude != null ? (
                            <a
                              href={`https://www.openstreetmap.org/?mlat=${v.device_latitude}&mlon=${v.device_longitude}#map=16/${v.device_latitude}/${v.device_longitude}`}
                              target="_blank"
                              rel="noreferrer"
                              className="font-semibold text-blue-700 underline"
                            >
                              {v.device_latitude.toFixed(4)}, {v.device_longitude.toFixed(4)}
                            </a>
                          ) : (
                            <span className="text-slate-400">{v.gps_status}</span>
                          )}
                        </td>
                        <td className="px-3 py-2 text-slate-600">{v.remarks || '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Faculty & Project Monitoring Dashboard */}
      {facultyAnalytics && (
        <div className="portal-card p-6 space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-lg font-extrabold text-[#010D47]">
                Faculty &amp; Project Monitoring Dashboard
              </h2>
              <p className="text-xs text-slate-500">
                Live PostgreSQL analytics for student meeting confirmations, faculty verifications, approvals, and 10-stage project progress.
              </p>
            </div>
            <button
              type="button"
              onClick={() =>
                setAnalyticsFilters({
                  academic_year: '',
                  faculty_name: '',
                  department: '',
                  section: '',
                  approval_status: '',
                  meeting_status: '',
                  project_status: '',
                })
              }
              className="rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-xs font-bold text-[#010D47] hover:bg-slate-100 cursor-pointer"
            >
              Reset Filters
            </button>
          </div>

          {/* Admin Analytics Filters */}
          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4 lg:grid-cols-7">
            <select
              value={analyticsFilters.academic_year}
              onChange={(e) => setAnalyticsFilters((f) => ({ ...f, academic_year: e.target.value }))}
              className="rounded-xl border border-slate-300 bg-white px-2.5 py-2 text-xs font-semibold text-[#010D47]"
            >
              <option value="">All Years</option>
              <option value="Second Year">2nd Year (25CSE)</option>
              <option value="Third Year">3rd Year (24CSE)</option>
            </select>
            <select
              value={analyticsFilters.faculty_name}
              onChange={(e) => setAnalyticsFilters((f) => ({ ...f, faculty_name: e.target.value }))}
              className="rounded-xl border border-slate-300 bg-white px-2.5 py-2 text-xs font-semibold text-[#010D47]"
            >
              <option value="">All Faculty</option>
              {(facultyAnalytics.faculty_names || []).map((n) => (
                <option key={n} value={n}>{n}</option>
              ))}
            </select>
            <select
              value={analyticsFilters.department}
              onChange={(e) => setAnalyticsFilters((f) => ({ ...f, department: e.target.value }))}
              className="rounded-xl border border-slate-300 bg-white px-2.5 py-2 text-xs font-semibold text-[#010D47]"
            >
              <option value="">All Departments</option>
              {(facultyAnalytics.departments || []).map((d) => (
                <option key={d} value={d}>{d}</option>
              ))}
            </select>
            <select
              value={analyticsFilters.section}
              onChange={(e) => setAnalyticsFilters((f) => ({ ...f, section: e.target.value }))}
              className="rounded-xl border border-slate-300 bg-white px-2.5 py-2 text-xs font-semibold text-[#010D47]"
            >
              <option value="">All Sections</option>
              {ALL_SECTIONS.map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
            <select
              value={analyticsFilters.approval_status}
              onChange={(e) => setAnalyticsFilters((f) => ({ ...f, approval_status: e.target.value }))}
              className="rounded-xl border border-slate-300 bg-white px-2.5 py-2 text-xs font-semibold text-[#010D47]"
            >
              <option value="">All Approvals</option>
              <option value="PENDING">Pending</option>
              <option value="APPROVED">Approved</option>
              <option value="REJECTED">Rejected</option>
            </select>
            <select
              value={analyticsFilters.meeting_status}
              onChange={(e) => setAnalyticsFilters((f) => ({ ...f, meeting_status: e.target.value }))}
              className="rounded-xl border border-slate-300 bg-white px-2.5 py-2 text-xs font-semibold text-[#010D47]"
            >
              <option value="">All Meetings</option>
              <option value="CONFIRMED">Student Confirmed</option>
              <option value="NOT_CONFIRMED">Student Not Confirmed</option>
              <option value="AWAITING_VERIFICATION">Awaiting Verification</option>
              <option value="COMPLETED">Verified Completed</option>
              <option value="NOT_COMPLETED">Verified Not Completed</option>
            </select>
            <select
              value={analyticsFilters.project_status}
              onChange={(e) => setAnalyticsFilters((f) => ({ ...f, project_status: e.target.value }))}
              className="rounded-xl border border-slate-300 bg-white px-2.5 py-2 text-xs font-semibold text-[#010D47]"
            >
              <option value="">All Project Statuses</option>
              {(facultyAnalytics.project_status_distribution || []).map((b) => (
                <option key={b.status_key} value={b.status_key}>{b.label}</option>
              ))}
            </select>
          </div>

          {/* 1. Meeting Analytics */}
          <div className="space-y-3">
            <h3 className="text-sm font-extrabold uppercase tracking-wide text-[#010D47]">
              1. Meeting Analytics
            </h3>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
              {[
                { label: 'Total Allocated Teams', val: facultyAnalytics.total_allocated_teams, tone: 'bg-[#F5F7FC] border-slate-200 text-[#010D47]' },
                { label: 'Teams Confirmed Meeting', val: `${facultyAnalytics.teams_confirmed_meeting} (${facultyAnalytics.meeting_confirmation_percentage}%)`, tone: 'bg-blue-50 border-blue-200 text-blue-800' },
                { label: 'Teams Not Meeting', val: `${facultyAnalytics.teams_not_meeting} (${facultyAnalytics.not_meeting_percentage}%)`, tone: 'bg-red-50 border-red-200 text-red-800' },
                { label: 'Meetings Verified by Faculty', val: facultyAnalytics.meetings_verified_completed, tone: 'bg-emerald-50 border-emerald-200 text-emerald-800' },
                { label: 'Awaiting Verification', val: facultyAnalytics.meetings_awaiting_verification, tone: 'bg-amber-50 border-amber-200 text-amber-800' },
              ].map((c) => (
                <div key={c.label} className={`rounded-2xl border p-3.5 ${c.tone}`}>
                  <p className="text-[11px] font-bold uppercase opacity-80">{c.label}</p>
                  <p className="mt-1 text-xl font-black">{c.val}</p>
                </div>
              ))}
            </div>

            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              <div className="rounded-2xl border border-slate-200 p-4 flex items-center gap-5">
                <svg viewBox="0 0 36 36" className="h-24 w-24 shrink-0 -rotate-90">
                  <circle cx="18" cy="18" r="15.915" fill="none" stroke="#e2e8f0" strokeWidth="3.5" />
                  <circle
                    cx="18"
                    cy="18"
                    r="15.915"
                    fill="none"
                    stroke="#0284c7"
                    strokeWidth="3.5"
                    strokeDasharray={`${facultyAnalytics.meeting_confirmation_percentage} ${100 - facultyAnalytics.meeting_confirmation_percentage}`}
                  />
                </svg>
                <div className="space-y-1 text-xs">
                  <p className="font-extrabold text-[#010D47]">
                    Student-Reported Meeting Confirmation: {facultyAnalytics.meeting_confirmation_percentage}%
                  </p>
                  <p className="text-slate-600">
                    Not Confirmed: {facultyAnalytics.not_meeting_percentage}%
                  </p>
                  <p className="text-emerald-700 font-semibold">
                    Faculty-Verified Completed: {facultyAnalytics.meetings_verified_completed} team(s)
                  </p>
                </div>
              </div>

              <div className="rounded-2xl border border-slate-200 p-4 space-y-2.5 justify-center flex flex-col text-xs">
                <div>
                  <div className="flex justify-between font-bold text-blue-800 mb-1">
                    <span>Student-Reported Confirmed</span>
                    <span>{facultyAnalytics.meeting_confirmation_percentage}%</span>
                  </div>
                  <div className="h-2.5 rounded-full bg-slate-100 overflow-hidden">
                    <div className="h-full bg-blue-600" style={{ width: `${facultyAnalytics.meeting_confirmation_percentage}%` }} />
                  </div>
                </div>
                <div>
                  <div className="flex justify-between font-bold text-red-700 mb-1">
                    <span>Not Meeting / Unconfirmed</span>
                    <span>{facultyAnalytics.not_meeting_percentage}%</span>
                  </div>
                  <div className="h-2.5 rounded-full bg-slate-100 overflow-hidden">
                    <div className="h-full bg-red-500" style={{ width: `${facultyAnalytics.not_meeting_percentage}%` }} />
                  </div>
                </div>
              </div>
            </div>
          </div>

          {/* 2. Faculty Approval Analytics */}
          <div className="space-y-3">
            <h3 className="text-sm font-extrabold uppercase tracking-wide text-[#010D47]">
              2. Faculty Approval Analytics
            </h3>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
              {[
                { label: 'Total Allocations', val: facultyAnalytics.total_faculty_allocations },
                { label: 'Pending Approvals', val: facultyAnalytics.pending_approvals },
                { label: 'Approved Teams', val: facultyAnalytics.approved_teams },
                { label: 'Rejected Teams', val: facultyAnalytics.rejected_teams },
                { label: 'Waiting for New Faculty', val: facultyAnalytics.teams_waiting_new_faculty },
              ].map((c) => (
                <div key={c.label} className="rounded-2xl border border-slate-200 bg-[#F5F7FC] p-3.5">
                  <p className="text-[11px] font-bold uppercase text-slate-500">{c.label}</p>
                  <p className="mt-1 text-xl font-black text-[#010D47]">{c.val}</p>
                </div>
              ))}
            </div>

            {facultyAnalytics.faculty_rows?.length > 0 && (
              <div className="overflow-x-auto rounded-2xl border border-slate-200">
                <table className="min-w-full divide-y divide-slate-200 text-xs">
                  <thead className="bg-slate-50 text-left font-bold text-slate-600">
                    <tr>
                      <th className="px-3 py-2">Faculty Name</th>
                      <th className="px-3 py-2">Department</th>
                      <th className="px-3 py-2 text-center">Assigned</th>
                      <th className="px-3 py-2 text-center">Pending</th>
                      <th className="px-3 py-2 text-center">Approved</th>
                      <th className="px-3 py-2 text-center">Rejected</th>
                      <th className="px-3 py-2 text-center">Approval %</th>
                      <th className="px-3 py-2 text-center">Availability</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 bg-white">
                    {facultyAnalytics.faculty_rows.map((r) => (
                      <tr key={r.faculty_id}>
                        <td className="px-3 py-2 font-bold text-[#010D47]">{r.faculty_name}</td>
                        <td className="px-3 py-2 text-slate-600">{r.department}</td>
                        <td className="px-3 py-2 text-center font-bold">{r.total_assigned_teams}</td>
                        <td className="px-3 py-2 text-center text-amber-700 font-bold">{r.pending_teams}</td>
                        <td className="px-3 py-2 text-center text-emerald-700 font-bold">{r.approved_teams}</td>
                        <td className="px-3 py-2 text-center text-red-700 font-bold">{r.rejected_teams}</td>
                        <td className="px-3 py-2 text-center font-black text-[#010D47]">{r.approval_percentage}%</td>
                        <td className="px-3 py-2 text-center">
                          <span
                            className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-[11px] font-bold ${
                              r.availability_status === 'BLOCKED' || r.is_available === false
                                ? 'bg-[#FEE2E2] text-[#991B1B]'
                                : 'bg-[#DCFCE7] text-[#166534]'
                            }`}
                          >
                            {r.availability_status || (r.is_available === false ? 'BLOCKED' : 'AVAILABLE')}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                  <tfoot className="border-t-2 border-slate-200 bg-[#F5F7FC] font-extrabold text-[#010D47]">
                    <tr>
                      <td className="px-3 py-2.5" colSpan={2}>Overall Total</td>
                      <td className="px-3 py-2.5 text-center">{facultyAnalytics.total_faculty_allocations}</td>
                      <td className="px-3 py-2.5 text-center text-amber-700">{facultyAnalytics.pending_approvals}</td>
                      <td className="px-3 py-2.5 text-center text-emerald-700">{facultyAnalytics.approved_teams}</td>
                      <td className="px-3 py-2.5 text-center text-red-700">{facultyAnalytics.rejected_teams}</td>
                      <td className="px-3 py-2.5 text-center">
                        {facultyAnalytics.total_faculty_allocations > 0
                          ? Math.round((facultyAnalytics.approved_teams / facultyAnalytics.total_faculty_allocations) * 100)
                          : 0}%
                      </td>
                      <td className="px-3 py-2.5 text-center text-slate-400">—</td>
                    </tr>
                  </tfoot>
                </table>
              </div>
            )}
          </div>

          {/* 3. Project Status Analytics */}
          <div className="space-y-3">
            <h3 className="text-sm font-extrabold uppercase tracking-wide text-[#010D47]">
              3. Project Status Analytics
            </h3>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-6">
              {[
                { label: 'Total Projects', val: facultyAnalytics.total_projects },
                { label: 'In Progress', val: facultyAnalytics.projects_in_progress },
                { label: 'Pending Review', val: facultyAnalytics.projects_pending_review },
                { label: 'Approved Titles', val: facultyAnalytics.projects_approved },
                { label: 'Rejected Titles', val: facultyAnalytics.projects_rejected },
                { label: 'Completed', val: facultyAnalytics.completed_projects },
              ].map((c) => (
                <div key={c.label} className="rounded-2xl border border-slate-200 bg-[#F5F7FC] p-3">
                  <p className="text-[11px] font-bold uppercase text-slate-500">{c.label}</p>
                  <p className="mt-1 text-xl font-black text-[#010D47]">{c.val}</p>
                </div>
              ))}
            </div>

            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {(facultyAnalytics.project_status_distribution || []).map((b) => (
                <div key={b.status_key} className="rounded-xl border border-slate-200 px-3 py-2 text-xs">
                  <div className="flex justify-between font-bold text-[#010D47] mb-1">
                    <span>{b.label}</span>
                    <span>{b.count} ({b.percentage}%)</span>
                  </div>
                  <div className="h-2 rounded-full bg-slate-100 overflow-hidden">
                    <div className="h-full bg-[#010D47]" style={{ width: `${b.percentage}%` }} />
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Weekly Activity Monitoring (Admin Read-Only) */}
      {weeklyMonitoring && (
        <div className="portal-card p-6 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-lg font-extrabold text-[#010D47]">
                Weekly Activity Monitoring
              </h2>
              <p className="text-xs text-slate-500">
                Read-only monitoring of weekly activities, submissions, and completion rates across all teams.
              </p>
            </div>
            <span className="rounded-full bg-[#010D47] px-3 py-1 text-xs font-bold text-[#00FFFF]">
              Completion: {weeklyMonitoring.completion_percentage}%
            </span>
          </div>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-6">
            {[
              { label: 'Total Assigned', val: weeklyMonitoring.total_activities_assigned },
              { label: 'Total Submissions', val: weeklyMonitoring.total_submissions },
              { label: 'Completed', val: weeklyMonitoring.completed_activities },
              { label: 'Pending', val: weeklyMonitoring.pending_activities },
              { label: 'Overdue', val: weeklyMonitoring.overdue_activities },
              { label: 'Revision Required', val: weeklyMonitoring.revision_required_activities },
            ].map((c) => (
              <div key={c.label} className="rounded-2xl border border-slate-200 bg-[#F5F7FC] p-3 text-center">
                <p className="text-[10px] font-bold uppercase text-slate-500">{c.label}</p>
                <p className="mt-1 text-xl font-black text-[#010D47]">{c.val}</p>
              </div>
            ))}
          </div>

          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-6">
            <select
              value={weeklyFilters.academic_year}
              onChange={(e) => setWeeklyFilters((f) => ({ ...f, academic_year: e.target.value }))}
              className="rounded-xl border border-slate-300 bg-white px-2.5 py-2 text-xs font-semibold"
            >
              <option value="">All Years</option>
              <option value="Second Year">2nd Year</option>
              <option value="Third Year">3rd Year</option>
            </select>
            <input
              type="text"
              value={weeklyFilters.faculty_name}
              onChange={(e) => setWeeklyFilters((f) => ({ ...f, faculty_name: e.target.value }))}
              placeholder="Faculty name..."
              className="rounded-xl border border-slate-300 bg-white px-2.5 py-2 text-xs"
            />
            <input
              type="text"
              value={weeklyFilters.team_number}
              onChange={(e) => setWeeklyFilters((f) => ({ ...f, team_number: e.target.value }))}
              placeholder="Team number..."
              className="rounded-xl border border-slate-300 bg-white px-2.5 py-2 text-xs"
            />
            <select
              value={weeklyFilters.section}
              onChange={(e) => setWeeklyFilters((f) => ({ ...f, section: e.target.value }))}
              className="rounded-xl border border-slate-300 bg-white px-2.5 py-2 text-xs font-semibold"
            >
              <option value="">All Sections</option>
              {ALL_SECTIONS.map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
            <input
              type="number"
              min="1"
              max="52"
              value={weeklyFilters.week_number}
              onChange={(e) => setWeeklyFilters((f) => ({ ...f, week_number: e.target.value }))}
              placeholder="Week #"
              className="rounded-xl border border-slate-300 bg-white px-2.5 py-2 text-xs"
            />
            <select
              value={weeklyFilters.activity_status}
              onChange={(e) => setWeeklyFilters((f) => ({ ...f, activity_status: e.target.value }))}
              className="rounded-xl border border-slate-300 bg-white px-2.5 py-2 text-xs font-semibold"
            >
              <option value="">All Statuses</option>
              <option value="NOT_STARTED">Not Started</option>
              <option value="IN_PROGRESS">In Progress</option>
              <option value="SUBMITTED">Submitted</option>
              <option value="COMPLETED">Completed</option>
              <option value="REVISION_REQUIRED">Revision Required</option>
            </select>
          </div>

          <div className="overflow-x-auto rounded-2xl border border-slate-200">
            <table className="min-w-full divide-y divide-slate-200 text-xs">
              <thead className="bg-slate-50 text-left font-bold text-slate-600">
                <tr>
                  <th className="px-3 py-2">Team</th>
                  <th className="px-3 py-2">Year</th>
                  <th className="px-3 py-2">Faculty</th>
                  <th className="px-3 py-2">Week</th>
                  <th className="px-3 py-2">Title</th>
                  <th className="px-3 py-2">Due Date</th>
                  <th className="px-3 py-2">Status</th>
                  <th className="px-3 py-2">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 bg-white">
                {(weeklyMonitoring.activities || []).length === 0 ? (
                  <tr>
                    <td colSpan={8} className="px-3 py-6 text-center text-slate-500">
                      No weekly activities match your filters.
                    </td>
                  </tr>
                ) : (
                  weeklyMonitoring.activities.map((a) => (
                    <tr key={a.id}>
                      <td className="px-3 py-2 font-bold text-[#010D47]">{a.team_number}</td>
                      <td className="px-3 py-2">{a.academic_year}</td>
                      <td className="px-3 py-2">{a.faculty_name || '—'}</td>
                      <td className="px-3 py-2">W{a.week_number}</td>
                      <td className="px-3 py-2 font-semibold">{a.title}</td>
                      <td className="px-3 py-2">{a.due_date}</td>
                      <td className="px-3 py-2 font-bold">{a.current_status.replace(/_/g, ' ')}</td>
                      <td className="px-3 py-2">
                        <button
                          type="button"
                          onClick={() => setSelectedActivityDetail(a)}
                          className="rounded-lg border border-slate-300 px-2.5 py-1 text-[11px] font-bold text-[#010D47] hover:bg-slate-100 cursor-pointer"
                        >
                          View
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {selectedActivityDetail && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#010D47]/60 p-4">
          <div className="w-full max-w-lg max-h-[85vh] overflow-y-auto rounded-2xl bg-white p-5 shadow-2xl space-y-3 text-xs">
            <div className="flex items-center justify-between border-b border-slate-200 pb-2">
              <h3 className="text-sm font-extrabold text-[#010D47]">
                {selectedActivityDetail.team_number} — Week {selectedActivityDetail.week_number}: {selectedActivityDetail.title}
              </h3>
              <button
                type="button"
                onClick={() => setSelectedActivityDetail(null)}
                className="rounded-lg border border-slate-300 px-2.5 py-1 font-bold"
              >
                Close
              </button>
            </div>
            <p><strong>Description:</strong> {selectedActivityDetail.description}</p>
            <p><strong>Expected Deliverables:</strong> {selectedActivityDetail.expected_work}</p>
            {selectedActivityDetail.faculty_remarks && (
              <p><strong>Faculty Remarks:</strong> {selectedActivityDetail.faculty_remarks}</p>
            )}
            <div className="space-y-1.5">
              <p className="font-bold text-[#010D47]">Submission &amp; Review History ({selectedActivityDetail.progress_history?.length || 0})</p>
              {(selectedActivityDetail.progress_history || []).map((h) => (
                <div key={h.id} className="rounded-lg border border-slate-200 bg-slate-50 p-2">
                  <p className="font-bold">{h.status} • {h.submitted_by} ({new Date(h.submitted_at).toLocaleString()})</p>
                  {h.work_summary && <p>{h.work_summary}</p>}
                  {h.faculty_remarks && <p className="text-amber-800">Remarks: {h.faculty_remarks}</p>}
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {[
            { label: 'Total Faculty Records', val: stats.total_faculty ?? facultyOverview?.total_faculty ?? 0 },
            { label: 'Active Faculty', val: stats.active_faculty ?? facultyOverview?.active_faculty ?? 0 },
            { label: 'Total Allocated Teams', val: stats.total_allocated_teams ?? facultyOverview?.total_allocated_teams ?? 0 },
            { label: 'Unallocated Teams', val: stats.unallocated_teams ?? facultyOverview?.unallocated_teams ?? 0 },
            { label: 'Total 2P Teams', val: stats.two_member_teams ?? 0 },
            { label: 'Total 3P Teams', val: stats.three_member_teams ?? 0 },
            { label: 'Total 4P Teams', val: stats.four_member_teams ?? 0 },
            { label: 'Students Under Faculty', val: stats.total_students_under_faculty ?? facultyOverview?.total_students_under_faculty ?? 0 },
          ].map((item) => (
            <div key={item.label} className="rounded-2xl border border-slate-200 bg-[#F5F7FC] p-3.5">
              <p className="text-[11px] font-bold uppercase tracking-wide text-slate-500">{item.label}</p>
              <p className="mt-1 text-2xl font-black text-[#010D47]">{item.val}</p>
            </div>
          ))}
        </div>

        {facultyOverview && (
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-2 pt-2">
            {/* Faculty Workload Chart */}
            <div className="rounded-2xl border border-slate-200 p-4 space-y-3">
              <h3 className="text-sm font-bold text-[#010D47]">
                Faculty-wise Team Allocation &amp; Workload Comparison
              </h3>
              {facultyOverview.faculty_workload.filter((f) => f.total_teams > 0).length === 0 ? (
                <p className="text-xs text-slate-500 py-4">
                  No teams allocated to faculty members yet.
                </p>
              ) : (
                <div className="space-y-2 max-h-48 overflow-y-auto pr-1">
                  {(() => {
                    const topList = facultyOverview.faculty_workload
                      .filter((f) => f.total_teams > 0)
                      .slice(0, 10)
                    const maxT = Math.max(1, ...topList.map((x) => x.total_teams))
                    return topList.map((f) => (
                      <div key={f.id} className="space-y-1">
                        <div className="flex justify-between text-xs">
                          <Link to={`/admin/faculty/${f.id}`} className="font-bold text-[#010D47] hover:text-[#FF6600] truncate max-w-[60%]">
                            {f.name}
                          </Link>
                          <span className="font-semibold text-slate-600">
                            {f.total_teams} teams ({f.total_students} students)
                          </span>
                        </div>
                        <div className="h-2 rounded-full bg-slate-100 overflow-hidden">
                          <div
                            className="h-full rounded-full bg-[#010D47]"
                            style={{ width: `${Math.round((f.total_teams / maxT) * 100)}%` }}
                          />
                        </div>
                      </div>
                    ))
                  })()}
                </div>
              )}
            </div>

            {/* 2P/3P/4P Distribution & Faculty Without Assigned Teams */}
            <div className="rounded-2xl border border-slate-200 p-4 space-y-3">
              <h3 className="text-sm font-bold text-[#010D47]">
                2P vs 3P vs 4P Team Distribution ({facultyOverview.faculty_without_teams.length} Faculty Without Teams)
              </h3>
              {(() => {
                const denom = Math.max(1, stats.total_teams || 0)
                return (
                  <div className="space-y-2.5">
                    {[
                      { label: '2P Teams', val: stats.two_member_teams, bar: 'bg-[#010D47]' },
                      { label: '3P Teams', val: stats.three_member_teams, bar: 'bg-[#FF6600]' },
                      { label: '4P Teams', val: stats.four_member_teams, bar: 'bg-emerald-600' },
                    ].map((d) => (
                      <div key={d.label} className="space-y-1">
                        <div className="flex justify-between text-xs font-semibold">
                          <span>{d.label}</span>
                          <span>{d.val}</span>
                        </div>
                        <div className="h-2.5 rounded-full bg-slate-100 overflow-hidden">
                          <div
                            className={`h-full rounded-full ${d.bar}`}
                            style={{ width: `${Math.round((d.val / denom) * 100)}%` }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                )
              })()}
            </div>
          </div>
        )}
      </div>

      {/* Quick Navigation */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
        <Link
          to="/admin/faculty"
          className="portal-card p-5 hover:border-[#010D47] hover:shadow-md transition"
        >
          <h2 className="text-base font-bold text-[#010D47]">
            Faculty Management →
          </h2>
          <p className="mt-1 text-xs text-slate-500">
            Manage faculty master list, assign 2P/3P/4P teams, and export PDF/Excel reports.
          </p>
        </Link>
        <Link
          to="/admin/students"
          className="portal-card p-5 hover:border-[#010D47] hover:shadow-md transition"
        >
          <h2 className="text-base font-bold text-[#010D47]">
            Student Management →
          </h2>
          <p className="mt-1 text-xs text-slate-500">
            Search students by Registration Number or Name, and filter by Section (A1–A6).
          </p>
        </Link>
        <Link
          to="/admin/teams"
          className="portal-card p-5 hover:border-[#010D47] hover:shadow-md transition"
        >
          <h2 className="text-base font-bold text-[#010D47]">
            Team Management →
          </h2>
          <p className="mt-1 text-xs text-slate-500">
            Filter registered teams by team size (2–4) or section (A1–A6) and inspect full member details.
          </p>
        </Link>
        <Link
          to="/admin/reports"
          className="portal-card p-5 hover:border-[#010D47] hover:shadow-md transition"
        >
          <h2 className="text-base font-bold text-[#010D47]">
            Excel Reports →
          </h2>
          <p className="mt-1 text-xs text-slate-500">
            Download the 7 separate Excel workbooks or all together as a ZIP archive.
          </p>
        </Link>
        <Link
          to="/admin/server"
          className="portal-card p-5 hover:border-[#010D47] hover:shadow-md transition"
        >
          <h2 className="text-base font-bold text-[#010D47] flex items-center gap-1.5">
            <Server className="h-4 w-4 text-[#FF6600]" />
            Server Management →
          </h2>
          <p className="mt-1 text-xs text-slate-500">
            Inspect Railway application health, audit history, and authorized start/stop controls.
          </p>
        </Link>
      </div>
      <ConfirmDialog
        open={confirmSendAllOpen}
        title="Send Confirmation Emails to All Registered Students?"
        message={`This will queue and send separate confirmation emails via Gmail REST API to all eligible registered students across all ${stats.total_teams} registered team(s). Previously successful recipients are skipped automatically.`}
        confirmText={sendingAllEmails ? 'Queuing...' : 'Yes, Send to All Registered Students'}
        onConfirm={handleSendAllTeams}
        onCancel={() => {
          if (!sendingAllEmails) setConfirmSendAllOpen(false)
        }}
        loading={sendingAllEmails}
      >
        <div className="mt-2 rounded-xl border border-slate-200 bg-[#F5F7FC] p-3 text-xs space-y-1.5">
          {loadingBulkPreview ? (
            <p className="text-slate-500">Calculating registered student email summary...</p>
          ) : bulkPreview ? (
            <div className="grid grid-cols-2 gap-2">
              <div>Total Registered Students: <strong>{bulkPreview.total_registered_students}</strong></div>
              <div>Valid Email Addresses: <strong className="text-emerald-700">{bulkPreview.valid_email_addresses}</strong></div>
              <div>Duplicate Addresses: <strong>{bulkPreview.duplicate_addresses}</strong></div>
              <div>Missing Addresses: <strong className="text-amber-700">{bulkPreview.missing_addresses}</strong></div>
              <div>Previously Sent (Skipped): <strong>{bulkPreview.already_sent_count}</strong></div>
              <div>Remaining Eligible: <strong className="text-[#010D47]">{bulkPreview.eligible_recipients}</strong></div>
            </div>
          ) : null}
        </div>
      </ConfirmDialog>
      <ConfirmDialog
        open={Boolean(confirmStopTarget)}
        title={
          confirmStopTarget === 'faculty_selection'
            ? 'Confirm Stopping Faculty Selection Server?'
            : 'Confirm Stopping Team Selection Server?'
        }
        message={
          confirmStopTarget === 'faculty_selection'
            ? 'Are you sure you want to stop the Faculty Selection Server? Faculty selection and team allocation operations will be disabled until restarted.'
            : 'Are you sure you want to stop the Team Selection Server? Students will no longer be able to log in or register/modify teams.'
        }
        confirmText={
          serverActionKey.endsWith(':stop') ? 'Stopping...' : 'Yes, Stop Server'
        }
        onConfirm={handleConfirmedStopTarget}
        onCancel={() => {
          if (!serverActionKey) setConfirmStopTarget(null)
        }}
        loading={serverActionKey.endsWith(':stop')}
      />
    </div>
  )
}
