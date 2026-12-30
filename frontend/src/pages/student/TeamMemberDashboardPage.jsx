import { useCallback, useEffect, useState } from 'react'
import {
  BookOpen,
  Calendar,
  CheckCircle2,
  ClipboardList,
  Crown,
  GraduationCap,
  Lock,
  MessageSquare,
  RefreshCw,
  Users,
} from 'lucide-react'
import { api } from '../../services/api'
import { useAutoRefresh } from '../../hooks/useAutoRefresh'
import AlertBanner from '../../components/AlertBanner'
import { TeamDetailsSkeleton } from '../../components/Skeletons'

function statusBadge(statusVal) {
  const st = (statusVal || 'PENDING').toUpperCase()
  if (st === 'APPROVED' || st === 'FINAL_APPROVED' || st === 'COMPLETED' || st === 'REVIEWED') {
    return 'bg-[#DCFCE7] text-[#166534] border-emerald-200'
  }
  if (st === 'REJECTED' || st === 'CHANGES_REQUESTED') {
    return 'bg-[#FEE2E2] text-[#991B1B] border-red-200'
  }
  if (st === 'SUBMITTED' || st === 'IN_PROGRESS') {
    return 'bg-blue-100 text-blue-800 border-blue-200'
  }
  return 'bg-amber-100 text-amber-800 border-amber-200'
}

function resolveAcademicYear(teamNumber) {
  const tn = (teamNumber || '').toUpperCase()
  if (tn.startsWith('25CSE')) return 'Second Year (25CSE)'
  if (tn.startsWith('24CSE')) return 'Third Year (24CSE)'
  return 'CSE Batch'
}

