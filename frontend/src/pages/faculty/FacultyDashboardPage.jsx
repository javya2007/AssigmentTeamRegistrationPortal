import { startTransition, useCallback, useDeferredValue, useEffect, useMemo, useRef, useState } from 'react'
import { useLocation } from 'react-router-dom'
import {
  BookOpen,
  CheckCircle2,
  ClipboardEdit,
  Clock,
  Crown,
  ExternalLink,
  Eye,
  EyeOff,
  GraduationCap,
  KeyRound,
  Lock,
  Mail,
  Phone,
  Search,
  ShieldCheck,
  User,
  Users,
  XCircle,
} from 'lucide-react'
import { useAuth } from '../../context/AuthContext'
import { useAutoRefresh } from '../../hooks/useAutoRefresh'
import { api } from '../../services/api'
import AlertBanner from '../../components/AlertBanner'
import AuthorizedImage from '../../components/AuthorizedImage'
import ConfirmDialog from '../../components/ConfirmDialog'

function PasswordChangeForm({ forced = false, onSuccess, onCancel }) {
  const { changeFacultyPassword } = useAuth()
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showCurrent, setShowCurrent] = useState(false)
  const [showNew, setShowNew] = useState(false)
  const [showConfirm, setShowConfirm] = useState(false)
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')
    if (!currentPassword || !newPassword || !confirmPassword) {
      setError('Please complete all password fields.')
      return
    }
    if (newPassword.length < 8) {
      setError('New password must be at least 8 characters long.')
      return
    }
    if (newPassword !== confirmPassword) {
      setError('New password and confirm password do not match.')
      return
    }
    if (newPassword === currentPassword) {
      setError('New password must be different from your current password.')
      return
    }

    setSubmitting(true)
    try {
      await changeFacultyPassword(currentPassword, newPassword, confirmPassword)
      setCurrentPassword('')
      setNewPassword('')
      setConfirmPassword('')
      if (onSuccess) onSuccess()
    } catch (err) {
      setError(err.message || 'Unable to update password.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="rounded-3xl border border-slate-200 bg-white p-6 sm:p-8 shadow-lg">
      <div className="flex items-center gap-3 mb-4">
        <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-[#010D47] text-[#00FFFF]">
          <KeyRound className="h-5 w-5" />
        </div>
        <div>
          <h2 className="text-lg font-extrabold text-[#010D47]">
            {forced ? 'Change Initial Password Required' : 'Change Faculty Password'}
          </h2>
          <p className="text-xs text-slate-500">
            {forced
              ? 'For security, you must replace your temporary initial password before accessing the Faculty Dashboard.'
              : 'Update your personal faculty account password.'}
          </p>
        </div>
      </div>

      {error && (
        <AlertBanner type="error" className="mb-4">
          {error}
        </AlertBanner>
      )}

      <form onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label className="block text-xs font-bold uppercase tracking-wide text-[#010D47] mb-1">
            Current Password
          </label>
          <div className="relative">
            <input
              type={showCurrent ? 'text' : 'password'}
              autoComplete="current-password"
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              placeholder="Enter current password"
              className="w-full rounded-xl border border-slate-300 bg-white px-4 py-2.5 pr-10 text-sm text-[#010D47] focus:border-[#010D47] focus:outline-none focus:ring-2 focus:ring-[#00FFFF]/30"
            />
            <button
              type="button"
              onClick={() => setShowCurrent((v) => !v)}
              className="absolute right-3 top-2.5 text-slate-400 hover:text-[#010D47] cursor-pointer"
              aria-label="Toggle current password visibility"
            >
              {showCurrent ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
            </button>
          </div>
        </div>

        <div>
          <label className="block text-xs font-bold uppercase tracking-wide text-[#010D47] mb-1">
            New Password (min 8 characters)
          </label>
          <div className="relative">
            <input
              type={showNew ? 'text' : 'password'}
              autoComplete="new-password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              placeholder="Enter a strong personal password"
              className="w-full rounded-xl border border-slate-300 bg-white px-4 py-2.5 pr-10 text-sm text-[#010D47] focus:border-[#010D47] focus:outline-none focus:ring-2 focus:ring-[#00FFFF]/30"
            />
            <button
              type="button"
              onClick={() => setShowNew((v) => !v)}
              className="absolute right-3 top-2.5 text-slate-400 hover:text-[#010D47] cursor-pointer"
              aria-label="Toggle new password visibility"
            >
              {showNew ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
            </button>
          </div>
        </div>

        <div>
          <label className="block text-xs font-bold uppercase tracking-wide text-[#010D47] mb-1">
            Confirm New Password
          </label>
          <div className="relative">
            <input
              type={showConfirm ? 'text' : 'password'}
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              placeholder="Re-enter new password"
              className="w-full rounded-xl border border-slate-300 bg-white px-4 py-2.5 pr-10 text-sm text-[#010D47] focus:border-[#010D47] focus:outline-none focus:ring-2 focus:ring-[#00FFFF]/30"
            />
            <button
              type="button"
              onClick={() => setShowConfirm((v) => !v)}
              className="absolute right-3 top-2.5 text-slate-400 hover:text-[#010D47] cursor-pointer"
              aria-label="Toggle confirm password visibility"
            >
              {showConfirm ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3 pt-2">
          <button
            type="submit"
            disabled={submitting}
            className="btn-primary py-2.5 px-5 text-sm"
          >
            {submitting ? 'Updating Password...' : 'Save Password'}
          </button>
          {!forced && onCancel && (
            <button
              type="button"
              onClick={onCancel}
              className="btn-secondary py-2.5 px-5 text-sm"
            >
              Cancel
            </button>
          )}
        </div>
      </form>
    </div>
  )
}

export default function FacultyDashboardPage() {
  const { user } = useAuth()
  const location = useLocation()
  const [dashboard, setDashboard] = useState(null)
  const [myTeams, setMyTeams] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const activeSection = location.pathname.includes('/faculty/profile')
    ? 'profile'
    : location.pathname.includes('/faculty/meetings')
    ? 'meetings'
    : location.pathname.includes('/faculty/weekly-activities')
    ? 'weekly'
    : location.pathname.includes('/faculty/visits')
    ? 'visits'
    : 'teams'

  // Search, filter & evaluation state
  const [teamSearch, setTeamSearch] = useState('')
  const [sizeFilter, setSizeFilter] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [approvalTab, setApprovalTab] = useState('ALL')
  const [approveTarget, setApproveTarget] = useState(null)
  const [rejectTarget, setRejectTarget] = useState(null)
  const [rejectReason, setRejectReason] = useState('')
  const [rejectError, setRejectError] = useState('')
  const [decidingApproval, setDecidingApproval] = useState(false)
  const [finalAcceptTargetYear, setFinalAcceptTargetYear] = useState(null)
  const [finalAccepting, setFinalAccepting] = useState(false)
  const [detailModalTeam, setDetailModalTeam] = useState(null)
  const [titleApproveTarget, setTitleApproveTarget] = useState(null)
  const [titleRejectTarget, setTitleRejectTarget] = useState(null)
  const [titleRejectReason, setTitleRejectReason] = useState('')
  const [titleSuggestions, setTitleSuggestions] = useState('')
  const [titleRejectError, setTitleRejectError] = useState('')
  const [decidingTitle, setDecidingTitle] = useState(false)
  const [clearAllOpen, setClearAllOpen] = useState(false)
  const [clearConfirmText, setClearConfirmText] = useState('')
  const [clearReason, setClearReason] = useState('')
  const [clearError, setClearError] = useState('')
  const [clearingAll, setClearingAll] = useState(false)
  const [weeklyData, setWeeklyData] = useState(null)
  const [academicYearFilter, setAcademicYearFilter] = useState('')
  const [weeklyFormOpen, setWeeklyFormOpen] = useState(false)
  const [editingActivityId, setEditingActivityId] = useState(null)
  const [weeklyForm, setWeeklyForm] = useState({
    team_id: '',
    team_ids: [],
    multi_assign: false,
    week_number: '1',
    title: '',
    description: '',
    expected_work: '',
    requirements: '',
    reference_links: '',
    instructions: '',
    start_date: '',
    due_date: '',
  })
  const [weeklySubTab, setWeeklySubTab] = useState('manage')
  const [weeklyReviewRemarks, setWeeklyReviewRemarks] = useState({})
  const [reviewingActivityId, setReviewingActivityId] = useState(null)
  const [deleteActivityTarget, setDeleteActivityTarget] = useState(null)
  const [savingWeekly, setSavingWeekly] = useState(false)
  const [visitsData, setVisitsData] = useState(null)
  const [meetingFilter, setMeetingFilter] = useState('ALL')
  const [meetingDrafts, setMeetingDrafts] = useState({})
  const [savingMeetingId, setSavingMeetingId] = useState(null)
  const [reviewModalTeam, setReviewModalTeam] = useState(null)
  const [reviewHistoryData, setReviewHistoryData] = useState(null)
  const [loadingReviews, setLoadingReviews] = useState(false)
  const [savingReview, setSavingReview] = useState(false)
  const [reviewForm, setReviewForm] = useState({
    review_stage: 'Review 1',
    review_date: new Date().toISOString().slice(0, 10),
    review_status: 'COMPLETED',
    progress_percentage: '25',
    next_review_date: '',
    faculty_remarks: '',
  })
  const [visitTeamId, setVisitTeamId] = useState('')
  const [visitFile, setVisitFile] = useState(null)
  const [visitRemarks, setVisitRemarks] = useState('')
  const [visitGps, setVisitGps] = useState({ lat: null, lon: null, status: 'UNAVAILABLE' })
  const [capturingGps, setCapturingGps] = useState(false)
  const [uploadingVisit, setUploadingVisit] = useState(false)
  const [editingTeamId, setEditingTeamId] = useState(null)
  const [evalDraft, setEvalDraft] = useState({
    assignment_status: 'SUBMITTED',
    project_title: '',
    submission_url: '',
    evaluation_marks: '',
    evaluation_remarks: '',
  })
  const [savingEval, setSavingEval] = useState(false)

  const mutationLockRef = useRef(false)
  const mutationSeqRef = useRef(0)

  const loadDashboard = useCallback(async ({ silent = false, signal } = {}) => {
    if (!user) {
      if (!silent) setLoading(false)
      return
    }
    const startSeq = mutationSeqRef.current
    if (!silent) {
      setLoading(true)
      setError('')
    }

    try {
      const dashData = await api.getFacultyPortalDashboard(signal ? { signal } : {})
      if (signal?.aborted || mutationSeqRef.current !== startSeq) return
      setDashboard(dashData)
      setError('')
      const resolvedTeams = dashData?.allocated_teams || []
      setMyTeams(resolvedTeams)
      setVisitTeamId((prev) => prev || (resolvedTeams.length > 0 ? String(resolvedTeams[0].team_id) : ''))
    } catch (err) {
      if (signal?.aborted) return
      if (!silent) {
        const msg =
          err?.status >= 500 || err?.status === 0 || err?.status === 408
            ? 'Unable to load faculty data. Please try again.'
            : err?.message || 'Unable to load faculty data. Please try again.'
        setError(msg)
      } else {
        // Re-throw so useAutoRefresh applies exponential backoff and stops after maxRetries
        throw err
      }
    } finally {
      if (!silent && !signal?.aborted) setLoading(false)
    }
  }, [user])

  useEffect(() => {
    const controller = new AbortController()
    loadDashboard({ signal: controller.signal })
    return () => controller.abort()
  }, [loadDashboard])

  useEffect(() => {
    if (!user || activeSection !== 'weekly') return undefined
    const controller = new AbortController()
    api.getFacultyWeeklyActivities('', { signal: controller.signal })
      .then((weeklyRes) => {
        if (!controller.signal.aborted && weeklyRes) setWeeklyData(weeklyRes)
      })
      .catch(() => {})
    return () => controller.abort()
  }, [user, activeSection])

  useEffect(() => {
    if (!user || activeSection !== 'visits') return undefined
    const controller = new AbortController()
    api.getFacultyVisits(academicYearFilter, { signal: controller.signal })
      .then((visitsRes) => {
        if (!controller.signal.aborted && visitsRes) setVisitsData(visitsRes)
      })
      .catch(() => {})
    return () => controller.abort()
  }, [user, activeSection, academicYearFilter])

  const hasUnlinkedProfile = Boolean(dashboard && !dashboard.faculty_profile)

  useAutoRefresh(({ signal }) => loadDashboard({ silent: true, signal }), {
    intervalMs: 45000,
    maxRetries: 3,
    enabled:
      Boolean(user) &&
      activeSection !== 'profile' &&
      !hasUnlinkedProfile &&
      !decidingApproval &&
      !decidingTitle &&
      !finalAccepting &&
      !clearingAll,
  })

  const account = dashboard?.account
  const profile = dashboard?.faculty_profile
  const countValidation = dashboard?.count_validation
  const teams = myTeams ?? dashboard?.allocated_teams ?? []
  const evaluations = dashboard?.evaluations || {}

  const yearCounts = useMemo(() => {
    const counts = { all: teams.length, secondYear: 0, thirdYear: 0, unclassified: 0 }
    for (const t of teams) {
      const yr = t.academic_year || 'Unclassified'
      if (yr === 'Second Year') counts.secondYear += 1
      else if (yr === 'Third Year') counts.thirdYear += 1
      else counts.unclassified += 1
    }
    return counts
  }, [teams])

  const yearFilteredTeams = useMemo(() => {
    if (!academicYearFilter) return teams
    return teams.filter((t) => (t.academic_year || 'Unclassified') === academicYearFilter)
  }, [teams, academicYearFilter])

  const approvalCounts = useMemo(() => {
    const counts = { total: yearFilteredTeams.length, pending: 0, approved: 0, rejected: 0 }
    for (const team of yearFilteredTeams) {
      const st = (team.approval_status || 'PENDING').toUpperCase()
      if (st === 'APPROVED') counts.approved += 1
      else if (st === 'REJECTED') counts.rejected += 1
      else counts.pending += 1
    }
    return counts
  }, [yearFilteredTeams])

  const deferredTeamSearch = useDeferredValue(teamSearch)

  const filteredTeams = useMemo(() => {
    const q = deferredTeamSearch.trim().toLowerCase()
    const secondYearAccepted = Boolean(countValidation?.second_year?.already_final_accepted)
    const thirdYearAccepted = Boolean(countValidation?.third_year?.already_final_accepted)
    const seenIds = new Set()
    return yearFilteredTeams.filter((team) => {
      if (seenIds.has(team.team_id)) return false
      seenIds.add(team.team_id)
      const teamApproval = (team.approval_status || 'PENDING').toUpperCase()
      const teamYear = team.academic_year || 'Unclassified'
      const yearFinalized =
        (teamYear === 'Second Year' && secondYearAccepted) ||
        (teamYear === 'Third Year' && thirdYearAccepted)
      if (yearFinalized && (approvalTab === 'ALL' || approvalTab === 'APPROVED')) {
        if (!team.is_final_accepted || teamApproval !== 'APPROVED') {
          return false
        }
      }
      if (approvalTab !== 'ALL' && teamApproval !== approvalTab) return false
      if (sizeFilter && String(team.team_size) !== sizeFilter) return false
      const ev = evaluations[team.team_id]
      const currentStatus = ev?.assignment_status || 'SUBMITTED'
      if (statusFilter && currentStatus !== statusFilter) return false
      if (!q) return true
      if ((team.team_number || '').toLowerCase().includes(q)) return true
      if ((team.leader_name || '').toLowerCase().includes(q)) return true
      if ((team.leader_registration_number || '').toLowerCase().includes(q)) return true
      return (team.members || []).some(
        (m) =>
          (m.student_name || '').toLowerCase().includes(q) ||
          (m.registration_number || '').toLowerCase().includes(q)
      )
    })
  }, [yearFilteredTeams, countValidation, evaluations, approvalTab, deferredTeamSearch, sizeFilter, statusFilter])

  if (loading && !dashboard) {
    return (
      <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6 lg:px-8">
        <div className="rounded-3xl border border-slate-200 bg-white p-8 shadow-sm space-y-4">
          <div className="skeleton h-8 w-64 rounded-lg" />
          <div className="skeleton h-4 w-96 rounded-md" />
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-5 pt-2">
            {[1, 2, 3, 4, 5].map((i) => (
              <div key={i} className="skeleton h-20 rounded-2xl" />
            ))}
          </div>
        </div>
      </div>
    )
  }

  const handleConfirmApprove = async () => {
    if (!approveTarget || decidingApproval || mutationLockRef.current) return
    const targetTeam = approveTarget
    mutationLockRef.current = true
    mutationSeqRef.current += 1
    setDecidingApproval(true)
    setError('')
    setNotice('')
    try {
      const res = await api.approveFacultyTeam(targetTeam.team_id)
      mutationSeqRef.current += 1
      setMyTeams((prev) =>
        Array.isArray(prev)
          ? prev.map((t) =>
              t.team_id === targetTeam.team_id
                ? {
                    ...t,
                    approval_status: res.approval_status || 'APPROVED',
                    approved_at: res.approved_at || t.approved_at,
                    rejection_reason: null,
                  }
                : t
            )
          : prev
      )
      setApproveTarget(null)
      setNotice(
        `Team ${res.team_number} marked as Faculty Approved. Final confirmation emails will be sent only after final acceptance.`
      )
      void loadDashboard({ silent: true })
    } catch (err) {
      mutationSeqRef.current += 1
      setApproveTarget(null)
      setError(err.message || 'Unable to approve team.')
      if (err?.status === 408) {
        void loadDashboard({ silent: true })
      }
    } finally {
      mutationLockRef.current = false
      setDecidingApproval(false)
    }
  }

  const handleConfirmFinalAccept = async () => {
    if (!finalAcceptTargetYear || finalAccepting || mutationLockRef.current) return
    mutationLockRef.current = true
    mutationSeqRef.current += 1
    setFinalAccepting(true)
    setError('')
    setNotice('')
    try {
      const res = await api.finalAcceptFacultyTeams(finalAcceptTargetYear)
      mutationSeqRef.current += 1
      setFinalAcceptTargetYear(null)
      const baseMsg = res.message || 'Final acceptance completed successfully.'
      const emailInfo =
        typeof res.emails_queued === 'number'
          ? ` Emails queued: ${res.emails_queued} (${res.eligible_student_recipients ?? 0} student(s), ${res.faculty_recipients ?? 0} faculty).`
          : ''
      setNotice(`${baseMsg}${emailInfo}`)
      void loadDashboard({ silent: true })
    } catch (err) {
      mutationSeqRef.current += 1
      setError(err.message || 'Unable to complete final acceptance.')
      setFinalAcceptTargetYear(null)
    } finally {
      mutationLockRef.current = false
      setFinalAccepting(false)
    }
  }

  const handleConfirmReject = async (e) => {
    e.preventDefault()
    if (!rejectTarget || decidingApproval || mutationLockRef.current) return
    const trimmed = rejectReason.trim()
    if (trimmed.length < 5) {
      setRejectError('Please provide a clear rejection reason (at least 5 characters).')
      return
    }
    mutationLockRef.current = true
    mutationSeqRef.current += 1
    const targetTeam = rejectTarget
    setDecidingApproval(true)
    setRejectError('')
    setError('')
    setNotice('')
    try {
      const res = await api.rejectFacultyTeam(targetTeam.team_id, trimmed)
      mutationSeqRef.current += 1
      setMyTeams((prev) =>
        Array.isArray(prev)
          ? prev.map((t) =>
              t.team_id === targetTeam.team_id
                ? {
                    ...t,
                    approval_status: res.approval_status || 'REJECTED',
                    rejected_at: res.rejected_at || t.rejected_at,
                    rejection_reason: res.rejection_reason ?? trimmed,
                  }
                : t
            )
          : prev
      )
      setRejectTarget(null)
      setRejectReason('')
      setNotice(`Team ${res.team_number} marked as Rejected.`)
      void loadDashboard({ silent: true })
    } catch (err) {
      mutationSeqRef.current += 1
      setRejectError(err.message || 'Unable to reject team.')
      if (err?.status === 408) {
        void loadDashboard({ silent: true })
      }
    } finally {
      mutationLockRef.current = false
      setDecidingApproval(false)
    }
  }

  const handleConfirmApproveTitle = async () => {
    if (!titleApproveTarget || decidingTitle || mutationLockRef.current) return
    mutationLockRef.current = true
    mutationSeqRef.current += 1
    const target = titleApproveTarget
    setDecidingTitle(true)
    setError('')
    setNotice('')
    try {
      const res = await api.approveFacultyTeamTitle(target.team_id)
      mutationSeqRef.current += 1
      setTitleApproveTarget(null)
      setMyTeams((prev) =>
        Array.isArray(prev)
          ? prev.map((t) =>
              t.team_id === target.team_id ? { ...t, project_title: res } : t
            )
          : prev
      )
      setNotice(`Approved project title "${res.current_title}" for Team ${target.team_number}.`)
      void loadDashboard({ silent: true })
    } catch (err) {
      mutationSeqRef.current += 1
      setError(err.message || 'Unable to approve project title.')
      setTitleApproveTarget(null)
    } finally {
      mutationLockRef.current = false
      setDecidingTitle(false)
    }
  }

  const handleConfirmRejectTitle = async (e) => {
    e.preventDefault()
    if (!titleRejectTarget || decidingTitle || mutationLockRef.current) return
    const r = titleRejectReason.trim()
    const s = titleSuggestions.trim()
    if (r.length < 5 || s.length < 5) {
      setTitleRejectError('Both rejection reason and faculty suggestions are required (min 5 characters each).')
      return
    }
    mutationLockRef.current = true
    mutationSeqRef.current += 1
    const target = titleRejectTarget
    setDecidingTitle(true)
    setTitleRejectError('')
    setError('')
    setNotice('')
    try {
      const res = await api.rejectFacultyTeamTitle(target.team_id, r, s)
      mutationSeqRef.current += 1
      setTitleRejectTarget(null)
      setTitleRejectReason('')
      setTitleSuggestions('')
      setMyTeams((prev) =>
        Array.isArray(prev)
          ? prev.map((t) =>
              t.team_id === target.team_id ? { ...t, project_title: res } : t
            )
          : prev
      )
      setNotice(`Project title rejected with suggestions for Team ${target.team_number}.`)
      void loadDashboard({ silent: true })
    } catch (err) {
      mutationSeqRef.current += 1
      setTitleRejectError(err.message || 'Unable to reject project title.')
    } finally {
      mutationLockRef.current = false
      setDecidingTitle(false)
    }
  }

  const handleConfirmClearAllTeams = async (e) => {
    e.preventDefault()
    if (clearingAll || mutationLockRef.current) return
    setClearError('')
    setError('')
    setNotice('')
    if (clearConfirmText.trim().toUpperCase() !== 'CLEAR MY TEAMS') {
      setClearError("Please type 'CLEAR MY TEAMS' to confirm.")
      return
    }
    mutationLockRef.current = true
    mutationSeqRef.current += 1
    setClearingAll(true)
    try {
      const res = await api.clearFacultyAssignedTeams(
        clearConfirmText.trim(),
        clearReason.trim() || null
      )
      mutationSeqRef.current += 1
      setClearAllOpen(false)
      setClearConfirmText('')
      setClearReason('')
      setNotice(
        `${res.message} Affected teams: ${(res.affected_team_numbers || []).join(', ') || 'None'}.`
      )
      void loadDashboard({ silent: true })
    } catch (err) {
      mutationSeqRef.current += 1
      setClearError(err.message || 'Unable to clear assigned teams.')
    } finally {
      mutationLockRef.current = false
      setClearingAll(false)
    }
  }

  const handleSaveWeeklyActivity = async (e) => {
    e.preventDefault()
    setError('')
    setNotice('')
    setSavingWeekly(true)
    try {
      if (editingActivityId) {
        await api.updateFacultyWeeklyActivity(editingActivityId, {
          week_number: Number(weeklyForm.week_number),
          title: weeklyForm.title.trim(),
          description: weeklyForm.description.trim(),
          expected_work: weeklyForm.expected_work.trim(),
          requirements: weeklyForm.requirements?.trim() || null,
          reference_links: weeklyForm.reference_links?.trim() || null,
          instructions: weeklyForm.instructions?.trim() || null,
          start_date: weeklyForm.start_date,
          due_date: weeklyForm.due_date,
        })
        setNotice('Weekly activity updated successfully.')
      } else if (weeklyForm.multi_assign && weeklyForm.team_ids.length > 0) {
        await api.createFacultyWeeklyActivitiesBulk({
          team_ids: weeklyForm.team_ids.map(Number),
          week_number: Number(weeklyForm.week_number),
          title: weeklyForm.title.trim(),
          description: weeklyForm.description.trim(),
          expected_work: weeklyForm.expected_work.trim(),
          requirements: weeklyForm.requirements?.trim() || null,
          reference_links: weeklyForm.reference_links?.trim() || null,
          instructions: weeklyForm.instructions?.trim() || null,
          start_date: weeklyForm.start_date,
          due_date: weeklyForm.due_date,
        })
        setNotice(`Assigned weekly activity to ${weeklyForm.team_ids.length} team(s).`)
      } else {
        await api.createFacultyWeeklyActivity({
          team_id: Number(weeklyForm.team_id),
          week_number: Number(weeklyForm.week_number),
          title: weeklyForm.title.trim(),
          description: weeklyForm.description.trim(),
          expected_work: weeklyForm.expected_work.trim(),
          requirements: weeklyForm.requirements?.trim() || null,
          reference_links: weeklyForm.reference_links?.trim() || null,
          instructions: weeklyForm.instructions?.trim() || null,
          start_date: weeklyForm.start_date,
          due_date: weeklyForm.due_date,
        })
        setNotice('Weekly activity created successfully.')
      }
      setWeeklyFormOpen(false)
      setEditingActivityId(null)
      await loadDashboard()
    } catch (err) {
      setError(err.message || 'Unable to save weekly activity.')
    } finally {
      setSavingWeekly(false)
    }
  }

  const handleCaptureGps = () => {
    if (!navigator.geolocation) {
      setVisitGps({ lat: null, lon: null, status: 'UNAVAILABLE' })
      return
    }
    setCapturingGps(true)
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setVisitGps({
          lat: pos.coords.latitude,
          lon: pos.coords.longitude,
          status: 'DEVICE_PROVIDED',
        })
        setCapturingGps(false)
      },
      (err) => {
        setVisitGps({
          lat: null,
          lon: null,
          status: err?.code === 1 ? 'DENIED' : 'UNAVAILABLE',
        })
        setCapturingGps(false)
      },
      { enableHighAccuracy: true, timeout: 10000 }
    )
  }

  const handleUploadVisit = async (e) => {
    e.preventDefault()
    setError('')
    setNotice('')
    if (!visitTeamId || !visitFile) {
      setError('Select an assigned team and a JPEG, PNG, or WebP photograph.')
      return
    }
    const formData = new FormData()
    formData.append('team_id', visitTeamId)
    formData.append('photo', visitFile)
    formData.append('gps_status', visitGps.status)
    if (visitGps.lat !== null && visitGps.lon !== null) {
      formData.append('device_latitude', String(visitGps.lat))
      formData.append('device_longitude', String(visitGps.lon))
    }
    if (visitRemarks.trim()) {
      formData.append('remarks', visitRemarks.trim())
    }
    setUploadingVisit(true)
    try {
      const created = await api.uploadFacultyVisit(formData)
      setVisitFile(null)
      setVisitRemarks('')
      setNotice(`Visit photograph recorded for Team ${created.team_number}.`)
      await loadDashboard()
    } catch (err) {
      setError(err.message || 'Unable to upload visit photograph.')
    } finally {
      setUploadingVisit(false)
    }
  }

  const openEvaluationEditor = (team) => {
    const ev = evaluations[team.team_id]
    setEditingTeamId(team.team_id)
    setEvalDraft({
      assignment_status: ev?.assignment_status || 'SUBMITTED',
      project_title: ev?.project_title || '',
      submission_url: ev?.submission_url || '',
      evaluation_marks:
        ev?.evaluation_marks !== null && ev?.evaluation_marks !== undefined
          ? String(ev.evaluation_marks)
          : '',
      evaluation_remarks: ev?.evaluation_remarks || '',
    })
  }

  const openTeamReviews = async (team) => {
    setReviewModalTeam(team)
    setLoadingReviews(true)
    setError('')
    try {
      const res = await api.getFacultyTeamReviews(team.team_id)
      setReviewHistoryData(res)
    } catch (err) {
      setError(err.message || 'Unable to load project reviews.')
    } finally {
      setLoadingReviews(false)
    }
  }

  const handleSubmitReview = async (e) => {
    e.preventDefault()
    if (!reviewModalTeam) return
    setSavingReview(true)
    setError('')
    setNotice('')
    try {
      await api.submitFacultyTeamReview(reviewModalTeam.team_id, {
        review_stage: reviewForm.review_stage,
        review_date: reviewForm.review_date,
        review_status: reviewForm.review_status,
        progress_percentage: Number(reviewForm.progress_percentage),
        next_review_date: reviewForm.next_review_date || null,
        faculty_remarks: reviewForm.faculty_remarks.trim(),
      })
      setNotice(`Project review recorded for Team ${reviewModalTeam.team_number}.`)
      setReviewForm((f) => ({ ...f, faculty_remarks: '' }))
      const refreshed = await api.getFacultyTeamReviews(reviewModalTeam.team_id)
      setReviewHistoryData(refreshed)
    } catch (err) {
      setError(err.message || 'Unable to record project review.')
    } finally {
      setSavingReview(false)
    }
  }

  const handleSaveEvaluation = async (e, teamId) => {
    e.preventDefault()
    setError('')
    setNotice('')
    setSavingEval(true)
    try {
      const payload = {
        assignment_status: evalDraft.assignment_status,
        project_title: evalDraft.project_title.trim() || null,
        submission_url: evalDraft.submission_url.trim() || null,
        evaluation_marks:
          evalDraft.evaluation_marks !== ''
            ? Number(evalDraft.evaluation_marks)
            : null,
        evaluation_remarks: evalDraft.evaluation_remarks.trim() || null,
      }
      const updated = await api.updateFacultyTeamEvaluation(teamId, payload)
      setDashboard((prev) =>
        prev
          ? {
              ...prev,
              evaluations: {
                ...(prev.evaluations || {}),
                [teamId]: updated,
              },
            }
          : prev
      )
      setEditingTeamId(null)
      setNotice('Team evaluation updated successfully.')
    } catch (err) {
      setError(err.message || 'Failed to update evaluation.')
    } finally {
      setSavingEval(false)
    }
  }

  return (
    <div className="mx-auto max-w-6xl px-4 py-6 sm:px-6 lg:px-8 space-y-6">
      {notice && <AlertBanner type="success">{notice}</AlertBanner>}
      {error && (
        <AlertBanner type="error">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span>{error}</span>
            <button
              type="button"
              onClick={() => loadDashboard()}
              className="rounded-lg bg-red-600 px-3 py-1 text-xs font-bold text-white hover:bg-red-700 cursor-pointer"
            >
              Retry
            </button>
          </div>
        </AlertBanner>
      )}
      {dashboard && !profile && (
        <AlertBanner type="warning">
          Your faculty profile is not linked. Please contact the administrator.
        </AlertBanner>
      )}

      {/* Faculty Profile Header */}
      <div className="rounded-3xl border border-slate-200 bg-white shadow-sm overflow-hidden">
        <div className="bg-[#010D47] px-6 py-6 text-white sm:px-8 border-b border-[#00FFFF]/25">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-center gap-3.5">
              <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-white/10 text-[#00FFFF]">
                <GraduationCap className="h-6 w-6" />
              </div>
              <div>
                <p className="text-xs font-mono font-bold text-[#00FFFF]">
                  {profile
                    ? `${profile.faculty_code} • ${profile.department}`
                    : 'RGMCET CSE Faculty'}
                </p>
                <h1 className="text-xl sm:text-2xl font-extrabold text-white">
                  {account?.faculty_name || user?.name}
                </h1>
                <p className="text-xs sm:text-sm text-slate-200">
                  {[account?.username || user?.identifier, profile?.designation]
                    .filter(Boolean)
                    .join(' • ')}
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              <span
                className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-bold ${
                  dashboard?.faculty_selection_status === 'STOPPED'
                    ? 'bg-red-500/20 border-red-400/40 text-red-200'
                    : 'bg-cyan-500/20 border-cyan-400/40 text-cyan-200'
                }`}
              >
                Selection Server: {dashboard?.faculty_selection_status || 'RUNNING'}
              </span>
              <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-500/20 border border-emerald-400/40 px-3 py-1 text-xs font-bold text-emerald-200">
                <ShieldCheck className="h-3.5 w-3.5" />
                Role: {account?.role || 'faculty'}
              </span>
            </div>
          </div>
        </div>

        {profile?.subjects_assigned && (
          <div className="p-5 sm:p-6 space-y-5">
            <div className="rounded-2xl border border-slate-200 bg-slate-50/70 p-4 text-xs text-slate-700 flex items-start gap-2.5">
              <BookOpen className="h-4 w-4 text-[#FF6600] shrink-0 mt-0.5" />
              <div>
                <span className="font-bold text-[#010D47]">Subjects Handled: </span>
                {profile.subjects_assigned}
                {profile.section ? ` (Section: ${profile.section})` : ''}
              </div>
            </div>
          </div>
        )}
      </div>

      {activeSection !== 'profile' && (
        <div className="rounded-2xl border border-slate-200 bg-white px-4 py-3 shadow-sm flex flex-wrap items-center justify-between gap-3">
          <span className="text-xs font-extrabold uppercase tracking-wide text-[#010D47]">
            Academic Year Filter
          </span>
          <div className="flex flex-wrap gap-2">
            {[
              { key: '', label: `All Years (${dashboard ? yearCounts.all : '—'})` },
              { key: 'Second Year', label: `Second Year · 25CSE (${dashboard ? yearCounts.secondYear : '—'})` },
              { key: 'Third Year', label: `Third Year · 24CSE (${dashboard ? yearCounts.thirdYear : '—'})` },
              ...(dashboard && yearCounts.unclassified > 0
                ? [{ key: 'Unclassified', label: `Unclassified (${yearCounts.unclassified})` }]
                : []),
            ].map((item) => (
              <button
                key={item.key || 'ALL'}
                type="button"
                onClick={() => startTransition(() => setAcademicYearFilter(item.key))}
                className={`rounded-xl px-3 py-1.5 text-xs font-bold transition cursor-pointer ${
                  academicYearFilter === item.key
                    ? 'bg-[#010D47] text-white shadow-sm'
                    : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
                }`}
              >
                {item.label}
              </button>
            ))}
          </div>
        </div>
      )}

      {activeSection === 'profile' && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <div className="rounded-3xl border border-slate-200 bg-white p-6 sm:p-8 shadow-sm space-y-5">
            <div className="flex items-center gap-3">
              <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-[#010D47] text-[#00FFFF]">
                <User className="h-5 w-5" />
              </div>
              <div>
                <h2 className="text-lg font-extrabold text-[#010D47]">
                  Faculty Profile
                </h2>
                <p className="text-xs text-slate-500">
                  Read-only account details managed by the portal administrator.
                </p>
              </div>
            </div>

            <div className="space-y-3 text-sm">
              <div>
                <label className="block text-[11px] font-bold uppercase text-slate-500 mb-1">
                  Faculty Name
                </label>
                <input
                  type="text"
                  readOnly
                  value={account?.faculty_name || user?.name || ''}
                  className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-sm font-semibold text-[#010D47]"
                />
              </div>
              <div>
                <label className="block text-[11px] font-bold uppercase text-slate-500 mb-1">
                  Registered Email
                </label>
                <input
                  type="email"
                  readOnly
                  value={account?.username || user?.identifier || ''}
                  className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 font-mono text-sm text-[#010D47]"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-[11px] font-bold uppercase text-slate-500 mb-1">
                    Designation
                  </label>
                  <input
                    type="text"
                    readOnly
                    value={account?.designation || profile?.designation || 'Faculty'}
                    className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-sm text-slate-700"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-bold uppercase text-slate-500 mb-1">
                    Account Status
                  </label>
                  <input
                    type="text"
                    readOnly
                    value={account?.is_active !== false ? 'Active' : 'Inactive'}
                    className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-sm font-semibold text-emerald-700"
                  />
                </div>
              </div>
            </div>
          </div>

          <PasswordChangeForm
            onSuccess={() => {
              setNotice('Password changed successfully. Your session remains active.')
            }}
          />
        </div>
      )}

      {/* Student Meeting Tracking Section */}
      {activeSection === 'meetings' && (() => {
        const meetingCounts = {
          confirmed: yearFilteredTeams.filter((t) => t.meeting_confirmed_by_student).length,
          notConfirmed: yearFilteredTeams.filter((t) => !t.meeting_confirmed_by_student).length,
          awaiting: yearFilteredTeams.filter(
            (t) => (t.faculty_meeting_status || 'AWAITING_VERIFICATION') === 'AWAITING_VERIFICATION'
          ).length,
          completed: yearFilteredTeams.filter((t) => t.faculty_meeting_status === 'COMPLETED').length,
          notCompleted: yearFilteredTeams.filter((t) => t.faculty_meeting_status === 'NOT_COMPLETED').length,
        }
        const visibleMeetingTeams = yearFilteredTeams.filter((t) => {
          const ms = t.faculty_meeting_status || 'AWAITING_VERIFICATION'
          if (meetingFilter === 'CONFIRMED') return Boolean(t.meeting_confirmed_by_student)
          if (meetingFilter === 'NOT_CONFIRMED') return !t.meeting_confirmed_by_student
          if (meetingFilter === 'AWAITING') return ms === 'AWAITING_VERIFICATION'
          if (meetingFilter === 'COMPLETED') return ms === 'COMPLETED'
          if (meetingFilter === 'NOT_COMPLETED') return ms === 'NOT_COMPLETED'
          return true
        })

        const getDraft = (t) =>
          meetingDrafts[t.team_id] || {
            meeting_date: t.faculty_meeting_date || new Date().toISOString().slice(0, 10),
            next_meeting_date: t.next_meeting_date || '',
            remarks: t.faculty_meeting_remarks || '',
          }

        const handleSaveMeeting = async (t, statusVal) => {
          const d = getDraft(t)
          setSavingMeetingId(t.team_id)
          setError('')
          setNotice('')
          try {
            const res = await api.verifyFacultyTeamMeeting(t.team_id, {
              status: statusVal,
              meeting_date: d.meeting_date || null,
              next_meeting_date: d.next_meeting_date || null,
              remarks: d.remarks?.trim() || null,
            })
            setNotice(res.message)
            await loadDashboard()
          } catch (err) {
            setError(err.message || 'Unable to update meeting verification.')
          } finally {
            setSavingMeetingId(null)
          }
        }

        return (
          <div className="rounded-3xl border border-slate-200 bg-white p-5 sm:p-6 shadow-sm space-y-5">
            <div>
              <h2 className="text-base sm:text-lg font-extrabold text-[#010D47]">
                Student Meeting Tracking
              </h2>
              <p className="text-xs text-slate-500">
                Compare student-reported meeting confirmations with your actual faculty verification.
              </p>
            </div>

            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              {[
                { label: 'Confirmed by Student', val: meetingCounts.confirmed, tone: 'bg-blue-50 border-blue-200 text-blue-800' },
                { label: 'Not Confirmed', val: meetingCounts.notConfirmed, tone: 'bg-slate-50 border-slate-200 text-slate-700' },
                { label: 'Awaiting Verification', val: meetingCounts.awaiting, tone: 'bg-amber-50 border-amber-200 text-amber-800' },
                { label: 'Verified Completed', val: meetingCounts.completed, tone: 'bg-emerald-50 border-emerald-200 text-emerald-800' },
              ].map((c) => (
                <div key={c.label} className={`rounded-2xl border p-3.5 text-center ${c.tone}`}>
                  <p className="text-[11px] font-bold uppercase opacity-80">{c.label}</p>
                  <p className="mt-1 text-xl font-black">{c.val}</p>
                </div>
              ))}
            </div>

            <div className="flex flex-wrap gap-2 border-b border-slate-200 pb-3">
              {[
                { key: 'ALL', label: `All (${yearFilteredTeams.length})` },
                { key: 'CONFIRMED', label: `Confirmed by Student (${meetingCounts.confirmed})` },
                { key: 'NOT_CONFIRMED', label: `Not Confirmed (${meetingCounts.notConfirmed})` },
                { key: 'AWAITING', label: `Awaiting Verification (${meetingCounts.awaiting})` },
                { key: 'COMPLETED', label: `Verified Completed (${meetingCounts.completed})` },
                { key: 'NOT_COMPLETED', label: `Not Completed (${meetingCounts.notCompleted})` },
              ].map((tab) => (
                <button
                  key={tab.key}
                  type="button"
                  onClick={() => startTransition(() => setMeetingFilter(tab.key))}
                  className={`rounded-xl px-3 py-1.5 text-xs font-bold transition cursor-pointer ${
                    meetingFilter === tab.key
                      ? 'bg-[#010D47] text-white'
                      : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            {visibleMeetingTeams.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-slate-300 bg-slate-50 p-6 text-center text-xs text-slate-500">
                No teams match this meeting tracking filter.
              </div>
            ) : (
              <div className="space-y-4">
                {visibleMeetingTeams.map((t) => {
                  const d = getDraft(t)
                  const ms = t.faculty_meeting_status || 'AWAITING_VERIFICATION'
                  const busy = savingMeetingId === t.team_id
                  return (
                    <div
                      key={t.team_id}
                      className="rounded-2xl border border-slate-200 bg-slate-50/70 p-4 space-y-3"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="rounded-lg bg-[#010D47] px-2.5 py-1 font-mono text-xs font-bold text-[#00FFFF]">
                            {t.team_number}
                          </span>
                          <span className="text-xs font-bold text-[#010D47]">
                            {t.leader_name} ({t.leader_registration_number})
                          </span>
                          <span
                            className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${
                              t.meeting_confirmed_by_student
                                ? 'bg-blue-100 text-blue-800'
                                : 'bg-slate-200 text-slate-700'
                            }`}
                          >
                            {t.meeting_confirmed_by_student
                              ? 'Student Confirmed Meeting'
                              : 'Student Not Confirmed'}
                          </span>
                          <span
                            className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${
                              ms === 'COMPLETED'
                                ? 'bg-emerald-100 text-emerald-800'
                                : ms === 'NOT_COMPLETED'
                                ? 'bg-red-100 text-red-800'
                                : 'bg-amber-100 text-amber-800'
                            }`}
                          >
                            Faculty: {ms.replace('_', ' ')}
                          </span>
                        </div>
                        {t.meeting_confirmed_at && (
                          <span className="text-[11px] text-slate-500">
                            Confirmed: {new Date(t.meeting_confirmed_at).toLocaleString()}
                          </span>
                        )}
                      </div>

                      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                        <div>
                          <label className="block text-[11px] font-bold uppercase text-slate-600 mb-1">
                            Meeting Date
                          </label>
                          <input
                            type="date"
                            value={d.meeting_date}
                            onChange={(e) =>
                              setMeetingDrafts((prev) => ({
                                ...prev,
                                [t.team_id]: { ...d, meeting_date: e.target.value },
                              }))
                            }
                            className="w-full rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-xs"
                          />
                        </div>
                        <div>
                          <label className="block text-[11px] font-bold uppercase text-slate-600 mb-1">
                            Next Meeting Date
                          </label>
                          <input
                            type="date"
                            value={d.next_meeting_date}
                            onChange={(e) =>
                              setMeetingDrafts((prev) => ({
                                ...prev,
                                [t.team_id]: { ...d, next_meeting_date: e.target.value },
                              }))
                            }
                            className="w-full rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-xs"
                          />
                        </div>
                        <div>
                          <label className="block text-[11px] font-bold uppercase text-slate-600 mb-1">
                            Meeting Remarks
                          </label>
                          <input
                            type="text"
                            value={d.remarks}
                            onChange={(e) =>
                              setMeetingDrafts((prev) => ({
                                ...prev,
                                [t.team_id]: { ...d, remarks: e.target.value },
                              }))
                            }
                            placeholder="Discussion notes or action items..."
                            className="w-full rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-xs"
                          />
                        </div>
                      </div>

                      <div className="flex flex-wrap items-center gap-2">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => handleSaveMeeting(t, 'COMPLETED')}
                          className="rounded-xl bg-emerald-600 px-3.5 py-1.5 text-xs font-bold text-white hover:bg-emerald-700 disabled:opacity-60 cursor-pointer"
                        >
                          {busy ? 'Saving...' : 'Mark Meeting Completed'}
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => handleSaveMeeting(t, 'NOT_COMPLETED')}
                          className="rounded-xl bg-red-600 px-3.5 py-1.5 text-xs font-bold text-white hover:bg-red-700 disabled:opacity-60 cursor-pointer"
                        >
                          Mark Meeting Not Completed
                        </button>
                      </div>
                    </div>
                  )
                })}
              </div>
            )}
          </div>
        )
      })()}

      {/* Weekly Activities Management & Reviews Section */}
      {activeSection === 'weekly' && (() => {
        const allActs = weeklyData?.activities || []
        const visibleActs = academicYearFilter
          ? allActs.filter((a) => (a.academic_year || 'Unclassified') === academicYearFilter)
          : allActs
        const approvedTeams = teams.filter((t) => (t.approval_status || '').toUpperCase() === 'APPROVED')
        const submittedActs = visibleActs.filter((a) =>
          ['SUBMITTED', 'UNDER_REVIEW', 'REVISION_REQUIRED', 'COMPLETED'].includes(a.current_status)
        )
        const wCompleted = visibleActs.filter((a) => a.current_status === 'COMPLETED').length
        const wInProgress = visibleActs.filter((a) => a.current_status === 'IN_PROGRESS').length
        const wNotStarted = visibleActs.filter((a) => a.current_status === 'NOT_STARTED').length
        const wOverdue = visibleActs.filter((a) => a.is_overdue).length

        const handleDeleteWeeklyActivity = async () => {
          if (!deleteActivityTarget) return
          try {
            const res = await api.deleteFacultyWeeklyActivity(deleteActivityTarget.id)
            setNotice(res.message)
            setDeleteActivityTarget(null)
            await loadDashboard()
          } catch (err) {
            setError(err.message || 'Unable to delete weekly activity.')
            setDeleteActivityTarget(null)
          }
        }

        const handleReviewWeekly = async (act, decision) => {
          const remarks = (weeklyReviewRemarks[act.id] || '').trim()
          if (decision === 'REQUEST_REVISION' && remarks.length < 3) {
            setError('Please enter faculty remarks explaining what needs improvement before requesting revision.')
            return
          }
          setReviewingActivityId(act.id)
          setError('')
          setNotice('')
          try {
            await api.reviewFacultyWeeklyActivity(act.id, {
              decision,
              faculty_remarks: remarks || null,
              lock_submission: decision === 'COMPLETE' || decision === 'APPROVE',
            })
            setNotice(`Weekly activity Week ${act.week_number} (${act.team_number}) updated (${decision}).`)
            await loadDashboard()
          } catch (err) {
            setError(err.message || 'Unable to submit activity review.')
          } finally {
            setReviewingActivityId(null)
          }
        }

        return (
          <div className="rounded-3xl border border-slate-200 bg-white p-5 sm:p-6 shadow-sm space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-base sm:text-lg font-extrabold text-[#010D47]">
                  {weeklySubTab === 'reviews' ? 'Weekly Activity Reviews' : 'Weekly Activity Management'}
                </h2>
                <p className="text-xs text-slate-500">
                  Assign weekly milestones to approved teams, review submissions, and track Second Year &amp; Third Year completion.
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => startTransition(() => setWeeklySubTab('manage'))}
                  className={`rounded-xl px-3 py-2 text-xs font-bold cursor-pointer ${
                    weeklySubTab === 'manage' ? 'bg-[#010D47] text-white' : 'bg-slate-100 text-slate-700'
                  }`}
                >
                  Manage Activities ({visibleActs.length})
                </button>
                <button
                  type="button"
                  onClick={() => startTransition(() => setWeeklySubTab('reviews'))}
                  className={`rounded-xl px-3 py-2 text-xs font-bold cursor-pointer ${
                    weeklySubTab === 'reviews' ? 'bg-[#010D47] text-white' : 'bg-slate-100 text-slate-700'
                  }`}
                >
                  Weekly Activity Reviews ({submittedActs.length})
                </button>
                <button
                  type="button"
                  disabled={approvedTeams.length === 0}
                  onClick={() => {
                    setWeeklySubTab('manage')
                    setEditingActivityId(null)
                    setWeeklyForm({
                      team_id: approvedTeams[0] ? String(approvedTeams[0].team_id) : '',
                      team_ids: [],
                      multi_assign: false,
                      week_number: '1',
                      title: '',
                      description: '',
                      expected_work: '',
                      requirements: '',
                      reference_links: '',
                      instructions: '',
                      start_date: new Date().toISOString().slice(0, 10),
                      due_date: new Date().toISOString().slice(0, 10),
                    })
                    setWeeklyFormOpen((v) => !v)
                  }}
                  className="btn-primary py-2 px-4 text-xs disabled:opacity-50"
                >
                  {weeklyFormOpen ? 'Close Form' : 'Create Activity'}
                </button>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
              {[
                { label: 'Total Assigned', val: visibleActs.length, tone: 'bg-[#F5F7FC] border-slate-200 text-[#010D47]' },
                { label: 'Completed', val: wCompleted, tone: 'bg-emerald-50 border-emerald-200 text-emerald-800' },
                { label: 'In Progress', val: wInProgress, tone: 'bg-blue-50 border-blue-200 text-blue-800' },
                { label: 'Not Started', val: wNotStarted, tone: 'bg-amber-50 border-amber-200 text-amber-800' },
                { label: 'Overdue', val: wOverdue, tone: 'bg-red-50 border-red-200 text-red-800' },
              ].map((c) => (
                <div key={c.label} className={`rounded-2xl border p-3.5 text-center ${c.tone}`}>
                  <p className="text-[11px] font-bold uppercase opacity-80">{c.label}</p>
                  <p className="mt-1 text-2xl font-black">{c.val}</p>
                </div>
              ))}
            </div>

            {weeklyFormOpen && (
              <form
                onSubmit={handleSaveWeeklyActivity}
                className="rounded-2xl border border-slate-200 bg-slate-50 p-4 space-y-3"
              >
                {!editingActivityId && (
                  <label className="inline-flex items-center gap-2 text-xs font-bold text-[#010D47] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={weeklyForm.multi_assign}
                      onChange={(e) => setWeeklyForm((f) => ({ ...f, multi_assign: e.target.checked }))}
                    />
                    Assign the same activity to multiple approved teams
                  </label>
                )}

                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  {weeklyForm.multi_assign && !editingActivityId ? (
                    <div className="sm:col-span-2 lg:col-span-4">
                      <label className="block text-[11px] font-bold uppercase text-slate-600 mb-1">
                        Select Approved Teams *
                      </label>
                      <div className="flex flex-wrap gap-2 rounded-xl border border-slate-300 bg-white p-2.5">
                        {approvedTeams.map((t) => {
                          const checked = weeklyForm.team_ids.includes(t.team_id)
                          return (
                            <label key={t.team_id} className="inline-flex items-center gap-1.5 rounded-lg bg-slate-50 px-2.5 py-1 text-xs font-semibold cursor-pointer">
                              <input
                                type="checkbox"
                                checked={checked}
                                onChange={(e) =>
                                  setWeeklyForm((f) => ({
                                    ...f,
                                    team_ids: e.target.checked
                                      ? [...f.team_ids, t.team_id]
                                      : f.team_ids.filter((id) => id !== t.team_id),
                                  }))
                                }
                              />
                              {t.team_number} ({t.academic_year})
                            </label>
                          )
                        })}
                      </div>
                    </div>
                  ) : (
                    <div>
                      <label className="block text-[11px] font-bold uppercase text-slate-600 mb-1">
                        Select Team Number (Approved) *
                      </label>
                      <select
                        required
                        disabled={Boolean(editingActivityId)}
                        value={weeklyForm.team_id}
                        onChange={(e) => setWeeklyForm((f) => ({ ...f, team_id: e.target.value }))}
                        className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs disabled:bg-slate-100"
                      >
                        {approvedTeams.map((t) => (
                          <option key={t.team_id} value={String(t.team_id)}>
                            {t.team_number} ({t.academic_year || 'Unclassified'})
                          </option>
                        ))}
                      </select>
                    </div>
                  )}
                  <div>
                    <label className="block text-[11px] font-bold uppercase text-slate-600 mb-1">
                      Week Number (1–52) *
                    </label>
                    <input
                      type="number"
                      min="1"
                      max="52"
                      required
                      value={weeklyForm.week_number}
                      onChange={(e) => setWeeklyForm((f) => ({ ...f, week_number: e.target.value }))}
                      className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-bold uppercase text-slate-600 mb-1">
                      Start Date *
                    </label>
                    <input
                      type="date"
                      required
                      value={weeklyForm.start_date}
                      onChange={(e) => setWeeklyForm((f) => ({ ...f, start_date: e.target.value }))}
                      className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-bold uppercase text-slate-600 mb-1">
                      Due Date *
                    </label>
                    <input
                      type="date"
                      required
                      value={weeklyForm.due_date}
                      onChange={(e) => setWeeklyForm((f) => ({ ...f, due_date: e.target.value }))}
                      className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
                    />
                  </div>
                  <div className="sm:col-span-2">
                    <label className="block text-[11px] font-bold uppercase text-slate-600 mb-1">
                      Activity Title *
                    </label>
                    <input
                      type="text"
                      required
                      value={weeklyForm.title}
                      onChange={(e) => setWeeklyForm((f) => ({ ...f, title: e.target.value }))}
                      placeholder="e.g., Literature Survey & Architecture"
                      className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
                    />
                  </div>
                  <div className="sm:col-span-2">
                    <label className="block text-[11px] font-bold uppercase text-slate-600 mb-1">
                      Expected Deliverables *
                    </label>
                    <input
                      type="text"
                      required
                      value={weeklyForm.expected_work}
                      onChange={(e) => setWeeklyForm((f) => ({ ...f, expected_work: e.target.value }))}
                      placeholder="e.g., Summary PDF + ER Diagram"
                      className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
                    />
                  </div>
                  <div className="sm:col-span-2">
                    <label className="block text-[11px] font-bold uppercase text-slate-600 mb-1">
                      Activity Description *
                    </label>
                    <textarea
                      rows={2}
                      required
                      value={weeklyForm.description}
                      onChange={(e) => setWeeklyForm((f) => ({ ...f, description: e.target.value }))}
                      className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
                    />
                  </div>
                  <div className="sm:col-span-2">
                    <label className="block text-[11px] font-bold uppercase text-slate-600 mb-1">
                      Activity Requirements
                    </label>
                    <textarea
                      rows={2}
                      value={weeklyForm.requirements}
                      onChange={(e) => setWeeklyForm((f) => ({ ...f, requirements: e.target.value }))}
                      className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
                    />
                  </div>
                  <div className="sm:col-span-2">
                    <label className="block text-[11px] font-bold uppercase text-slate-600 mb-1">
                      Instructions for Students
                    </label>
                    <input
                      type="text"
                      value={weeklyForm.instructions}
                      onChange={(e) => setWeeklyForm((f) => ({ ...f, instructions: e.target.value }))}
                      className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
                    />
                  </div>
                  <div className="sm:col-span-2">
                    <label className="block text-[11px] font-bold uppercase text-slate-600 mb-1">
                      Reference Links (Optional)
                    </label>
                    <input
                      type="text"
                      value={weeklyForm.reference_links}
                      onChange={(e) => setWeeklyForm((f) => ({ ...f, reference_links: e.target.value }))}
                      placeholder="https://..."
                      className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
                    />
                  </div>
                </div>
                <div className="flex justify-end">
                  <button
                    type="submit"
                    disabled={savingWeekly}
                    className="btn-primary py-2 px-5 text-xs"
                  >
                    {savingWeekly ? 'Saving...' : editingActivityId ? 'Update Activity' : 'Create Activity'}
                  </button>
                </div>
              </form>
            )}

            {weeklySubTab === 'reviews' ? (
              submittedActs.length === 0 ? (
                <div className="rounded-2xl border border-dashed border-slate-300 bg-slate-50 p-8 text-center text-sm text-slate-500">
                  No student weekly activity submissions yet.
                </div>
              ) : (
                <div className="space-y-3">
                  {submittedActs.map((act) => {
                    const busy = reviewingActivityId === act.id
                    return (
                      <div key={act.id} className="rounded-2xl border border-slate-200 bg-[#F5F7FC]/70 p-4 space-y-2.5 text-xs">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="rounded-lg bg-[#010D47] px-2.5 py-0.5 font-mono font-bold text-[#00FFFF]">
                              {act.team_number}
                            </span>
                            <span className="rounded-full bg-orange-100 px-2.5 py-0.5 font-bold text-orange-800">
                              Week {act.week_number}
                            </span>
                            <span className="font-extrabold text-[#010D47]">{act.title}</span>
                          </div>
                          <span className="rounded-full bg-white border border-slate-200 px-2.5 py-0.5 font-bold text-[#010D47]">
                            {act.current_status.replace(/_/g, ' ')}
                          </span>
                        </div>
                        {act.work_summary && <p><strong>Progress:</strong> {act.work_summary}</p>}
                        {act.work_completed && <p><strong>Work Completed:</strong> {act.work_completed}</p>}
                        <div className="flex flex-wrap gap-3">
                          {act.github_url && (
                            <a href={act.github_url} target="_blank" rel="noreferrer" className="font-bold text-blue-700 underline">
                              GitHub URL
                            </a>
                          )}
                          {act.deployment_url && (
                            <a href={act.deployment_url} target="_blank" rel="noreferrer" className="font-bold text-blue-700 underline">
                              Deployment URL
                            </a>
                          )}
                          {act.attachments?.map((att) => (
                            <span key={att.id} className="rounded-lg bg-white border border-slate-200 px-2 py-0.5 font-semibold">
                              {att.attachment_kind}: {att.file_name}
                            </span>
                          ))}
                        </div>
                        <div className="grid grid-cols-1 gap-2 sm:grid-cols-3 items-center pt-1">
                          <input
                            type="text"
                            value={weeklyReviewRemarks[act.id] ?? act.faculty_remarks ?? ''}
                            onChange={(e) =>
                              setWeeklyReviewRemarks((prev) => ({ ...prev, [act.id]: e.target.value }))
                            }
                            placeholder="Review remarks (required for revision)..."
                            className="sm:col-span-2 rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-xs"
                          />
                          <div className="flex flex-wrap gap-1.5">
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => handleReviewWeekly(act, 'APPROVE')}
                              className="rounded-xl bg-emerald-600 px-3 py-1.5 font-bold text-white hover:bg-emerald-700 cursor-pointer"
                            >
                              Approve
                            </button>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => handleReviewWeekly(act, 'REQUEST_REVISION')}
                              className="rounded-xl bg-red-600 px-3 py-1.5 font-bold text-white hover:bg-red-700 cursor-pointer"
                            >
                              Request Revision
                            </button>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => handleReviewWeekly(act, 'COMPLETE')}
                              className="rounded-xl bg-[#010D47] px-3 py-1.5 font-bold text-white cursor-pointer"
                            >
                              Mark Completed
                            </button>
                          </div>
                        </div>
                      </div>
                    )
                  })}
                </div>
              )
            ) : visibleActs.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-slate-300 bg-slate-50 p-8 text-center text-sm text-slate-500">
                No weekly activities found. Click <strong>Create Activity</strong> to assign one.
              </div>
            ) : (
              <div className="space-y-3">
                {visibleActs.map((act) => (
                  <div
                    key={act.id}
                    className="rounded-2xl border border-slate-200 bg-[#F5F7FC]/60 p-4 space-y-2 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="rounded-lg bg-[#010D47] px-2.5 py-0.5 font-mono font-bold text-[#00FFFF]">
                          {act.team_number}
                        </span>
                        <span className="rounded-full bg-cyan-100 px-2.5 py-0.5 font-bold text-cyan-900">
                          {act.academic_year}
                        </span>
                        <span className="rounded-full bg-orange-100 px-2.5 py-0.5 font-bold text-orange-800">
                          Week {act.week_number}
                        </span>
                        <span
                          className={`rounded-full px-2.5 py-0.5 font-bold ${
                            act.current_status === 'COMPLETED'
                              ? 'bg-emerald-100 text-emerald-800'
                              : act.current_status === 'IN_PROGRESS'
                              ? 'bg-blue-100 text-blue-800'
                              : act.current_status === 'SUBMITTED'
                              ? 'bg-orange-100 text-orange-800'
                              : act.current_status === 'REVISION_REQUIRED'
                              ? 'bg-red-100 text-red-800'
                              : 'bg-amber-100 text-amber-800'
                          }`}
                        >
                          {act.current_status.replace(/_/g, ' ')}
                        </span>
                        {act.is_overdue && (
                          <span className="rounded-full bg-red-100 px-2.5 py-0.5 font-bold text-red-800">
                            OVERDUE
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => startTransition(() => setWeeklySubTab('reviews'))}
                          className="rounded-xl border border-slate-300 bg-white px-3 py-1 font-bold text-[#010D47] hover:bg-slate-100 cursor-pointer"
                        >
                          View Submissions
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setEditingActivityId(act.id)
                            setWeeklyForm({
                              team_id: String(act.team_id),
                              team_ids: [],
                              multi_assign: false,
                              week_number: String(act.week_number),
                              title: act.title,
                              description: act.description,
                              expected_work: act.expected_work,
                              requirements: act.requirements || '',
                              reference_links: act.reference_links || '',
                              instructions: act.instructions || '',
                              start_date: act.start_date,
                              due_date: act.due_date,
                            })
                            setWeeklyFormOpen(true)
                          }}
                          className="rounded-xl border border-slate-300 bg-white px-3 py-1 font-bold text-[#010D47] hover:bg-slate-100 cursor-pointer"
                        >
                          Update Activity
                        </button>
                        <button
                          type="button"
                          onClick={() => setDeleteActivityTarget(act)}
                          className="rounded-xl border border-red-200 bg-red-50 px-3 py-1 font-bold text-red-700 hover:bg-red-100 cursor-pointer"
                        >
                          Delete Activity
                        </button>
                      </div>
                    </div>
                    <p className="text-sm font-extrabold text-[#010D47]">{act.title}</p>
                    <p className="text-slate-700">{act.description}</p>
                    <p className="text-slate-600">
                      <strong>Expected Deliverables:</strong> {act.expected_work}
                    </p>
                    <p className="text-slate-500">
                      Start: {act.start_date} • Due: {act.due_date}
                      {act.work_summary ? ` • Latest Summary: "${act.work_summary}" (by ${act.submitted_by})` : ''}
                    </p>
                  </div>
                ))}
              </div>
            )}

            <ConfirmDialog
              open={Boolean(deleteActivityTarget)}
              title="Delete Weekly Activity?"
              message={
                deleteActivityTarget
                  ? `Are you sure you want to delete Week ${deleteActivityTarget.week_number} ("${deleteActivityTarget.title}") for Team ${deleteActivityTarget.team_number}?`
                  : ''
              }
              confirmLabel="Yes, Delete Activity"
              onCancel={() => setDeleteActivityTarget(null)}
              onConfirm={handleDeleteWeeklyActivity}
            />
          </div>
        )
      })()}

      {/* Visit Tracking & GPS Photo Upload Section */}
      {activeSection === 'visits' && (() => {
        const visitsList = visitsData?.visits || []
        return (
          <div className="rounded-3xl border border-slate-200 bg-white p-5 sm:p-6 shadow-sm space-y-5">
            <div>
              <h2 className="text-base sm:text-lg font-extrabold text-[#010D47]">
                Recorded Faculty Visits &amp; GPS Photo Tracking
              </h2>
              <p className="text-xs text-slate-500">
                Upload team visit photographs with optional device GPS coordinates. Server upload timestamps are recorded in UTC and displayed in local time; device GPS and EXIF metadata are unverified device-reported values.
              </p>
            </div>

            {visitsData && (
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
                {[
                  { label: 'Assigned Teams', val: visitsData.total_assigned_teams, tone: 'bg-[#F5F7FC] border-slate-200 text-[#010D47]' },
                  { label: 'Teams With Visits', val: visitsData.teams_with_visits, tone: 'bg-emerald-50 border-emerald-200 text-emerald-800' },
                  { label: 'Teams Without Visits', val: visitsData.teams_without_visits, tone: 'bg-amber-50 border-amber-200 text-amber-800' },
                  { label: 'Uploaded Visit Records', val: visitsData.total_visit_records, tone: 'bg-blue-50 border-blue-200 text-blue-800' },
                  {
                    label: 'Last Recorded Visit',
                    val: visitsData.last_recorded_visit_at
                      ? new Date(visitsData.last_recorded_visit_at).toLocaleDateString()
                      : '—',
                    tone: 'bg-slate-50 border-slate-200 text-slate-700',
                  },
                ].map((c) => (
                  <div key={c.label} className={`rounded-2xl border p-3.5 text-center ${c.tone}`}>
                    <p className="text-[11px] font-bold uppercase opacity-80">{c.label}</p>
                    <p className="mt-1 text-xl font-black">{c.val}</p>
                  </div>
                ))}
              </div>
            )}

            <form
              onSubmit={handleUploadVisit}
              className="rounded-2xl border border-slate-200 bg-slate-50 p-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4 items-end"
            >
              <div>
                <label className="block text-[11px] font-bold uppercase text-slate-600 mb-1">
                  Assigned Team *
                </label>
                <select
                  required
                  value={visitTeamId}
                  onChange={(e) => setVisitTeamId(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
                >
                  {(yearFilteredTeams.length > 0 ? yearFilteredTeams : teams).map((t) => (
                    <option key={t.team_id} value={String(t.team_id)}>
                      {t.team_number} ({t.academic_year || 'Unclassified'})
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-[11px] font-bold uppercase text-slate-600 mb-1">
                  Visit Photo (JPEG/PNG/WebP, max 5MB) *
                </label>
                <input
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  required
                  onChange={(e) => setVisitFile(e.target.files?.[0] || null)}
                  className="w-full rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-xs"
                />
              </div>
              <div>
                <label className="block text-[11px] font-bold uppercase text-slate-600 mb-1">
                  Device Location (Optional)
                </label>
                <button
                  type="button"
                  disabled={capturingGps}
                  onClick={handleCaptureGps}
                  className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-bold text-[#010D47] hover:bg-slate-100 cursor-pointer"
                >
                  {capturingGps
                    ? 'Requesting GPS...'
                    : visitGps.lat !== null
                    ? `GPS: ${visitGps.lat.toFixed(5)}, ${visitGps.lon.toFixed(5)}`
                    : visitGps.status === 'DENIED'
                    ? 'Permission Denied (GPS Unavailable)'
                    : 'Capture Device GPS'}
                </button>
              </div>
              <div>
                <label className="block text-[11px] font-bold uppercase text-slate-600 mb-1">
                  Faculty Remarks (Optional)
                </label>
                <input
                  type="text"
                  value={visitRemarks}
                  onChange={(e) => setVisitRemarks(e.target.value)}
                  placeholder="Observations or review notes"
                  className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
                />
              </div>
              <div className="sm:col-span-2 lg:col-span-4 flex justify-end">
                <button
                  type="submit"
                  disabled={uploadingVisit || teams.length === 0}
                  className="btn-primary py-2 px-5 text-xs"
                >
                  {uploadingVisit ? 'Uploading...' : 'Upload Visit Photograph'}
                </button>
              </div>
            </form>

            {visitsList.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-slate-300 bg-slate-50 p-8 text-center text-sm text-slate-500">
                No visit photographs have been uploaded yet.
              </div>
            ) : (
              <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                {visitsList.map((v) => (
                  <div
                    key={v.id}
                    className="rounded-2xl border border-slate-200 bg-[#F5F7FC]/60 p-4 space-y-3 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="rounded-lg bg-[#010D47] px-2.5 py-0.5 font-mono font-bold text-[#00FFFF]">
                        {v.team_number}
                      </span>
                      <span className="rounded-full bg-slate-200 px-2.5 py-0.5 font-bold text-slate-700">
                        GPS: {v.gps_status}
                      </span>
                    </div>
                    <AuthorizedImage
                      path={api.getFacultyVisitPhotoPath(v.id)}
                      alt={`Visit photo for ${v.team_number}`}
                      className="h-48 w-full rounded-xl object-cover border border-slate-200 bg-white"
                    />
                    <div className="space-y-1 text-slate-700">
                      <p>
                        <strong>Server Upload Time:</strong>{' '}
                        {new Date(v.uploaded_at).toLocaleString()}
                      </p>
                      {v.device_latitude !== null && v.device_longitude !== null && (
                        <p>
                          <strong>Device-Reported GPS:</strong>{' '}
                          {v.device_latitude}, {v.device_longitude}
                        </p>
                      )}
                      {v.exif_latitude !== null && v.exif_longitude !== null && (
                        <p className="text-slate-500">
                          <strong>EXIF GPS (Unverified):</strong> {v.exif_latitude}, {v.exif_longitude}
                        </p>
                      )}
                      {v.exif_captured_at && (
                        <p className="text-slate-500">
                          <strong>EXIF Capture Time (Unverified):</strong> {v.exif_captured_at}
                        </p>
                      )}
                      {v.remarks && (
                        <p>
                          <strong>Remarks:</strong> {v.remarks}
                        </p>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )
      })()}

      {/* My Assigned Teams Section */}
      {activeSection === 'teams' && (
      <div className="rounded-3xl border border-slate-200 bg-white p-5 sm:p-6 shadow-sm space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-base sm:text-lg font-extrabold text-[#010D47] flex items-center gap-2">
            <Users className="h-5 w-5 text-[#FF6600]" />
            My Assigned Teams ({filteredTeams.length} of {yearFilteredTeams.length})
          </h2>
          <div className="flex flex-wrap items-center gap-3">
            {teams.length > 0 && (
              <button
                type="button"
                onClick={() => {
                  setClearConfirmText('')
                  setClearReason('')
                  setClearError('')
                  setClearAllOpen(true)
                }}
                className="inline-flex items-center gap-1.5 rounded-xl border border-red-200 bg-red-50 px-3 py-1.5 text-xs font-bold text-red-700 hover:bg-red-100 transition cursor-pointer"
              >
                Clear All Teams
              </button>
            )}
          </div>
        </div>

        {(() => {
          if (!profile || !countValidation) return null
          const sy = countValidation.second_year
          const ty = countValidation.third_year
          const needSy = (sy?.expected_student_count || 0) > 0
          const needTy = (ty?.expected_student_count || 0) > 0
          const allApplicableFinalized =
            (needSy || needTy) &&
            (!needSy || Boolean(sy?.already_final_accepted)) &&
            (!needTy || Boolean(ty?.already_final_accepted))

          if (allApplicableFinalized) {
            return (
              <div className="flex items-start gap-3 rounded-2xl border border-emerald-200 bg-emerald-50 p-4 text-xs sm:text-sm text-emerald-900">
                <CheckCircle2 className="h-5 w-5 shrink-0 mt-0.5 text-emerald-600" />
                <div>
                  <p className="font-extrabold uppercase tracking-wide">
                    FACULTY ALLOCATION COMPLETED
                  </p>
                  <p className="mt-0.5 font-medium">
                    Final acceptance has been completed for all applicable academic years. New student team selections are now closed while all allocated teams remain intact.
                  </p>
                </div>
              </div>
            )
          }

          if (profile.is_eligible_for_selection === false) {
            return (
              <div className="flex items-start gap-3 rounded-2xl border border-red-200 bg-[#FEE2E2] p-4 text-xs sm:text-sm text-[#991B1B]">
                <Lock className="h-5 w-5 shrink-0 mt-0.5 text-[#DC2626]" />
                <div>
                  <p className="font-extrabold uppercase tracking-wide">
                    FACULTY ALLOCATION BLOCKED
                  </p>
                  <p className="mt-0.5 font-medium">
                    Your profile is currently blocked by the administrator for new student team selections, while all existing allocated teams remain intact.
                  </p>
                </div>
              </div>
            )
          }

          return null
        })()}

        {/* Approval Summary Cards */}
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {[
            {
              key: 'ALL',
              label: 'Total Assigned Teams',
              val: approvalCounts.total,
              tone: 'border-slate-200 bg-[#F5F7FC] text-[#010D47]',
            },
            {
              key: 'PENDING',
              label: 'Pending Teams',
              val: approvalCounts.pending,
              tone: 'border-amber-200 bg-amber-50/70 text-amber-800',
            },
            {
              key: 'APPROVED',
              label: 'Approved Teams',
              val: approvalCounts.approved,
              tone: 'border-emerald-200 bg-emerald-50/70 text-emerald-800',
            },
            {
              key: 'REJECTED',
              label: 'Rejected Teams',
              val: approvalCounts.rejected,
              tone: 'border-red-200 bg-red-50/70 text-red-800',
            },
          ].map((card) => (
            <button
              key={card.key}
              type="button"
              onClick={() => setApprovalTab(card.key)}
              className={`rounded-2xl border p-3.5 text-left transition cursor-pointer ${card.tone} ${
                approvalTab === card.key ? 'ring-2 ring-[#010D47]/30' : 'hover:opacity-90'
              }`}
            >
              <p className="text-[11px] font-bold uppercase opacity-80">{card.label}</p>
              <p className="mt-1 text-2xl font-black">{card.val}</p>
            </button>
          ))}
        </div>

        {/* Independent Second Year (25CSE) & Third Year (24CSE) Final Acceptance Panels */}
        {countValidation && (
          <div className={`grid grid-cols-1 gap-4 ${academicYearFilter ? '' : 'lg:grid-cols-2'}`}>
            {[
              {
                key: 'Second Year',
                title: 'Second Year Final Acceptance (25CSE)',
                buttonText: 'FINAL ACCEPT ALL APPROVED SECOND YEAR TEAMS (25CSE)',
                summary: countValidation.second_year,
              },
              {
                key: 'Third Year',
                title: 'Third Year Final Acceptance (24CSE)',
                buttonText: 'FINAL ACCEPT ALL APPROVED THIRD YEAR TEAMS (24CSE)',
                summary: countValidation.third_year,
              },
            ]
              .filter(({ key }) => !academicYearFilter || key === academicYearFilter)
              .map(({ key, title, buttonText, summary }) => {
              if (!summary) return null
              const availableSlots =
                typeof summary.remaining_student_capacity === 'number'
                  ? summary.remaining_student_capacity
                  : Math.max(0, (summary.expected_student_count || 0) - (summary.actual_student_count || 0) - (summary.pending_student_count || 0))
              const selectionOpen =
                typeof summary.is_selection_open === 'boolean'
                  ? summary.is_selection_open
                  : (summary.expected_student_count || 0) > 0 && !summary.already_final_accepted && availableSlots > 0
              return (
                <div
                  key={key}
                  className="rounded-2xl border border-slate-200 bg-[#F5F7FC] p-4 space-y-3 flex flex-col justify-between"
                >
                  <div className="space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h3 className="text-sm font-extrabold text-[#010D47]">
                        {title}
                      </h3>
                      <div className="flex flex-wrap items-center gap-1.5">
                        {summary.already_final_accepted ? (
                          <>
                            <span className="inline-flex items-center gap-1 rounded-full bg-emerald-600 px-2.5 py-1 text-[11px] font-extrabold text-white">
                              Final Accepted
                            </span>
                            <span className="inline-flex items-center gap-1 rounded-full bg-slate-200 px-2.5 py-1 text-[11px] font-bold text-slate-700">
                              Selection Closed
                            </span>
                          </>
                        ) : (
                          <>
                            <span
                              className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-extrabold ${
                                selectionOpen
                                  ? 'bg-emerald-100 text-emerald-800'
                                  : 'bg-slate-200 text-slate-700'
                              }`}
                            >
                              {selectionOpen ? 'Selection Open' : 'Selection Closed'}
                            </span>
                            {summary.pending_teams > 0 ? (
                              <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2.5 py-1 text-[11px] font-bold text-amber-800">
                                Awaiting Approval
                              </span>
                            ) : availableSlots > 0 ? (
                              <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2.5 py-1 text-[11px] font-bold text-amber-800">
                                Awaiting Additional Students
                              </span>
                            ) : summary.is_matched ? (
                              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2.5 py-1 text-[11px] font-extrabold text-emerald-800">
                                Count Matched
                              </span>
                            ) : null}
                          </>
                        )}
                      </div>
                    </div>

                    <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 text-xs">
                      <div className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-center">
                        <div className="text-[10px] font-bold uppercase text-slate-500">Expected</div>
                        <div className="text-base font-black text-[#010D47]">{summary.expected_student_count}</div>
                      </div>
                      <div className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-center">
                        <div className="text-[10px] font-bold uppercase text-slate-500">Actual</div>
                        <div className="text-base font-black text-[#010D47]">{summary.actual_student_count}</div>
                      </div>
                      <div className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-center">
                        <div className="text-[10px] font-bold uppercase text-slate-500">Available</div>
                        <div className={`text-base font-black ${availableSlots > 0 && !summary.already_final_accepted ? 'text-emerald-700' : 'text-slate-600'}`}>
                          {summary.already_final_accepted ? 0 : availableSlots}
                        </div>
                      </div>
                      <div className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-center">
                        <div className="text-[10px] font-bold uppercase text-slate-500">Difference</div>
                        <div
                          className={`text-base font-black ${
                            summary.difference === 0 ? 'text-emerald-700' : 'text-red-700'
                          }`}
                        >
                          {Math.abs(summary.difference)}
                        </div>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-3 text-xs text-slate-600">
                      <span>Approved: <strong className="text-emerald-700">{summary.approved_teams}</strong></span>
                      <span>Rejected: <strong className="text-red-700">{summary.rejected_teams}</strong></span>
                      <span>Pending: <strong className="text-amber-700">{summary.pending_teams}</strong></span>
                    </div>

                    {summary.blocking_reason && !summary.already_final_accepted && (
                      <AlertBanner type={summary.pending_teams > 0 ? 'warning' : 'error'}>
                        {summary.blocking_reason}
                      </AlertBanner>
                    )}
                  </div>

                  {!summary.already_final_accepted && (
                    <button
                      type="button"
                      disabled={!summary.can_final_accept || finalAccepting}
                      onClick={() => setFinalAcceptTargetYear(key)}
                      className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-emerald-600 px-4 py-2.5 text-xs font-extrabold text-white shadow-xs hover:bg-emerald-700 disabled:cursor-not-allowed disabled:opacity-50 cursor-pointer transition"
                    >
                      <CheckCircle2 className="h-4 w-4" />
                      {buttonText}
                    </button>
                  )}
                </div>
              )
            })}
          </div>
        )}

        {/* Approval Status Tabs */}
        <div className="flex flex-wrap gap-2 border-b border-slate-200 pb-3">
          {[
            { key: 'ALL', label: `All Teams (${approvalCounts.total})` },
            { key: 'PENDING', label: `Pending (${approvalCounts.pending})` },
            { key: 'APPROVED', label: `Approved (${approvalCounts.approved})` },
            { key: 'REJECTED', label: `Rejected (${approvalCounts.rejected})` },
          ].map((tab) => (
            <button
              key={tab.key}
              type="button"
              onClick={() => setApprovalTab(tab.key)}
              className={`rounded-xl px-3.5 py-1.5 text-xs font-bold transition cursor-pointer ${
                approvalTab === tab.key
                  ? 'bg-[#010D47] text-white'
                  : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        {/* Search & Filter Controls */}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
          <div className="relative sm:col-span-2">
            <input
              type="text"
              value={teamSearch}
              onChange={(e) => setTeamSearch(e.target.value)}
              placeholder="Search by team number, student name, or reg. no..."
              className="w-full rounded-xl border border-slate-300 bg-white pl-9 pr-3 py-2 text-xs sm:text-sm text-[#010D47] focus:border-[#010D47] focus:outline-none"
            />
            <Search className="h-4 w-4 text-slate-400 absolute left-3 top-2.5" />
          </div>
          <select
            value={sizeFilter}
            onChange={(e) => setSizeFilter(e.target.value)}
            className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs sm:text-sm font-semibold text-[#010D47]"
          >
            <option value="">All Team Sizes</option>
            <option value="2">2P Teams</option>
            <option value="3">3P Teams</option>
            <option value="4">4P Teams</option>
          </select>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs sm:text-sm font-semibold text-[#010D47]"
          >
            <option value="">All Assignment Statuses</option>
            <option value="NOT_SUBMITTED">Not Submitted</option>
            <option value="SUBMITTED">Submitted</option>
            <option value="UNDER_REVIEW">Under Review</option>
            <option value="NEEDS_REVISION">Needs Revision</option>
            <option value="APPROVED">Approved</option>
          </select>
        </div>

        {filteredTeams.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-slate-300 bg-slate-50 p-8 text-center text-sm text-slate-500">
            {teams.length === 0
              ? 'No teams have been assigned to you yet.'
              : 'No assigned teams match your current search/filter.'}
          </div>
        ) : (
          <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white shadow-xs">
            <table className="min-w-full divide-y divide-slate-200 text-left text-xs sm:text-sm">
              <thead className="bg-[#010D47] text-white">
                <tr className="text-xs font-bold uppercase tracking-wider">
                  <th className="px-4 py-3">S.No</th>
                  <th className="px-4 py-3">Team ID</th>
                  <th className="px-4 py-3">Team Leader Name</th>
                  <th className="px-4 py-3">Team Size</th>
                  <th className="px-4 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 bg-white">
                {filteredTeams.map((team, idx) => {
                  const approvalStatus = (team.approval_status || 'PENDING').toUpperCase()
                  return (
                    <tr key={team.team_id} className="hover:bg-[#F5F7FC]/70">
                      <td className="px-4 py-3 font-bold text-[#010D47]">{idx + 1}</td>
                      <td className="px-4 py-3 font-mono font-bold text-[#010D47]">
                        {team.team_number}
                      </td>
                      <td className="px-4 py-3 font-semibold text-slate-900">
                        {team.leader_name}
                      </td>
                      <td className="px-4 py-3 font-semibold text-slate-700">
                        {team.team_size} Members
                      </td>
                      <td className="px-4 py-3 text-right">
                        <div className="inline-flex flex-wrap items-center justify-end gap-2">
                          {approvalStatus === 'PENDING' ? (
                            <>
                              <button
                                type="button"
                                onClick={() => setApproveTarget(team)}
                                className="inline-flex items-center gap-1 rounded-xl bg-emerald-600 px-3 py-1.5 text-xs font-bold text-white hover:bg-emerald-700 transition cursor-pointer"
                              >
                                <CheckCircle2 className="h-3.5 w-3.5" />
                                Approve
                              </button>
                              <button
                                type="button"
                                onClick={() => {
                                  setRejectTarget(team)
                                  setRejectReason('')
                                  setRejectError('')
                                }}
                                className="inline-flex items-center gap-1 rounded-xl bg-red-600 px-3 py-1.5 text-xs font-bold text-white hover:bg-red-700 transition cursor-pointer"
                              >
                                <XCircle className="h-3.5 w-3.5" />
                                Reject
                              </button>
                            </>
                          ) : approvalStatus === 'APPROVED' ? (
                            <div className="inline-flex flex-wrap items-center gap-2">
                              <span
                                className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${
                                  team.is_final_accepted
                                    ? 'bg-emerald-100 text-emerald-800'
                                    : 'bg-amber-100 text-amber-800'
                                }`}
                              >
                                {team.is_final_accepted ? 'Final Accepted' : 'Provisional'}
                              </span>
                              {!team.is_final_accepted && (
                                <button
                                  type="button"
                                  onClick={() => {
                                    setRejectTarget(team)
                                    setRejectReason('')
                                    setRejectError('')
                                  }}
                                  className="inline-flex items-center gap-1 rounded-xl bg-red-600 px-3 py-1.5 text-xs font-bold text-white hover:bg-red-700 transition cursor-pointer"
                                >
                                  <XCircle className="h-3.5 w-3.5" />
                                  Reject Team
                                </button>
                              )}
                              <button
                                type="button"
                                onClick={() => setDetailModalTeam(team)}
                                className="inline-flex items-center gap-1.5 rounded-xl bg-[#010D47] px-3.5 py-1.5 text-xs font-bold text-[#00FFFF] hover:bg-[#021670] transition cursor-pointer"
                              >
                                <Eye className="h-3.5 w-3.5" />
                                View Team Details
                              </button>
                            </div>
                          ) : (
                            <span className="inline-flex items-center gap-1 rounded-full bg-red-100 px-3 py-1 text-xs font-bold text-red-800">
                              <XCircle className="h-3.5 w-3.5" />
                              Rejected
                            </span>
                          )}
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}

        {detailModalTeam && (() => {
          const team = teams.find((t) => t.team_id === detailModalTeam.team_id) || detailModalTeam
          const ev = evaluations[team.team_id]
          const statusLabel = ev?.assignment_status || 'SUBMITTED'
          const approvalStatus = (team.approval_status || 'PENDING').toUpperCase()
          const isEditing = editingTeamId === team.team_id
          const pt = team.project_title || { status: 'NOT_SUBMITTED', history: [] }
          const ptStatus = pt.status || 'NOT_SUBMITTED'
          const canReviewTitle = ptStatus === 'PENDING_REVIEW' || ptStatus === 'RESUBMITTED'
          return (
            <div
              className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-xs"
              role="dialog"
              aria-modal="true"
            >
              <div className="w-full max-w-5xl max-h-[90vh] overflow-y-auto rounded-2xl border border-slate-200 bg-[#F5F7FC] shadow-2xl">
                <div className="flex flex-wrap items-center justify-between gap-3 bg-white px-5 py-4 border-b border-slate-200 sticky top-0 z-10">
                  <div>
                    <p className="text-xs font-bold uppercase tracking-wide text-slate-500">
                      Team Details
                    </p>
                    <p className="text-base font-extrabold text-[#010D47]">
                      {team.team_number} — Leader: {team.leader_name} ({team.leader_registration_number})
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={() =>
                        isEditing ? setEditingTeamId(null) : openEvaluationEditor(team)
                      }
                      className="inline-flex items-center gap-1 rounded-xl border border-[#010D47]/25 bg-[#F5F7FC] px-3 py-1.5 text-xs font-bold text-[#010D47] hover:bg-[#010D47] hover:text-white transition cursor-pointer"
                    >
                      <ClipboardEdit className="h-3.5 w-3.5" />
                      {isEditing ? 'Close Evaluation' : 'Evaluate / Status'}
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setEditingTeamId(null)
                        setDetailModalTeam(null)
                      }}
                      className="rounded-xl border border-slate-300 bg-white px-3.5 py-1.5 text-xs font-bold text-slate-700 hover:bg-slate-100 cursor-pointer"
                    >
                      Close
                    </button>
                  </div>
                </div>

                {/* Project Title Submission & Review Row */}
                <div className="bg-gradient-to-r from-[#F5F7FC] to-white px-5 py-4 border-b border-slate-200">
                  <div className="rounded-xl border border-[#010D47]/15 bg-white p-4 shadow-xs flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                    <div className="min-w-0 flex-1 space-y-1.5">
                      <div className="flex flex-wrap items-center gap-2.5">
                        <span className="text-sm sm:text-base font-extrabold uppercase tracking-wide text-[#010D47]">
                          Project Title:
                        </span>
                        <span
                          className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${
                            ptStatus === 'APPROVED'
                              ? 'bg-emerald-100 text-emerald-800'
                              : ptStatus === 'REJECTED'
                              ? 'bg-red-100 text-red-800'
                              : canReviewTitle
                              ? 'bg-amber-100 text-amber-800'
                              : 'bg-slate-200 text-slate-700'
                          }`}
                        >
                          {ptStatus.replace(/_/g, ' ')}
                        </span>
                        {pt.version > 0 && (
                          <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-600">
                            v{pt.version}
                          </span>
                        )}
                      </div>
                      {pt.current_title ? (
                        <h3 className="text-lg sm:text-xl font-extrabold text-[#010D47] leading-snug break-words">
                          {pt.current_title}
                        </h3>
                      ) : (
                        <p className="text-sm font-medium text-slate-500">Not submitted yet.</p>
                      )}
                    </div>
                    <div className="flex flex-wrap items-center gap-2 shrink-0">
                      {canReviewTitle && (
                        <>
                          <button
                            type="button"
                            onClick={() => setTitleApproveTarget(team)}
                            className="inline-flex items-center gap-1 rounded-xl bg-emerald-600 px-3 py-1.5 text-xs font-bold text-white hover:bg-emerald-700 cursor-pointer"
                          >
                            Approve Title
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setTitleRejectTarget(team)
                              setTitleRejectReason('')
                              setTitleSuggestions('')
                              setTitleRejectError('')
                            }}
                            className="inline-flex items-center gap-1 rounded-xl bg-red-600 px-3 py-1.5 text-xs font-bold text-white hover:bg-red-700 cursor-pointer"
                          >
                            Reject Title
                          </button>
                        </>
                      )}
                      <button
                        type="button"
                        onClick={() => openTeamReviews(team)}
                        className="inline-flex items-center gap-1 rounded-xl border border-[#010D47]/30 bg-white px-3 py-1.5 text-xs font-bold text-[#010D47] hover:bg-slate-100 cursor-pointer"
                      >
                        Submit Review / View Reviews
                      </button>
                    </div>
                  </div>
                </div>

                {isEditing && (
                  <form
                    onSubmit={(e) => handleSaveEvaluation(e, team.team_id)}
                    className="bg-white p-4 border-b border-slate-200 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4"
                  >
                    <div>
                      <label className="block text-[11px] font-bold uppercase text-slate-600 mb-1">
                        Assignment Status
                      </label>
                      <select
                        value={evalDraft.assignment_status}
                        onChange={(e) =>
                          setEvalDraft((d) => ({ ...d, assignment_status: e.target.value }))
                        }
                        className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs"
                      >
                        <option value="NOT_SUBMITTED">Not Submitted</option>
                        <option value="SUBMITTED">Submitted</option>
                        <option value="UNDER_REVIEW">Under Review</option>
                        <option value="NEEDS_REVISION">Needs Revision</option>
                        <option value="APPROVED">Approved</option>
                      </select>
                    </div>
                    <div>
                      <label className="block text-[11px] font-bold uppercase text-slate-600 mb-1">
                        Marks (0–100)
                      </label>
                      <input
                        type="number"
                        min="0"
                        max="100"
                        step="0.5"
                        value={evalDraft.evaluation_marks}
                        onChange={(e) =>
                          setEvalDraft((d) => ({ ...d, evaluation_marks: e.target.value }))
                        }
                        placeholder="e.g., 85"
                        className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs"
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] font-bold uppercase text-slate-600 mb-1">
                        Project Title
                      </label>
                      <input
                        type="text"
                        value={evalDraft.project_title}
                        onChange={(e) =>
                          setEvalDraft((d) => ({ ...d, project_title: e.target.value }))
                        }
                        placeholder="Optional project title"
                        className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs"
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] font-bold uppercase text-slate-600 mb-1">
                        Submission URL
                      </label>
                      <input
                        type="url"
                        value={evalDraft.submission_url}
                        onChange={(e) =>
                          setEvalDraft((d) => ({ ...d, submission_url: e.target.value }))
                        }
                        placeholder="https://..."
                        className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs"
                      />
                    </div>
                    <div className="sm:col-span-2 lg:col-span-3">
                      <label className="block text-[11px] font-bold uppercase text-slate-600 mb-1">
                        Evaluation Remarks
                      </label>
                      <input
                        type="text"
                        value={evalDraft.evaluation_remarks}
                        onChange={(e) =>
                          setEvalDraft((d) => ({ ...d, evaluation_remarks: e.target.value }))
                        }
                        placeholder="Feedback or review comments"
                        className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs"
                      />
                    </div>
                    <div className="flex items-end justify-end gap-2">
                      <button
                        type="submit"
                        disabled={savingEval}
                        className="w-full btn-primary py-2 text-xs"
                      >
                        {savingEval ? 'Saving...' : 'Save Evaluation'}
                      </button>
                    </div>
                  </form>
                )}

                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-slate-100 text-[11px] font-bold uppercase text-slate-600">
                      <tr>
                        <th className="px-4 py-2.5">Reg. No</th>
                        <th className="px-4 py-2.5">Student Name</th>
                        <th className="px-4 py-2.5">Sec</th>
                        <th className="px-4 py-2.5">Gender</th>
                        <th className="px-4 py-2.5">CGPA</th>
                        <th className="px-4 py-2.5">Contact</th>
                        <th className="px-4 py-2.5">Profiles</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-200 bg-white">
                      {(team.members || []).map((m) => (
                        <tr key={m.id || m.registration_number}>
                          <td className="px-4 py-2.5 font-mono font-bold text-[#010D47]">
                            {m.registration_number}
                          </td>
                          <td className="px-4 py-2.5 font-semibold text-slate-800">
                            <span className="inline-flex items-center gap-1.5">
                              {m.student_name}
                              {m.is_leader && (
                                <span className="inline-flex items-center gap-0.5 rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-bold text-amber-800">
                                  <Crown className="h-3 w-3" />
                                  Leader
                                </span>
                              )}
                            </span>
                          </td>
                          <td className="px-4 py-2.5">{m.section}</td>
                          <td className="px-4 py-2.5">{m.gender}</td>
                          <td className="px-4 py-2.5 font-semibold">
                            {m.cgpa_display || '—'}
                          </td>
                          <td className="px-4 py-2.5 text-slate-600">
                            <div className="flex flex-col gap-0.5">
                              <span className="inline-flex items-center gap-1">
                                <Phone className="h-3 w-3 text-slate-400" />
                                {m.mobile_number}
                              </span>
                              <span className="inline-flex items-center gap-1">
                                <Mail className="h-3 w-3 text-slate-400" />
                                {m.email}
                              </span>
                            </div>
                          </td>
                          <td className="px-4 py-2.5">
                            <div className="flex items-center gap-2">
                              {m.github_url && (
                                <a
                                  href={m.github_url}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="inline-flex items-center gap-1 text-xs font-semibold text-[#010D47] hover:text-[#FF6600]"
                                >
                                  GitHub
                                  <ExternalLink className="h-3 w-3" />
                                </a>
                              )}
                              {m.linkedin_url && (
                                <a
                                  href={m.linkedin_url}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="inline-flex items-center gap-1 text-xs font-semibold text-blue-700 hover:text-[#FF6600]"
                                >
                                  LinkedIn
                                  <ExternalLink className="h-3 w-3" />
                                </a>
                              )}
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {/* Bottom Team Metadata & Status Badges */}
                <div className="flex flex-wrap items-center gap-2.5 bg-white px-4 py-3 border-t border-slate-200">
                  <span className="rounded-lg bg-[#010D47] px-2.5 py-1 font-mono text-xs font-bold text-[#00FFFF]">
                    {team.team_number}
                  </span>
                  <span className="rounded-full bg-orange-100 px-2.5 py-0.5 text-xs font-bold text-orange-800">
                    {team.team_size}P Team
                  </span>
                  <span className="text-xs font-semibold text-slate-600">
                    {team.group_name}
                  </span>
                  <span
                    title={team.academic_year_note || ''}
                    className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${
                      team.is_known_academic_year === false
                        ? 'bg-slate-200 text-slate-700'
                        : team.academic_year === 'Second Year'
                        ? 'bg-cyan-100 text-cyan-800'
                        : 'bg-indigo-100 text-indigo-800'
                    }`}
                  >
                    {team.academic_year || 'Unclassified'}
                  </span>
                  <span
                    className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-bold ${
                      approvalStatus === 'APPROVED'
                        ? 'bg-emerald-100 text-emerald-800'
                        : approvalStatus === 'REJECTED'
                        ? 'bg-red-100 text-red-800'
                        : 'bg-amber-100 text-amber-800'
                    }`}
                  >
                    {approvalStatus === 'APPROVED' && <CheckCircle2 className="h-3 w-3" />}
                    {approvalStatus === 'REJECTED' && <XCircle className="h-3 w-3" />}
                    {approvalStatus === 'PENDING' && <Clock className="h-3 w-3" />}
                    {approvalStatus}
                  </span>
                  <span
                    className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${
                      statusLabel === 'APPROVED'
                        ? 'bg-emerald-100 text-emerald-800'
                        : statusLabel === 'NEEDS_REVISION'
                        ? 'bg-red-100 text-red-800'
                        : statusLabel === 'UNDER_REVIEW'
                        ? 'bg-amber-100 text-amber-800'
                        : 'bg-blue-100 text-blue-800'
                    }`}
                  >
                    {statusLabel.replace('_', ' ')}
                  </span>
                  <span
                    className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${
                      team.meeting_confirmed_by_student
                        ? 'bg-blue-100 text-blue-800'
                        : 'bg-slate-200 text-slate-600'
                    }`}
                  >
                    {team.meeting_confirmed_by_student ? 'Meeting Confirmed' : 'Meeting Unconfirmed'}
                  </span>
                  <span
                    className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${
                      team.faculty_meeting_status === 'COMPLETED'
                        ? 'bg-emerald-100 text-emerald-800'
                        : team.faculty_meeting_status === 'NOT_COMPLETED'
                        ? 'bg-red-100 text-red-800'
                        : 'bg-amber-100 text-amber-800'
                    }`}
                  >
                    Faculty Meeting: {(team.faculty_meeting_status || 'AWAITING_VERIFICATION').replace('_', ' ')}
                  </span>
                </div>
              </div>
            </div>
          )
        })()}
      </div>
      )}

      <ConfirmDialog
        open={Boolean(approveTarget)}
        title="Approve Team?"
        message={
          approveTarget
            ? `Team ${approveTarget.team_number} (${approveTarget.leader_name}): Approve this team's faculty guide request? The team will be marked as Faculty Approved. Final confirmation emails will be sent only after final acceptance.`
            : ''
        }
        confirmText="Approve Team"
        loading={decidingApproval}
        onConfirm={handleConfirmApprove}
        onCancel={() => {
          if (!decidingApproval) setApproveTarget(null)
        }}
      />

      <ConfirmDialog
        open={Boolean(finalAcceptTargetYear)}
        title={`Confirm ${finalAcceptTargetYear || ''} Final Acceptance?`}
        message={(() => {
          const summary =
            finalAcceptTargetYear === 'Second Year'
              ? countValidation?.second_year
              : countValidation?.third_year
          if (!summary) return ''
          return `Finalize all ${summary.approved_teams} approved ${finalAcceptTargetYear} (${summary.batch_label}) team(s)? Expected Students: ${summary.expected_student_count}, Actual Students: ${summary.actual_student_count} (Difference: 0). Rejected teams and the other academic year will remain unaffected.`
        })()}
        confirmText="Confirm Final Acceptance"
        loading={finalAccepting}
        onConfirm={handleConfirmFinalAccept}
        onCancel={() => {
          if (!finalAccepting) setFinalAcceptTargetYear(null)
        }}
      />

      {rejectTarget && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-xs"
          role="dialog"
          aria-modal="true"
        >
          <form
            onSubmit={handleConfirmReject}
            className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl space-y-4"
          >
            <div>
              <h3 className="text-lg font-extrabold text-[#010D47]">
                Reject Team {rejectTarget.team_number}
              </h3>
              <p className="mt-1 text-xs text-slate-600">
                Provide a clear reason for rejecting this team. The reason will be saved and emailed to all team members.
              </p>
            </div>

            {rejectError && <AlertBanner type="error">{rejectError}</AlertBanner>}

            <div>
              <label className="block text-xs font-bold uppercase tracking-wide text-[#010D47] mb-1">
                Rejection Reason *
              </label>
              <textarea
                rows={4}
                required
                value={rejectReason}
                onChange={(e) => setRejectReason(e.target.value)}
                placeholder="Explain why the team is rejected (minimum 5 characters)..."
                className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-[#010D47] focus:border-[#010D47] focus:outline-none"
              />
            </div>

            <div className="flex flex-col-reverse sm:flex-row justify-end gap-2.5 pt-1">
              <button
                type="button"
                disabled={decidingApproval}
                onClick={() => {
                  setRejectTarget(null)
                  setRejectReason('')
                  setRejectError('')
                }}
                className="rounded-xl border border-slate-300 px-4 py-2 text-xs font-bold text-slate-700 hover:bg-slate-100 cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={decidingApproval}
                className="rounded-xl bg-red-600 px-4 py-2 text-xs font-bold text-white hover:bg-red-700 disabled:opacity-60 cursor-pointer"
              >
                {decidingApproval ? 'Rejecting...' : 'Confirm Reject Team'}
              </button>
            </div>
          </form>
        </div>
      )}

      <ConfirmDialog
        open={Boolean(titleApproveTarget)}
        title="Approve Project Title?"
        message={
          titleApproveTarget
            ? `Approve project title "${titleApproveTarget.project_title?.current_title}" for Team ${titleApproveTarget.team_number}?`
            : ''
        }
        confirmText="Approve Title"
        loading={decidingTitle}
        onConfirm={handleConfirmApproveTitle}
        onCancel={() => {
          if (!decidingTitle) setTitleApproveTarget(null)
        }}
      />

      {titleRejectTarget && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-xs"
          role="dialog"
          aria-modal="true"
        >
          <form
            onSubmit={handleConfirmRejectTitle}
            className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl space-y-4"
          >
            <div>
              <h3 className="text-lg font-extrabold text-[#010D47]">
                Reject Project Title — {titleRejectTarget.team_number}
              </h3>
              <p className="mt-1 text-xs text-slate-600">
                Explain why &ldquo;{titleRejectTarget.project_title?.current_title}&rdquo; is rejected and provide suggestions so the team leader can revise and resubmit.
              </p>
            </div>

            {titleRejectError && <AlertBanner type="error">{titleRejectError}</AlertBanner>}

            <div>
              <label className="block text-xs font-bold uppercase tracking-wide text-[#010D47] mb-1">
                Reason for Rejection *
              </label>
              <textarea
                rows={3}
                required
                value={titleRejectReason}
                onChange={(e) => setTitleRejectReason(e.target.value)}
                placeholder="Explain why the title needs revision..."
                className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-[#010D47]"
              />
            </div>

            <div>
              <label className="block text-xs font-bold uppercase tracking-wide text-[#010D47] mb-1">
                Faculty Suggestions *
              </label>
              <textarea
                rows={3}
                required
                value={titleSuggestions}
                onChange={(e) => setTitleSuggestions(e.target.value)}
                placeholder="Provide actionable suggestions for improvement..."
                className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-[#010D47]"
              />
            </div>

            <div className="flex flex-col-reverse sm:flex-row justify-end gap-2.5 pt-1">
              <button
                type="button"
                disabled={decidingTitle}
                onClick={() => setTitleRejectTarget(null)}
                className="rounded-xl border border-slate-300 px-4 py-2 text-xs font-bold text-slate-700 hover:bg-slate-100 cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={decidingTitle}
                className="rounded-xl bg-red-600 px-4 py-2 text-xs font-bold text-white hover:bg-red-700 disabled:opacity-60 cursor-pointer"
              >
                {decidingTitle ? 'Rejecting...' : 'Confirm Reject Title'}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Project Review & Progress History Modal */}
      {reviewModalTeam && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#010D47]/60 p-4">
          <div className="w-full max-w-2xl max-h-[90vh] overflow-y-auto rounded-3xl border border-slate-200 bg-white p-6 shadow-2xl space-y-5">
            <div className="flex items-center justify-between gap-3 border-b border-slate-200 pb-3">
              <div>
                <h3 className="text-base font-extrabold text-[#010D47]">
                  Project Reviews &amp; Progress — Team {reviewModalTeam.team_number}
                </h3>
                <p className="text-xs text-slate-500">
                  {reviewModalTeam.project_title?.current_title || 'Project Title Pending'}
                </p>
              </div>
              <button
                type="button"
                onClick={() => {
                  setReviewModalTeam(null)
                  setReviewHistoryData(null)
                }}
                className="rounded-xl border border-slate-300 px-3 py-1.5 text-xs font-bold text-slate-600 hover:bg-slate-100 cursor-pointer"
              >
                Close
              </button>
            </div>

            {reviewHistoryData && (
              <div className="rounded-2xl border border-slate-200 bg-[#F5F7FC] p-3.5 space-y-1.5">
                <div className="flex items-center justify-between text-xs font-bold text-[#010D47]">
                  <span>Overall Project Progress</span>
                  <span>{reviewHistoryData.latest_progress_percentage}%</span>
                </div>
                <div className="h-2.5 rounded-full bg-slate-200 overflow-hidden">
                  <div
                    className="h-full bg-emerald-600 transition-all"
                    style={{ width: `${reviewHistoryData.latest_progress_percentage}%` }}
                  />
                </div>
              </div>
            )}

            <form onSubmit={handleSubmitReview} className="rounded-2xl border border-slate-200 bg-slate-50 p-4 space-y-3">
              <p className="text-xs font-extrabold uppercase text-[#010D47]">Record New Review</p>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div>
                  <label className="block text-[11px] font-bold text-slate-600 mb-1">Review Stage *</label>
                  <select
                    value={reviewForm.review_stage}
                    onChange={(e) => setReviewForm((f) => ({ ...f, review_stage: e.target.value }))}
                    className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold"
                  >
                    <option value="Review 1">Review 1</option>
                    <option value="Review 2">Review 2</option>
                    <option value="Review 3">Review 3</option>
                    <option value="Final Review">Final Review</option>
                  </select>
                </div>
                <div>
                  <label className="block text-[11px] font-bold text-slate-600 mb-1">Review Date *</label>
                  <input
                    type="date"
                    required
                    value={reviewForm.review_date}
                    onChange={(e) => setReviewForm((f) => ({ ...f, review_date: e.target.value }))}
                    className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-bold text-slate-600 mb-1">Review Status *</label>
                  <select
                    value={reviewForm.review_status}
                    onChange={(e) => setReviewForm((f) => ({ ...f, review_status: e.target.value }))}
                    className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold"
                  >
                    <option value="COMPLETED">Completed</option>
                    <option value="APPROVED">Approved</option>
                    <option value="IN_PROGRESS">In Progress</option>
                    <option value="NEEDS_REVISION">Needs Revision</option>
                    <option value="PENDING">Pending</option>
                  </select>
                </div>
                <div>
                  <label className="block text-[11px] font-bold text-slate-600 mb-1">Progress % (0–100) *</label>
                  <input
                    type="number"
                    min={0}
                    max={100}
                    required
                    value={reviewForm.progress_percentage}
                    onChange={(e) => setReviewForm((f) => ({ ...f, progress_percentage: e.target.value }))}
                    className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-bold text-slate-600 mb-1">Next Review Date</label>
                  <input
                    type="date"
                    value={reviewForm.next_review_date}
                    onChange={(e) => setReviewForm((f) => ({ ...f, next_review_date: e.target.value }))}
                    className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
                  />
                </div>
                <div className="sm:col-span-3">
                  <label className="block text-[11px] font-bold text-slate-600 mb-1">Faculty Remarks *</label>
                  <textarea
                    rows={2}
                    required
                    minLength={3}
                    value={reviewForm.faculty_remarks}
                    onChange={(e) => setReviewForm((f) => ({ ...f, faculty_remarks: e.target.value }))}
                    placeholder="Feedback, evaluation comments, and next review expectations..."
                    className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
                  />
                </div>
              </div>
              <div className="flex justify-end">
                <button
                  type="submit"
                  disabled={savingReview}
                  className="btn-primary py-2 px-4 text-xs"
                >
                  {savingReview ? 'Saving Review...' : 'Save Review Record'}
                </button>
              </div>
            </form>

            <div className="space-y-2">
              <p className="text-xs font-extrabold uppercase text-[#010D47]">
                Review History ({reviewHistoryData?.total_reviews || 0})
              </p>
              {loadingReviews ? (
                <p className="text-xs text-slate-500">Loading review history...</p>
              ) : !reviewHistoryData?.reviews?.length ? (
                <p className="text-xs text-slate-500">No project reviews recorded yet.</p>
              ) : (
                <div className="space-y-2">
                  {reviewHistoryData.reviews.map((r) => (
                    <div key={r.id} className="rounded-xl border border-slate-200 p-3 text-xs space-y-1">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-extrabold text-[#010D47]">
                          #{r.review_number} • {r.review_stage} ({r.progress_percentage}%)
                        </span>
                        <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-[10px] font-bold text-[#010D47]">
                          {r.review_status} • {r.review_date}
                        </span>
                      </div>
                      <p className="text-slate-700">{r.faculty_remarks}</p>
                      {r.next_review_date && (
                        <p className="text-[11px] text-slate-500">Next Review Date: {r.next_review_date}</p>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {clearAllOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-xs"
          role="dialog"
          aria-modal="true"
        >
          <form
            onSubmit={handleConfirmClearAllTeams}
            className="w-full max-w-md rounded-2xl border border-red-200 bg-white p-6 shadow-2xl space-y-4"
          >
            <div>
              <h3 className="text-lg font-extrabold text-red-700">
                Clear All Assigned Teams
              </h3>
              <p className="mt-1 text-xs text-slate-600">
                <strong>Scope:</strong> This will unassign all <strong>{teams.length}</strong> team(s) currently assigned to you ({account?.username || user?.identifier}) and record an audit log. Student records, team registrations, and approval/title review history are preserved. Other faculty members&apos; teams are unaffected.
              </p>
            </div>

            {clearError && <AlertBanner type="error">{clearError}</AlertBanner>}

            <div>
              <label className="block text-xs font-bold uppercase text-[#010D47] mb-1">
                Reason (Optional)
              </label>
              <input
                type="text"
                value={clearReason}
                onChange={(e) => setClearReason(e.target.value)}
                placeholder="e.g., End of semester reassignment"
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm text-[#010D47]"
              />
            </div>

            <div>
              <label className="block text-xs font-bold uppercase text-[#010D47] mb-1">
                Type <code>CLEAR MY TEAMS</code> to confirm *
              </label>
              <input
                type="text"
                required
                value={clearConfirmText}
                onChange={(e) => setClearConfirmText(e.target.value)}
                placeholder="CLEAR MY TEAMS"
                className="w-full rounded-xl border border-slate-300 px-3 py-2 font-mono text-sm text-[#010D47]"
              />
            </div>

            <div className="flex flex-col-reverse sm:flex-row justify-end gap-2.5 pt-1">
              <button
                type="button"
                disabled={clearingAll}
                onClick={() => setClearAllOpen(false)}
                className="rounded-xl border border-slate-300 px-4 py-2 text-xs font-bold text-slate-700 hover:bg-slate-100 cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={clearingAll || clearConfirmText.trim().toUpperCase() !== 'CLEAR MY TEAMS'}
                className="rounded-xl bg-red-600 px-4 py-2 text-xs font-bold text-white hover:bg-red-700 disabled:opacity-50 cursor-pointer"
              >
                {clearingAll ? 'Clearing...' : 'Confirm Clear All Teams'}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  )
}
