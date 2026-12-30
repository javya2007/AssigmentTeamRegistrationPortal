import { useCallback, useEffect, useState } from 'react'
import { useAutoRefresh } from '../../hooks/useAutoRefresh'
import {
  CheckCircle2,
  Clock,
  Eye,
  Mail,
  RefreshCw,
  Search,
  Send,
  Settings,
  ShieldCheck,
  X,
  XCircle,
} from 'lucide-react'
import { api } from '../../services/api'
import AlertBanner from '../../components/AlertBanner'
import ConfirmDialog from '../../components/ConfirmDialog'
import { TableSkeleton } from '../../components/Skeletons'

const STATUS_TABS = [
  { key: '', label: 'All' },
  { key: 'ACCEPTED', label: 'Accepted' },
  { key: 'DELIVERED', label: 'Delivered' },
  { key: 'SENT', label: 'Sent' },
  { key: 'FAILED', label: 'Failed' },
  { key: 'PENDING', label: 'Pending' },
]

export default function AdminEmailNotificationsPage() {
  const [overview, setOverview] = useState(null)
  const [configStatus, setConfigStatus] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const [statusFilter, setStatusFilter] = useState('')
  const [notificationTypeFilter, setNotificationTypeFilter] = useState('')
  const [recipientRoleFilter, setRecipientRoleFilter] = useState('')
  const [academicYearFilter, setAcademicYearFilter] = useState('')
  const [teamSizeFilter, setTeamSizeFilter] = useState('')
  const [previewOpen, setPreviewOpen] = useState(false)
  const [previewKey, setPreviewKey] = useState('FACULTY_REQUEST_RECEIVED')
  const [previewData, setPreviewData] = useState(null)
  const [loadingPreviewData, setLoadingPreviewData] = useState(false)
  const [search, setSearch] = useState('')
  const [debouncedSearch, setDebouncedSearch] = useState('')
  const [page, setPage] = useState(1)

  const [retryingAll, setRetryingAll] = useState(false)
  const [sendingAll, setSendingAll] = useState(false)
  const [confirmSendAllOpen, setConfirmSendAllOpen] = useState(false)
  const [bulkPreview, setBulkPreview] = useState(null)
  const [loadingPreview, setLoadingPreview] = useState(false)
  const [recoverOpen, setRecoverOpen] = useState(false)
  const [recoverPreview, setRecoverPreview] = useState(null)
  const [loadingRecoverPreview, setLoadingRecoverPreview] = useState(false)
  const [recoveringFinal, setRecoveringFinal] = useState(false)
  const [reconciling, setReconciling] = useState(false)
  const [batchLimit, setBatchLimit] = useState('')
  const [resendingId, setResendingId] = useState(null)
  const [detailLog, setDetailLog] = useState(null)
  const [domainVerifiedOverride, setDomainVerifiedOverride] = useState(false)

  // Email Settings & Test Modal state
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [savingSettings, setSavingSettings] = useState(false)
  const [verifyingConfig, setVerifyingConfig] = useState(false)
  const [sendingTest, setSendingTest] = useState(false)
  const [modalFeedback, setModalFeedback] = useState(null)
  const [testRecipient, setTestRecipient] = useState('')
  const [form, setForm] = useState({
    sender_email: '',
    sender_name: 'Assignment Team Registration Portal',
    reply_to_email: '',
  })

  useEffect(() => {
    const t = setTimeout(() => {
      setDebouncedSearch(search)
      setPage(1)
    }, 250)
    return () => clearTimeout(t)
  }, [search])

  const loadData = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [ov, cfg] = await Promise.all([
        api.getAdminEmails({
          status: statusFilter,
          notification_type: notificationTypeFilter,
          recipient_role: recipientRoleFilter,
          academic_year: academicYearFilter,
          team_size: teamSizeFilter,
          search: debouncedSearch.trim(),
          page,
          page_size: 25,
        }),
        api.getAdminEmailConfig(),
      ])
      setOverview(ov)
      setConfigStatus(cfg)
    } catch (err) {
      setError(err.message || 'Failed to load email notifications.')
    } finally {
      setLoading(false)
    }
  }, [statusFilter, notificationTypeFilter, recipientRoleFilter, academicYearFilter, teamSizeFilter, debouncedSearch, page])

  const loadTemplatePreview = async (key = previewKey) => {
    setPreviewKey(key)
    setPreviewOpen(true)
    setLoadingPreviewData(true)
    try {
      const res = await api.previewEmailTemplate(key)
      setPreviewData(res)
    } catch (err) {
      setError(err.message || 'Failed to load template preview.')
    } finally {
      setLoadingPreviewData(false)
    }
  }

  useEffect(() => {
    loadData()
  }, [loadData])

  useAutoRefresh(() => loadData({ silent: true }), {
    intervalMs: 5000,
    enabled: Boolean(
      (overview?.pending_count || 0) > 0 || sendingAll || retryingAll
    ),
  })

  const openSettingsModal = () => {
    setModalFeedback(null)
    setForm({
      sender_email: configStatus?.sender_email || '',
      sender_name:
        configStatus?.sender_name || 'Assignment Team Registration Portal',
      reply_to_email: configStatus?.reply_to_email || '',
    })
    setSettingsOpen(true)
  }

  const handleSaveSettings = async (e) => {
    e.preventDefault()
    setSavingSettings(true)
    setModalFeedback(null)
    try {
      const payload = {
        sender_email: form.sender_email.trim() || null,
        sender_name:
          form.sender_name.trim() || 'Assignment Team Registration Portal',
        reply_to_email: form.reply_to_email.trim() || null,
      }
      const updated = await api.saveAdminEmailConfig(payload)
      setConfigStatus(updated)
      setDomainVerifiedOverride(false)
      setModalFeedback({
        ok: true,
        message: 'Email settings saved securely to PostgreSQL.',
      })
      loadData()
    } catch (err) {
      setModalFeedback({
        ok: false,
        message: err.message || 'Failed to save email settings.',
      })
    } finally {
      setSavingSettings(false)
    }
  }

  const handleVerifyConfiguration = async () => {
    setVerifyingConfig(true)
    setError('')
    setNotice('')
    setModalFeedback(null)
    try {
      const res = await api.verifyAdminResendConfig()
      if (res.ok) {
        setDomainVerifiedOverride(true)
      } else {
        setDomainVerifiedOverride(false)
      }
      if (settingsOpen) {
        setModalFeedback({ ok: res.ok, message: res.message })
      } else if (res.ok) {
        setNotice(res.message)
      } else {
        setError(res.message)
      }
      loadData()
    } catch (err) {
      setDomainVerifiedOverride(false)
      const msg = err.message || 'Configuration verification failed.'
      if (settingsOpen) {
        setModalFeedback({ ok: false, message: msg })
      } else {
        setError(msg)
      }
    } finally {
      setVerifyingConfig(false)
    }
  }

  const handleSendTestEmail = async () => {
    const target = testRecipient.trim() || configStatus?.sender_email || ''
    if (!target) {
      setModalFeedback({
        ok: false,
        message: 'Enter a recipient email address to send a test email.',
      })
      return
    }
    setSendingTest(true)
    setModalFeedback(null)
    try {
      const res = await api.testAdminResendEmail(target)
      setModalFeedback({ ok: res.ok, message: res.message })
    } catch (err) {
      setModalFeedback({
        ok: false,
        message: err.message || 'Failed to send test email.',
      })
    } finally {
      setSendingTest(false)
    }
  }

  const handleResendRow = async (logId) => {
    setResendingId(logId)
    setError('')
    setNotice('')
    try {
      const updated = await api.resendSingleEmail(logId)
      if (
        updated.status === 'SENT' ||
        updated.status === 'ACCEPTED' ||
        updated.status === 'DELIVERED'
      ) {
        setNotice(`Email submitted to ${updated.recipient_email} via Gmail REST API.`)
      } else {
        setError(
          updated.error_message ||
            `Delivery failed for ${updated.recipient_email}.`
        )
      }
      loadData()
    } catch (err) {
      setError(err.message || 'Failed to retry email.')
    } finally {
      setResendingId(null)
    }
  }

  const handleRetryAllFailed = async () => {
    setRetryingAll(true)
    setError('')
    setNotice('')
    try {
      const res = await api.retryFailedEmails()
      setNotice(
        `Retried ${res.teams_processed} team(s): ${res.sent_now} sent, ${res.failed_now} failed.`
      )
      loadData()
    } catch (err) {
      setError(err.message || 'Failed to retry failed emails.')
    } finally {
      setRetryingAll(false)
    }
  }

  const handleConfirmSendAll = async () => {
    if (sendingAll) return
    setSendingAll(true)
    setError('')
    setNotice('')
    try {
      const parsedLimit = batchLimit ? Number(batchLimit) : null
      const res = await api.sendAllTeamEmails(parsedLimit)
      setConfirmSendAllOpen(false)
      if (res.sent_now === 0 && res.failed_now > 0) {
        setError(
          `Bulk send completed with failures across ${res.teams_processed} team(s): 0 accepted, ${res.failed_now} failed.`
        )
      } else {
        setNotice(
          `Processed ${res.teams_processed} team(s): ${res.sent_now} accepted by Gmail API, ${res.failed_now} failed (${res.skipped_already_sent} already sent skipped).`
        )
      }
      loadData()
    } catch (err) {
      setConfirmSendAllOpen(false)
      setError(err.message || 'Failed to send notifications.')
      loadData()
    } finally {
      setSendingAll(false)
    }
  }

  const handleReconcileStatistics = async () => {
    if (reconciling) return
    setReconciling(true)
    setError('')
    setNotice('')
    try {
      const res = await api.reconcileEmailStatistics()
      setNotice(
        `${res.message} (Missing Final Acceptance: ${res.missing_final_acceptance_students} student, ${res.missing_final_acceptance_faculty} faculty; Duplicate logical jobs: ${res.duplicate_logical_jobs}).`
      )
      loadData()
    } catch (err) {
      setError(err.message || 'Failed to reconcile email statistics.')
    } finally {
      setReconciling(false)
    }
  }

  const handleConfirmRecoverFinal = async () => {
    if (recoveringFinal) return
    setRecoveringFinal(true)
    setError('')
    setNotice('')
    try {
      const res = await api.recoverFinalAcceptanceEmails()
      setRecoverOpen(false)
      setNotice(
        res.message ||
          `Queued ${res.queued_student_emails} student and ${res.queued_faculty_emails} faculty final acceptance email(s).`
      )
      loadData()
    } catch (err) {
      setRecoverOpen(false)
      setError(err.message || 'Failed to recover final acceptance emails.')
    } finally {
      setRecoveringFinal(false)
    }
  }

  const logs = overview?.logs || []
  const domainWarning = ''
  const domainBlocked = false

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8 space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-extrabold text-[#010D47]">
            Email Notifications
          </h1>
          <p className="text-sm text-slate-500">
            Gmail REST API (OAuth2 HTTPS) individual email delivery and persistent queue tracking.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={openSettingsModal}
            className="btn-secondary py-2.5 px-4 text-xs sm:text-sm"
          >
            <Settings className="h-4 w-4 text-[#00FFFF]" />
            Email Settings &amp; Test
          </button>
          <button
            type="button"
            disabled={verifyingConfig}
            onClick={handleVerifyConfiguration}
            className="btn-outline py-2.5 px-4 text-xs sm:text-sm"
          >
            <ShieldCheck className="h-4 w-4 text-[#010D47]" />
            {verifyingConfig ? 'Verifying...' : 'Verify Configuration'}
          </button>
          <button
            type="button"
            onClick={() => loadTemplatePreview('FACULTY_REQUEST_RECEIVED')}
            className="btn-outline py-2.5 px-4 text-xs sm:text-sm"
          >
            <Eye className="h-4 w-4 text-[#010D47]" />
            Preview Templates
          </button>
          <button
            type="button"
            disabled={reconciling}
            onClick={handleReconcileStatistics}
            className="btn-outline py-2.5 px-4 text-xs sm:text-sm disabled:opacity-50"
          >
            <RefreshCw className={`h-4 w-4 text-[#010D47] ${reconciling ? 'animate-spin' : ''}`} />
            {reconciling ? 'Reconciling...' : 'Reconcile Email Statistics'}
          </button>
          <button
            type="button"
            disabled={recoveringFinal}
            onClick={() => {
              setRecoverOpen(true)
              setLoadingRecoverPreview(true)
              api.previewRecoverFinalAcceptanceEmails()
                .then((p) => setRecoverPreview(p))
                .catch(() => setRecoverPreview(null))
                .finally(() => setLoadingRecoverPreview(false))
            }}
            className="btn-outline py-2.5 px-4 text-xs sm:text-sm disabled:opacity-50"
          >
            <RefreshCw className={`h-4 w-4 text-[#010D47] ${recoveringFinal ? 'animate-spin' : ''}`} />
            {recoveringFinal ? 'Recovering...' : 'Recover Missing Final Acceptance Emails'}
          </button>
          <button
            type="button"
            disabled={
              sendingAll ||
              domainBlocked ||
              (overview?.eligible_students_count || 0) === 0
            }
            onClick={() => {
              setConfirmSendAllOpen(true)
              setLoadingPreview(true)
              api.previewBulkEmails()
                .then((p) => setBulkPreview(p))
                .catch(() => setBulkPreview(null))
                .finally(() => setLoadingPreview(false))
            }}
            title={domainBlocked ? domainWarning : undefined}
            className="btn-secondary py-2.5 px-4 text-xs sm:text-sm disabled:opacity-50"
          >
            <Send className="h-4 w-4 text-[#00FFFF]" />
            {sendingAll ? 'Sending...' : 'Send to All Registered Students'}
          </button>
          <button
            type="button"
            disabled={
              retryingAll ||
              domainBlocked ||
              ((overview?.failed_count || 0) === 0 &&
                (overview?.pending_count || 0) === 0)
            }
            onClick={handleRetryAllFailed}
            title={domainBlocked ? domainWarning : undefined}
            className="btn-primary py-2.5 px-4 text-xs sm:text-sm disabled:opacity-50"
          >
            <RefreshCw className={`h-4 w-4 ${retryingAll ? 'animate-spin' : ''}`} />
            {retryingAll ? 'Retrying...' : 'Retry All Failed'}
          </button>
        </div>
      </div>

      {overview?.paused_due_to_quota && (
        <AlertBanner type="warning">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span>
              <strong>Email Queue Paused (Gmail Quota):</strong>{' '}
              {overview.quota_pause_reason || 'Paused to respect Gmail sending limits.'}
            </span>
            <button
              type="button"
              onClick={async () => {
                await api.resumeEmailQueue()
                loadData()
              }}
              className="rounded-lg bg-[#010D47] px-3 py-1 text-xs font-bold text-[#00FFFF] hover:bg-[#021670]"
            >
              Resume Queue
            </button>
          </div>
        </AlertBanner>
      )}
      {notice && <AlertBanner type="success">{notice}</AlertBanner>}
      {error && <AlertBanner type="error">{error}</AlertBanner>}

      {/* Live Student & Faculty Coverage Progress Bar */}
      {overview && (
        <div className="portal-card p-4 space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="font-bold text-[#010D47]">
              Student Email Coverage ({overview.coverage_event || 'TEAM_REGISTRATION'}
              {overview.coverage_academic_year ? ` • ${overview.coverage_academic_year}` : ''}):{' '}
              {overview.student_notified_count ?? overview.sent_count ?? 0} /{' '}
              {overview.eligible_students_count ?? 0} eligible students
              {' '}({overview.student_coverage_pct ?? 0}%)
            </span>
            <span className="text-slate-600">
              Teams Fully Notified: <strong className="text-[#16A34A]">{overview.fully_notified_teams ?? 0} / {overview.total_teams ?? 0}</strong> •
              Partially Notified: <strong className="text-[#EA580C]">{overview.partially_notified_teams ?? 0}</strong> •
              Not Notified: <strong className="text-[#DC2626]">{overview.not_notified_teams ?? 0}</strong> •
              Remaining Students: <strong className="text-[#010D47]">{overview.remaining_count ?? 0}</strong>
            </span>
          </div>
          <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-200">
            <div
              className="h-full rounded-full bg-[#16A34A] transition-all duration-300"
              style={{
                width: `${Math.min(100, Math.max(0, overview.student_coverage_pct ?? 0))}%`,
              }}
            />
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-600 pt-0.5">
            <span>
              Faculty Coverage: <strong className="text-[#010D47]">{overview.faculty_notified_count ?? 0} / {overview.eligible_faculty_count ?? 0}</strong>{' '}
              ({overview.faculty_coverage_pct ?? 0}%) • Remaining Faculty: <strong>{overview.faculty_remaining_count ?? 0}</strong>
            </span>
            <span>
              Queue States — Queued: <strong className="text-[#D97706]">{overview.queued_count ?? 0}</strong> •
              Processing: <strong className="text-[#2563EB]">{overview.processing_count ?? 0}</strong> •
              Retry Scheduled: <strong className="text-[#EA580C]">{overview.retry_scheduled_count ?? 0}</strong> •
              Missing Email: <strong>{overview.missing_email_addresses ?? 0}</strong> •
              Shared Addresses: <strong>{overview.duplicate_addresses ?? 0}</strong>
            </span>
          </div>
        </div>
      )}

      {/* A. Gmail API Settings & Delivery Summary Cards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="portal-card p-4 space-y-1.5">
          <span className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
            Gmail API Status
          </span>
          <div className="flex items-center justify-between">
            <span
              className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-extrabold ${
                configStatus?.resend_status === 'CONFIGURED'
                  ? 'bg-emerald-100 text-emerald-800'
                  : 'bg-amber-100 text-amber-800'
              }`}
            >
              {configStatus?.resend_status || 'UNCONFIGURED'}
            </span>
            <ShieldCheck className="h-4 w-4 text-[#010D47]" />
          </div>
          <p className="text-[11px] text-slate-500 truncate">
            Provider: <strong>{configStatus?.primary_provider || 'GMAIL_API'}</strong>
          </p>
          <p className="text-[11px] text-slate-500 truncate">
            Sender: <strong>{configStatus?.sender_email || 'Not configured'}</strong>
          </p>
        </div>

        <div className="portal-card p-4 space-y-1.5">
          <span className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
            Transport &amp; Last API Request
          </span>
          <div className="flex items-center justify-between">
            <span
              className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-extrabold ${
                configStatus?.resend_status === 'CONFIGURED'
                  ? 'bg-emerald-100 text-emerald-800'
                  : 'bg-amber-100 text-amber-800'
              }`}
            >
              {configStatus?.resend_status === 'CONFIGURED' ? 'OAUTH2 HTTPS READY' : 'OAUTH2 PENDING'}
            </span>
            <Clock className="h-4 w-4 text-emerald-600 shrink-0" />
          </div>
          <p className="text-[11px] text-slate-500">
            Last Success:{' '}
            <strong className="text-[#010D47]">
              {overview?.last_successful_at
                ? new Date(overview.last_successful_at).toLocaleString()
                : 'Not yet recorded'}
            </strong>
          </p>
          <p className="text-[11px] text-slate-500">
            Source: <strong>{configStatus?.source || 'environment'}</strong>
          </p>
        </div>

        <div className="portal-card p-4 space-y-1.5">
          <span className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
            Total Jobs / Gmail Accepted
          </span>
          <div className="flex items-baseline gap-2.5">
            <span className="text-2xl font-black text-[#010D47]">
              {overview?.total_emails ?? 0}
            </span>
            <span className="text-xs font-semibold text-slate-400">/</span>
            <span className="text-2xl font-black text-[#16A34A]">
              {overview?.gmail_accepted_count ?? overview?.accepted_count ?? 0}
            </span>
          </div>
          <p className="text-[11px] text-slate-500">
            Eligible Students: <strong>{overview?.eligible_students_count ?? 0}</strong> • Faculty:{' '}
            <strong>{overview?.eligible_faculty_count ?? 0}</strong>
          </p>
        </div>

        <div className="portal-card p-4 space-y-1.5">
          <span className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
            Failed / Queued / Processing
          </span>
          <div className="flex items-baseline gap-2.5">
            <span className="text-2xl font-black text-[#DC2626]">
              {overview?.failed_count ?? 0}
            </span>
            <span className="text-xs font-semibold text-slate-400">/</span>
            <span className="text-2xl font-black text-[#D97706]">
              {overview?.queued_count ?? 0}
            </span>
            <span className="text-xs font-semibold text-slate-400">/</span>
            <span className="text-2xl font-black text-[#2563EB]">
              {overview?.processing_count ?? 0}
            </span>
          </div>
          <div className="pt-0.5 flex items-center gap-2">
            <button
              type="button"
              onClick={openSettingsModal}
              className="text-[11px] font-bold text-[#010D47] underline hover:text-[#FF6600] cursor-pointer"
            >
              Send Test Email →
            </button>
          </div>
        </div>
      </div>

      {/* B. Email Delivery Logs */}
      <div className="portal-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-1.5">
            {STATUS_TABS.map((tab) => {
              const active = statusFilter === tab.key
              return (
                <button
                  key={tab.key || 'all'}
                  type="button"
                  onClick={() => {
                    setStatusFilter(tab.key)
                    setPage(1)
                  }}
                  className={`rounded-xl px-3.5 py-1.5 text-xs font-bold transition cursor-pointer ${
                    active
                      ? 'bg-[#010D47] text-[#00FFFF]'
                      : 'bg-[#F5F7FC] text-slate-700 hover:bg-slate-200'
                  }`}
                >
                  {tab.label}
                </button>
              )
            })}
          </div>

          <div className="flex flex-wrap items-center gap-2.5 w-full sm:w-auto">
            <select
              value={notificationTypeFilter}
              onChange={(e) => {
                setNotificationTypeFilter(e.target.value)
                setPage(1)
              }}
              className="rounded-xl border border-slate-300 px-2.5 py-1.5 text-xs text-[#010D47] bg-white"
            >
              <option value="">All Notification Types</option>
              <option value="FACULTY_REQUEST_RECEIVED">Faculty Request Received</option>
              <option value="STUDENT_REQUEST_PENDING">Student Request Pending</option>
              <option value="FINAL_STUDENT_ACCEPTANCE">Final Student Acceptance</option>
              <option value="FINAL_FACULTY_ALLOCATION">Final Faculty Allocation</option>
              <option value="FINAL_REJECTION">Final Rejection</option>
              <option value="FACULTY_GUIDE_CHANGED">Faculty Guide Changed</option>
              <option value="REQUEST_WITHDRAWN">Request Withdrawn</option>
              <option value="TEAM_REGISTRATION">Team Registration</option>
            </select>

            <select
              value={recipientRoleFilter}
              onChange={(e) => {
                setRecipientRoleFilter(e.target.value)
                setPage(1)
              }}
              className="rounded-xl border border-slate-300 px-2.5 py-1.5 text-xs text-[#010D47] bg-white"
            >
              <option value="">All Recipients</option>
              <option value="STUDENT">Students Only</option>
              <option value="FACULTY">Faculty Only</option>
            </select>

            <select
              value={academicYearFilter}
              onChange={(e) => {
                setAcademicYearFilter(e.target.value)
                setPage(1)
              }}
              className="rounded-xl border border-slate-300 px-2.5 py-1.5 text-xs text-[#010D47] bg-white"
            >
              <option value="">All Academic Years</option>
              <option value="Second Year">Second Year (25CSE)</option>
              <option value="Third Year">Third Year (24CSE)</option>
            </select>

            <select
              value={teamSizeFilter}
              onChange={(e) => {
                setTeamSizeFilter(e.target.value)
                setPage(1)
              }}
              className="rounded-xl border border-slate-300 px-2.5 py-1.5 text-xs text-[#010D47] bg-white"
            >
              <option value="">All Sizes</option>
              <option value="2">2 Members</option>
              <option value="3">3 Members</option>
              <option value="4">4 Members</option>
            </select>

            <select
              value={batchLimit}
              onChange={(e) => setBatchLimit(e.target.value)}
              className="rounded-xl border border-slate-300 px-3 py-1.5 text-xs text-[#010D47] bg-white"
              title="Optional team batch limit for bulk send"
            >
              <option value="">Bulk Send: All Teams</option>
              <option value="5">Test Batch: First 5 Teams</option>
              <option value="20">Batch: First 20 Teams</option>
            </select>

            <div className="relative flex-1 sm:w-72">
              <Search className="h-4 w-4 text-slate-400 absolute left-3 top-2.5" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search recipient, subject, or status..."
                className="w-full rounded-xl border border-slate-300 pl-9 pr-3 py-1.5 text-xs sm:text-sm text-[#010D47] focus:border-[#010D47] focus:outline-none"
              />
            </div>
          </div>
        </div>

        {loading ? (
          <TableSkeleton rows={6} cols={8} />
        ) : logs.length === 0 ? (
          <div className="py-12 text-center text-sm text-slate-500">
            No email delivery logs match the current filter.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs sm:text-sm">
              <thead className="border-b border-slate-200 bg-[#F5F7FC] text-[11px] font-bold uppercase text-slate-600">
                <tr>
                  <th className="px-3 py-2.5">Team</th>
                  <th className="px-3 py-2.5">Recipient</th>
                  <th className="px-3 py-2.5">Email Address</th>
                  <th className="px-3 py-2.5">Provider</th>
                  <th className="px-3 py-2.5">Status</th>
                  <th className="px-3 py-2.5">Attempts</th>
                  <th className="px-3 py-2.5">Timestamp</th>
                  <th className="px-3 py-2.5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {logs.map((log) => (
                  <tr key={log.id} className="hover:bg-slate-50/70">
                    <td className="px-3 py-2.5 font-mono font-bold text-[#010D47]">
                      {log.team_number || (log.team_id ? `#${log.team_id}` : 'Consolidated')}
                    </td>
                    <td className="px-3 py-2.5">
                      <div className="font-semibold text-[#010D47]">{log.recipient_name}</div>
                      <div className="text-[10px] font-bold uppercase text-slate-400">
                        {log.recipient_role || 'STUDENT'} • {log.notification_type}
                      </div>
                    </td>
                    <td className="px-3 py-2.5 font-mono text-xs text-slate-600">
                      {log.recipient_email}
                    </td>
                    <td className="px-3 py-2.5 text-xs">
                      <span className="rounded-lg bg-slate-100 px-2 py-0.5 font-semibold text-slate-700">
                        {log.provider_used || 'GMAIL_API'}
                      </span>
                    </td>
                    <td className="px-3 py-2.5">
                      {log.status === 'DELIVERED' || log.status === 'SENT' || log.status === 'ACCEPTED' ? (
                        <span className="inline-flex items-center gap-1 rounded-full bg-[#DCFCE7] border border-[#16A34A]/40 px-2.5 py-0.5 text-[11px] font-bold text-[#166534]">
                          <CheckCircle2 className="h-3 w-3" />
                          {log.status === 'ACCEPTED' ? 'PROVIDER ACCEPTED' : 'EMAIL SENT'}
                        </span>
                      ) : log.status === 'FAILED' ? (
                        <span className="inline-flex items-center gap-1 rounded-full bg-[#FEE2E2] border border-[#DC2626]/40 px-2.5 py-0.5 text-[11px] font-bold text-[#991B1B]">
                          <XCircle className="h-3 w-3" />
                          EMAIL FAILED
                        </span>
                      ) : log.status === 'SENDING' ? (
                        <span className="inline-flex items-center gap-1 rounded-full bg-[#DBEAFE] border border-[#2563EB]/40 px-2.5 py-0.5 text-[11px] font-bold text-[#1E40AF]">
                          <RefreshCw className="h-3 w-3 animate-spin" />
                          PROCESSING
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 rounded-full bg-[#CFFAFE] border border-[#0891B2]/40 px-2.5 py-0.5 text-[11px] font-bold text-[#155E75]">
                          <Clock className="h-3 w-3" />
                          EMAIL QUEUED
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2.5 font-semibold text-slate-700">
                      {log.attempts}
                    </td>
                    <td className="px-3 py-2.5 text-xs text-slate-500">
                      {log.delivered_at
                        ? new Date(log.delivered_at).toLocaleString()
                        : log.sent_at
                        ? new Date(log.sent_at).toLocaleString()
                        : new Date(log.updated_at).toLocaleString()}
                    </td>
                    <td className="px-3 py-2.5 text-right">
                      <div className="inline-flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => setDetailLog(log)}
                          className="rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-semibold text-[#010D47] hover:bg-slate-100 cursor-pointer"
                        >
                          <Eye className="h-3.5 w-3.5 inline mr-1" />
                          Details
                        </button>
                        <button
                          type="button"
                          disabled={resendingId === log.id || domainBlocked}
                          title={domainBlocked ? domainWarning : undefined}
                          onClick={() => handleResendRow(log.id)}
                          className="rounded-lg bg-[#010D47] px-2.5 py-1 text-xs font-semibold text-[#00FFFF] hover:bg-[#010D47]/90 disabled:opacity-50 cursor-pointer"
                        >
                          {resendingId === log.id ? 'Sending...' : 'Resend'}
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {overview && overview.total > 0 && (
          <div className="flex flex-wrap items-center justify-between gap-3 pt-1 text-xs sm:text-sm">
            <span className="text-slate-600">
              Page <strong className="text-[#010D47]">{overview.page}</strong> of{' '}
              <strong className="text-[#010D47]">{overview.total_pages}</strong> ({overview.total} logs)
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="btn-outline py-1 px-3 text-xs disabled:opacity-40"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={page >= (overview.total_pages || 1)}
                onClick={() => setPage((p) => p + 1)}
                className="btn-secondary py-1 px-3 text-xs disabled:opacity-40"
              >
                Next
              </button>
            </div>
          </div>
        )}
      </div>

      {/* C. Email Settings & Test Modal */}
      {settingsOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#010D47]/60 p-4"
          role="dialog"
          aria-modal="true"
        >
          <div className="w-full max-w-xl max-h-[90vh] overflow-y-auto rounded-3xl bg-white shadow-2xl border border-[#00FFFF]/30">
            <div className="flex items-center justify-between bg-[#010D47] px-6 py-4 text-white">
              <div className="flex items-center gap-2.5">
                <Settings className="h-5 w-5 text-[#00FFFF]" />
                <h2 className="text-base sm:text-lg font-bold">
                  Email Delivery Settings (Gmail REST API)
                </h2>
              </div>
              <button
                type="button"
                onClick={() => setSettingsOpen(false)}
                className="rounded-lg p-1 text-slate-300 hover:bg-white/10 hover:text-white cursor-pointer"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <form onSubmit={handleSaveSettings} className="p-6 space-y-4 text-sm">
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div>
                  <label className="block text-xs font-bold uppercase text-slate-600 mb-1">
                    Sender Email
                  </label>
                  <input
                    type="email"
                    value={form.sender_email}
                    onChange={(e) => setForm({ ...form, sender_email: e.target.value })}
                    placeholder="24091a0511@rgmcet.edu.in"
                    className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm text-[#010D47]"
                  />
                </div>
                <div>
                  <label className="block text-xs font-bold uppercase text-slate-600 mb-1">
                    Sender Name
                  </label>
                  <input
                    type="text"
                    value={form.sender_name}
                    onChange={(e) => setForm({ ...form, sender_name: e.target.value })}
                    className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm text-[#010D47]"
                  />
                </div>
                <div className="sm:col-span-2">
                  <label className="block text-xs font-bold uppercase text-slate-600 mb-1">
                    Reply-To Email
                  </label>
                  <input
                    type="email"
                    value={form.reply_to_email}
                    onChange={(e) => setForm({ ...form, reply_to_email: e.target.value })}
                    placeholder="24091a0511@rgmcet.edu.in"
                    className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm text-[#010D47]"
                  />
                </div>
              </div>

              <div className="rounded-xl border border-slate-200 bg-[#F5F7FC] p-3.5 space-y-2">
                <label className="block text-xs font-bold uppercase text-slate-600">
                  Send Test Email via Gmail API
                </label>
                <div className="flex flex-col sm:flex-row gap-2">
                  <input
                    type="email"
                    value={testRecipient}
                    onChange={(e) => setTestRecipient(e.target.value)}
                    placeholder="Enter test recipient email..."
                    className="flex-1 rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-[#010D47]"
                  />
                  <button
                    type="button"
                    disabled={sendingTest}
                    onClick={handleSendTestEmail}
                    className="btn-secondary py-2 px-4 text-xs sm:text-sm shrink-0"
                  >
                    <Send className="h-3.5 w-3.5 text-[#00FFFF]" />
                    {sendingTest ? 'Sending...' : 'Send Test Email'}
                  </button>
                </div>
              </div>

              {modalFeedback && (
                <AlertBanner type={modalFeedback.ok ? 'success' : 'error'}>
                  {modalFeedback.message}
                </AlertBanner>
              )}

              <div className="flex flex-wrap items-center justify-end gap-2.5 border-t border-slate-200 pt-4">
                <button
                  type="button"
                  onClick={() => setSettingsOpen(false)}
                  className="btn-outline py-2 px-4 text-xs sm:text-sm"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  disabled={verifyingConfig}
                  onClick={handleVerifyConfiguration}
                  className="btn-secondary py-2 px-4 text-xs sm:text-sm"
                >
                  {verifyingConfig ? 'Verifying...' : 'Verify Configuration'}
                </button>
                <button
                  type="submit"
                  disabled={savingSettings}
                  className="btn-primary py-2 px-5 text-xs sm:text-sm"
                >
                  {savingSettings ? 'Saving...' : 'Save Settings'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* E. Email Template Preview Modal */}
      {previewOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#010D47]/60 p-4"
          role="dialog"
          aria-modal="true"
        >
          <div className="w-full max-w-3xl max-h-[90vh] overflow-y-auto rounded-3xl bg-white shadow-2xl border border-[#00FFFF]/30">
            <div className="flex items-center justify-between bg-[#010D47] px-6 py-4 text-white">
              <div className="flex items-center gap-2.5">
                <Eye className="h-5 w-5 text-[#00FFFF]" />
                <h2 className="text-base sm:text-lg font-bold">
                  Email Template Preview
                </h2>
              </div>
              <button
                type="button"
                onClick={() => setPreviewOpen(false)}
                className="rounded-lg p-1 text-slate-300 hover:bg-white/10 hover:text-white cursor-pointer"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <div className="p-6 space-y-4">
              <div className="flex flex-wrap items-center gap-2">
                {[
                  { key: 'FACULTY_REQUEST_RECEIVED', label: '1. Faculty Request' },
                  { key: 'STUDENT_REQUEST_PENDING', label: '2. Student Pending' },
                  { key: 'FINAL_STUDENT_ACCEPTANCE', label: '3. Student Final Accept' },
                  { key: 'FINAL_FACULTY_ALLOCATION', label: '4. Faculty Final Alloc' },
                  { key: 'FINAL_REJECTION', label: '5. Final Rejection' },
                  { key: 'FACULTY_GUIDE_CHANGED', label: '6a. Guide Changed' },
                  { key: 'REQUEST_WITHDRAWN', label: '6b. Request Withdrawn' },
                ].map((tpl) => (
                  <button
                    key={tpl.key}
                    type="button"
                    onClick={() => loadTemplatePreview(tpl.key)}
                    className={`rounded-xl px-3 py-1.5 text-xs font-bold cursor-pointer ${
                      previewKey === tpl.key
                        ? 'bg-[#010D47] text-white'
                        : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
                    }`}
                  >
                    {tpl.label}
                  </button>
                ))}
              </div>
              {loadingPreviewData ? (
                <TableSkeleton rows={4} cols={2} />
              ) : previewData ? (
                <div className="space-y-3">
                  <div className="rounded-xl bg-[#F5F7FC] px-4 py-2.5 text-xs">
                    <span className="font-bold text-slate-500">Subject: </span>
                    <span className="font-bold text-[#010D47]">{previewData.subject}</span>
                  </div>
                  <iframe
                    title="Email Template Preview"
                    srcDoc={previewData.html}
                    className="w-full h-[420px] rounded-xl border border-slate-200 bg-white"
                  />
                </div>
              ) : null}
            </div>
          </div>
        </div>
      )}

      {/* D. Individual Email Log Detail Modal */}
      {detailLog && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#010D47]/60 p-4"
          role="dialog"
          aria-modal="true"
        >
          <div className="w-full max-w-lg rounded-3xl bg-white shadow-2xl border border-[#00FFFF]/30 overflow-hidden">
            <div className="flex items-center justify-between bg-[#010D47] px-6 py-4 text-white">
              <h3 className="text-base font-bold">
                Email Delivery Details (#{detailLog.id})
              </h3>
              <button
                type="button"
                onClick={() => setDetailLog(null)}
                className="rounded-lg p-1 text-slate-300 hover:text-white cursor-pointer"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <div className="p-6 space-y-3 text-xs sm:text-sm">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <span className="text-slate-500 font-semibold">Recipient:</span>
                  <p className="font-bold text-[#010D47]">{detailLog.recipient_name}</p>
                  <p className="font-mono text-xs text-slate-600">{detailLog.recipient_email}</p>
                </div>
                <div>
                  <span className="text-slate-500 font-semibold">Status:</span>
                  <p className="font-bold text-[#010D47]">
                    {detailLog.status} ({detailLog.attempts} attempts)
                  </p>
                  <p className="text-xs text-slate-500">
                    Provider: {detailLog.provider_used || 'GMAIL_API'}
                  </p>
                </div>
              </div>
              {detailLog.provider_message_id && (
                <div>
                  <span className="text-slate-500 font-semibold">Gmail Message ID:</span>
                  <p className="font-mono text-xs text-[#010D47]">{detailLog.provider_message_id}</p>
                </div>
              )}
              {detailLog.last_webhook_event_type && (
                <div>
                  <span className="text-slate-500 font-semibold">Last Webhook Event:</span>
                  <p className="font-mono text-xs text-[#010D47]">
                    {detailLog.last_webhook_event_type}
                  </p>
                </div>
              )}
              <div>
                <span className="text-slate-500 font-semibold">Subject:</span>
                <p className="font-semibold text-[#010D47]">{detailLog.subject}</p>
              </div>
              {detailLog.error_message && (
                <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-800">
                  <strong>Error Details:</strong> {detailLog.error_message}
                </div>
              )}
              <div className="flex justify-end pt-2">
                <button
                  type="button"
                  onClick={() => setDetailLog(null)}
                  className="btn-secondary py-2 px-4 text-xs"
                >
                  Close
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      <ConfirmDialog
        open={confirmSendAllOpen}
        title="Send Notifications to All Registered Students?"
        message="This will send individual emails via Gmail REST API to eligible registered students using their email addresses in PostgreSQL. Students who already received an email will be skipped automatically."
        confirmLabel="Confirm & Send Emails"
        cancelLabel="Cancel"
        loadingLabel="Sending..."
        loading={sendingAll}
        onCancel={() => {
          if (!sendingAll) setConfirmSendAllOpen(false)
        }}
        onConfirm={handleConfirmSendAll}
      >
        <div className="mt-2 rounded-xl border border-slate-200 bg-[#F5F7FC] p-3 text-xs space-y-1.5">
          {loadingPreview ? (
            <p className="text-slate-500">Calculating student email summary...</p>
          ) : bulkPreview ? (
            <div className="grid grid-cols-2 gap-2">
              <div>Total Registered Students: <strong>{bulkPreview.total_registered_students}</strong></div>
              <div>Valid Email Addresses: <strong className="text-emerald-700">{bulkPreview.valid_email_addresses}</strong></div>
              <div>Duplicate Addresses: <strong>{bulkPreview.duplicate_addresses}</strong></div>
              <div>Missing/Invalid Addresses: <strong className="text-amber-700">{bulkPreview.missing_addresses}</strong></div>
              <div>Already Sent (Skipped): <strong>{bulkPreview.already_sent_count}</strong></div>
              <div>Eligible Recipients: <strong className="text-[#010D47]">{bulkPreview.eligible_recipients}</strong></div>
            </div>
          ) : (
            <p className="text-slate-600">
              Eligible recipients: <strong>{overview?.eligible_students_count ?? 0}</strong>
            </p>
          )}
        </div>
      </ConfirmDialog>

      <ConfirmDialog
        open={recoverOpen}
        title="Recover Missing Final Acceptance Emails?"
        message="This checks all finally accepted teams, queues any missing student or faculty confirmation emails without duplicating already-sent messages, and starts background Gmail API delivery."
        confirmLabel="Confirm & Dispatch Emails"
        cancelLabel="Cancel"
        loadingLabel="Recovering..."
        loading={recoveringFinal}
        onCancel={() => {
          if (!recoveringFinal) setRecoverOpen(false)
        }}
        onConfirm={handleConfirmRecoverFinal}
      >
        <div className="mt-2 rounded-xl border border-slate-200 bg-[#F5F7FC] p-3 text-xs space-y-1.5">
          {loadingRecoverPreview ? (
            <p className="text-slate-500">Scanning finally accepted teams and email logs...</p>
          ) : recoverPreview ? (
            <div className="grid grid-cols-2 gap-2">
              <div>Finally Accepted Teams: <strong>{recoverPreview.final_accepted_teams_count}</strong></div>
              <div>Already Sent (Skipped): <strong className="text-emerald-700">{recoverPreview.already_sent_count}</strong></div>
              <div>Missing Student Emails: <strong className="text-amber-700">{recoverPreview.missing_student_emails_count}</strong></div>
              <div>Missing Faculty Emails: <strong className="text-amber-700">{recoverPreview.missing_faculty_emails_count}</strong></div>
              <div>Pending in Queue: <strong className="text-[#010D47]">{recoverPreview.pending_existing_count}</strong></div>
              <div>Total to Dispatch: <strong className="text-[#010D47]">{recoverPreview.total_to_process}</strong></div>
            </div>
          ) : (
            <p className="text-rose-600">Unable to load recovery preview. You can still retry.</p>
          )}
        </div>
      </ConfirmDialog>
    </div>
  )
}