export default function TeamMemberDashboardPage() {
  const [teamData, setTeamData] = useState(null)
  const [guideInfo, setGuideInfo] = useState(null)
  const [activities, setActivities] = useState([])
  const [reviews, setReviews] = useState([])
  const [loadingTeam, setLoadingTeam] = useState(true)
  const [loadingActivities, setLoadingActivities] = useState(true)
  const [loadingReviews, setLoadingReviews] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState('')

  const loadMemberDashboard = useCallback(async ({ silent = false } = {}) => {
    if (!silent) {
      setLoadingTeam(true)
      setLoadingActivities(true)
      setLoadingReviews(true)
      setError('')
    } else {
      setRefreshing(true)
    }

    const pTeam = api
      .getMyTeam()
      .then((res) => setTeamData(res))
      .catch((err) => {
        if (!silent) setError(err.message || 'Unable to load your team details.')
      })
      .finally(() => {
        if (!silent) setLoadingTeam(false)
      })

    const pGuide = api
      .getFacultyGuideStatus()
      .then((res) => setGuideInfo(res?.selection || res || null))
      .catch(() => {})

    const pAct = api
      .getStudentWeeklyActivities()
      .then((res) => setActivities(Array.isArray(res) ? res : []))
      .catch(() => {})
      .finally(() => {
        if (!silent) setLoadingActivities(false)
      })

    const pRev = api
      .getStudentTeamReviews()
      .then((res) =>
        setReviews(Array.isArray(res) ? res : Array.isArray(res?.reviews) ? res.reviews : [])
      )
      .catch(() => {})
      .finally(() => {
        if (!silent) setLoadingReviews(false)
      })

    await Promise.allSettled([pTeam, pGuide, pAct, pRev])
    setRefreshing(false)
  }, [])

  useEffect(() => {
    loadMemberDashboard()
  }, [loadMemberDashboard])

  useAutoRefresh(() => loadMemberDashboard({ silent: true }), { intervalMs: 45000 })

  if (loadingTeam && !teamData) {
    return <TeamDetailsSkeleton />
  }

  const team = teamData?.team || teamData || {}
  const members = [...(team.members || [])].sort((a, b) => (a.member_order || 0) - (b.member_order || 0))
  const leader = members.find((m) => m.is_leader || m.member_order === 1) || members[0]
  const titleObj =
    (team.project_title && typeof team.project_title === 'object' ? team.project_title : null) ||
    team.project_title_summary ||
    team.title_summary ||
    null
  const projectTitle =
    (typeof titleObj?.title === 'string' && titleObj.title) ||
    (typeof titleObj?.title_text === 'string' && titleObj.title_text) ||
    (typeof team.project_title === 'string' ? team.project_title : '') ||
    'Not submitted by Team Leader yet'
  const titleStatus = String(
    titleObj?.status || titleObj?.approval_status || team.title_approval_status || 'NOT_SUBMITTED'
  )
  const facultyName = String(
    guideInfo?.faculty_name || team.allocated_faculty_name || team.faculty_name || 'Not selected yet'
  )
  const facultyStatus = String(
    guideInfo?.approval_status || team.approval_status || 'NOT_SELECTED'
  )
  const isFinalAccepted = Boolean(team.is_final_accepted || guideInfo?.is_final_accepted)

  return (
    <div className="mx-auto max-w-6xl px-4 py-6 sm:px-6 lg:px-8 space-y-6">
      {error && <AlertBanner type="error">{error}</AlertBanner>}

      {/* Top Banner */}
      <div className="rounded-3xl bg-[#010D47] px-6 py-6 text-white shadow-lg border border-[#00FFFF]/25">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="space-y-1.5">
            <div className="inline-flex items-center gap-2 rounded-full border border-[#00FFFF]/40 bg-white/10 px-3 py-1 text-xs font-bold text-[#00FFFF]">
              <Lock className="h-3.5 w-3.5" />
              Team Member Dashboard (Read-Only)
            </div>
            <h1 className="text-2xl sm:text-3xl font-extrabold text-white">
              Team {team.team_number || '—'}
            </h1>
            <p className="text-xs sm:text-sm text-slate-200">
              {resolveAcademicYear(team.team_number)} • {team.team_size || members.length} Members •{' '}
              Team Leader: <strong className="text-white">{leader?.student_name || '—'}</strong>
            </p>
          </div>
          <button
            type="button"
            disabled={refreshing}
            onClick={() => loadMemberDashboard({ silent: true })}
            className="inline-flex items-center gap-2 rounded-xl border border-[#00FFFF]/40 bg-white/10 px-4 py-2 text-xs font-bold text-[#00FFFF] hover:bg-white/20 transition cursor-pointer disabled:opacity-60"
          >
            <RefreshCw className={`h-4 w-4 ${refreshing ? 'animate-spin' : ''}`} />
            {refreshing ? 'Refreshing...' : 'Refresh'}
          </button>
        </div>
      </div>

      {/* Faculty & Project Title Summary */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <div className="portal-card p-5 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-sm font-extrabold text-[#010D47] flex items-center gap-2">
              <GraduationCap className="h-4 w-4 text-[#FF6600]" />
              Allocated Faculty Guide
            </h2>
            <span
              className={`rounded-full border px-2.5 py-0.5 text-[11px] font-bold ${statusBadge(
                isFinalAccepted ? 'FINAL_APPROVED' : facultyStatus
              )}`}
            >
              {isFinalAccepted ? 'FINAL ACCEPTED' : facultyStatus}
            </span>
          </div>
          <p className="text-lg font-bold text-[#010D47]">{facultyName}</p>
          {(guideInfo?.faculty_designation || guideInfo?.faculty_department) && (
            <p className="text-xs text-slate-600">
              {[guideInfo.faculty_designation, guideInfo.faculty_department].filter(Boolean).join(' • ')}
            </p>
          )}
          <p className="text-[11px] text-slate-500">
            Only the Team Leader can select or update the faculty guide.
          </p>
        </div>

        <div className="portal-card p-5 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-sm font-extrabold text-[#010D47] flex items-center gap-2">
              <BookOpen className="h-4 w-4 text-[#FF6600]" />
              Project Title &amp; Approval Status
            </h2>
            <span
              className={`rounded-full border px-2.5 py-0.5 text-[11px] font-bold ${statusBadge(
                titleStatus
              )}`}
            >
              {titleStatus.replace(/_/g, ' ')}
            </span>
          </div>
          <p className="text-base font-bold text-[#010D47] break-words">{projectTitle}</p>
          {(titleObj?.faculty_suggestions || titleObj?.rejection_reason) && (
            <div className="rounded-xl border border-slate-200 bg-[#F5F7FC] p-3 text-xs text-slate-700">
              <strong>Faculty Remarks:</strong>{' '}
              {titleObj.faculty_suggestions || titleObj.rejection_reason}
            </div>
          )}
          <p className="text-[11px] text-slate-500">
            Only the Team Leader can submit or revise the project title.
          </p>
        </div>
      </div>

      {/* Team Members Table */}
      <div className="portal-card p-5 space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-base font-extrabold text-[#010D47] flex items-center gap-2">
            <Users className="h-4 w-4 text-[#FF6600]" />
            Team Members ({members.length})
          </h2>
          <span className="text-xs font-semibold text-slate-500">View Only</span>
        </div>

        <div className="overflow-x-auto rounded-xl border border-slate-200">
          <table className="min-w-full divide-y divide-slate-200 text-xs sm:text-sm">
            <thead className="bg-[#010D47] text-white">
              <tr className="text-left text-xs font-bold uppercase tracking-wider">
                <th className="px-3 py-2.5">#</th>
                <th className="px-3 py-2.5">Reg. No</th>
                <th className="px-3 py-2.5">Student Name</th>
                <th className="px-3 py-2.5">Section</th>
                <th className="px-3 py-2.5">Role</th>
                <th className="px-3 py-2.5">Email</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {members.map((m, idx) => {
                const isLdr = Boolean(m.is_leader || m.member_order === 1)
                return (
                  <tr key={m.id || m.registration_number || idx} className="hover:bg-slate-50/70">
                    <td className="px-3 py-2.5 font-bold text-[#010D47]">{idx + 1}</td>
                    <td className="px-3 py-2.5 font-mono font-bold text-[#010D47]">
                      {m.registration_number}
                    </td>
                    <td className="px-3 py-2.5 font-semibold text-slate-900">{m.student_name}</td>
                    <td className="px-3 py-2.5 text-slate-600">{m.section || '—'}</td>
                    <td className="px-3 py-2.5">
                      {isLdr ? (
                        <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2.5 py-0.5 text-[11px] font-bold text-amber-800">
                          <Crown className="h-3 w-3" />
                          Team Leader
                        </span>
                      ) : (
                        <span className="inline-flex rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-semibold text-slate-700">
                          Member
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2.5 text-slate-600">{m.email || '—'}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* Weekly Activity History */}
      <div className="portal-card p-5 space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-base font-extrabold text-[#010D47] flex items-center gap-2">
            <ClipboardList className="h-4 w-4 text-[#FF6600]" />
            Weekly Activity History ({activities.length})
          </h2>
          <span className="text-xs text-slate-500">Submitted by Team Leader</span>
        </div>

        {loadingActivities && activities.length === 0 ? (
          <div className="space-y-2.5">
            <div className="skeleton h-16 w-full rounded-2xl" />
            <div className="skeleton h-16 w-full rounded-2xl" />
          </div>
        ) : activities.length === 0 ? (
          <p className="rounded-xl border border-slate-200 bg-[#F5F7FC] p-4 text-xs text-slate-600">
            No weekly activities have been assigned or posted yet.
          </p>
        ) : (
          <div className="space-y-3">
            {activities.map((act) => (
              <div
                key={act.id}
                className="rounded-2xl border border-slate-200 bg-[#F5F7FC] p-4 space-y-2"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="font-bold text-sm text-[#010D47]">
                    Week {act.week_number}: {act.title}
                  </div>
                  <span
                    className={`rounded-full border px-2.5 py-0.5 text-[11px] font-bold ${statusBadge(
                      act.submission_status || act.status
                    )}`}
                  >
                    {(act.submission_status || act.status || 'PENDING').replace(/_/g, ' ')}
                  </span>
                </div>
                {act.description && (
                  <p className="text-xs text-slate-700">{act.description}</p>
                )}
                {(act.progress_description || act.work_completed) && (
                  <div className="rounded-xl border border-slate-200 bg-white p-3 text-xs text-slate-700 space-y-1">
                    {act.progress_description && (
                      <p>
                        <strong>Progress:</strong> {act.progress_description}
                      </p>
                    )}
                    {act.work_completed && (
                      <p>
                        <strong>Work Completed:</strong> {act.work_completed}
                      </p>
                    )}
                  </div>
                )}
                <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
                  <span className="inline-flex items-center gap-1">
                    <Calendar className="h-3.5 w-3.5" />
                    {act.submitted_at
                      ? `Submitted: ${new Date(act.submitted_at).toLocaleString()}`
                      : act.due_date
                      ? `Due: ${act.due_date}`
                      : 'Not submitted yet'}
                  </span>
                  {act.faculty_feedback && (
                    <span className="text-emerald-800 font-semibold">
                      Faculty Feedback: {act.faculty_feedback}
                    </span>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Faculty Reviews & Suggestions */}
      <div className="portal-card p-5 space-y-4">
        <h2 className="text-base font-extrabold text-[#010D47] flex items-center gap-2">
          <MessageSquare className="h-4 w-4 text-[#FF6600]" />
          Faculty Reviews, Suggestions &amp; Feedback ({reviews.length})
        </h2>

        {loadingReviews && reviews.length === 0 ? (
          <div className="space-y-2.5">
            <div className="skeleton h-14 w-full rounded-2xl" />
          </div>
        ) : reviews.length === 0 ? (
          <p className="rounded-xl border border-slate-200 bg-[#F5F7FC] p-4 text-xs text-slate-600">
            No faculty reviews or suggestions have been recorded yet.
          </p>
        ) : (
          <div className="space-y-3">
            {reviews.map((rev, idx) => (
              <div
                key={rev.id || idx}
                className="rounded-2xl border border-slate-200 bg-[#F5F7FC] p-4 space-y-1.5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-bold text-[#010D47] inline-flex items-center gap-1.5">
                    <CheckCircle2 className="h-3.5 w-3.5 text-[#16A34A]" />
                    {rev.review_stage || rev.title || `Review #${idx + 1}`}
                  </span>
                  <span className="text-[11px] text-slate-500">
                    {rev.created_at ? new Date(rev.created_at).toLocaleString() : ''}
                  </span>
                </div>
                <p className="text-xs text-slate-700">
                  {rev.comments || rev.remarks || rev.feedback || rev.suggestions || '—'}
                </p>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
