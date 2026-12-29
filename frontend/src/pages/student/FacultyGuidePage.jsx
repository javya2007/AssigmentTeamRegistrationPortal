import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, Navigate } from 'react-router-dom'
import {
  Award,
  CheckCircle2,
  Clock,
  Crown,
  GraduationCap,
  Loader2,
  Lock,
  RefreshCw,
  Users,
} from 'lucide-react'
import { api } from '../../services/api'
import { useAuth } from '../../context/AuthContext'
import { useAutoRefresh } from '../../hooks/useAutoRefresh'
import AlertBanner from '../../components/AlertBanner'
import ConfirmDialog from '../../components/ConfirmDialog'
import { FacultyGuideSkeleton } from '../../components/Skeletons'

export default function FacultyGuidePage() {
  const { user } = useAuth()
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState('')
  const [errorStatus, setErrorStatus] = useState(null)
  const loadInFlightRef = useRef(false)
  const [selectedFacultyId, setSelectedFacultyId] = useState(null)
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [confirmFaculty, setConfirmFaculty] = useState(null)
  const [meetingConfirmed, setMeetingConfirmed] = useState(false)
  const [reselecting, setReselecting] = useState(false)
  const [submitting, setSubmitting] = useState(false)

  const loadStatus = useCallback(async ({ silent = false } = {}) => {
    if (loadInFlightRef.current) return
    loadInFlightRef.current = true
    if (silent) {
      setRefreshing(true)
    } else {
      setLoading(true)
    }
    setError('')
    setErrorStatus(null)
    try {
      const res = await api.getFacultyGuideStatus()
      if (!res || typeof res !== 'object' || !res.team) {
        throw new Error('Unexpected response format from faculty guide service.')
      }
      setData(res)
      if (res.selection?.faculty_id && !confirmOpen && !reselecting) {
        setSelectedFacultyId(res.selection.faculty_id)
      }
    } catch (err) {
      setError(err?.message || 'Unable to load faculty guide selection status.')
      setErrorStatus(typeof err?.status === 'number' ? err.status : null)
    } finally {
      loadInFlightRef.current = false
      setLoading(false)
      setRefreshing(false)
    }
  }, [])

  useEffect(() => {
    loadStatus()
  }, [loadStatus])

  useAutoRefresh(() => loadStatus({ silent: true }), {
    intervalMs: 10000,
    enabled: !confirmOpen && !submitting,
  })

  const selectedFaculty = (data?.faculties || []).find(
    (f) => f.id === selectedFacultyId
  )

  const handleConfirmSubmit = async () => {
    const targetFacultyId = confirmFaculty?.id || selectedFacultyId
    if (!targetFacultyId || !meetingConfirmed || submitting) return
    setSubmitting(true)
    setError('')
    try {
      const res = await api.selectFacultyGuide(targetFacultyId, meetingConfirmed)
      setData((prev) =>
        prev
          ? {
              ...prev,
              selection: res.selection || prev.selection,
              team: prev.team
                ? {
                    ...prev.team,
                    approval_status: res.selection?.approval_status || 'PENDING',
                    meeting_confirmed_by_student: true,
                  }
                : prev.team,
            }
          : prev
      )
      setConfirmOpen(false)
      setConfirmFaculty(null)
      setMeetingConfirmed(false)
      setReselecting(false)
    } catch (err) {
      setConfirmOpen(false)
      setConfirmFaculty(null)
      setMeetingConfirmed(false)
      setError(err?.message || 'Failed to submit faculty guide selection.')
    } finally {
      setSubmitting(false)
    }
  }

  if (user && !user.has_submitted_team) {
    return <Navigate to="/rules" replace />
  }

  if (loading) {
    return <FacultyGuideSkeleton />
  }

  if (!data || !data.team) {
    const errorTitle =
      errorStatus === 401
        ? 'Session expired. Please log in again.'
        : errorStatus === 403
        ? 'Access denied.'
        : errorStatus === 404
        ? 'Faculty selection details not found.'
        : errorStatus >= 500
        ? 'Server error while loading faculty details.'
        : 'Unable to load faculty details. Please try again.'
    return (
      <div className="mx-auto max-w-4xl px-4 py-10 space-y-4">
        <AlertBanner type="error" title={errorTitle}>
          {error || 'Faculty guide details are currently unavailable.'}
        </AlertBanner>
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            disabled={loading || refreshing}
            onClick={() => loadStatus()}
            className="btn-primary inline-flex py-2 px-5 text-sm disabled:opacity-60"
          >
            <RefreshCw className={`h-4 w-4 ${loading || refreshing ? 'animate-spin' : ''}`} />
            {loading || refreshing ? 'Retrying...' : 'Retry'}
          </button>
          <Link to="/status" className="btn-secondary inline-flex py-2 px-4 text-sm">
            Back to Team Status
          </Link>
        </div>
      </div>
    )
  }

  const {
    team,
    server_available: serverAvailable,
    already_selected: alreadySelected,
    can_choose_another_faculty: canChooseAnother,
    selection,
    selection_history: selectionHistory = [],
  } = data
  const isTeamLeader = Boolean(
    user &&
      team &&
      (team.leader_registration_number === user.identifier ||
        (team.members || []).some(
          (m) =>
            m.registration_number === user.identifier &&
            (m.is_leader || m.member_order === 1)
        ))
  )
  const faculties = Array.isArray(data.faculties) ? data.faculties : []
  const approvalStatus = (selection?.approval_status || 'PENDING').toUpperCase()

  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6 space-y-6">
      {/* Team Summary Header Card */}
      <div className="rounded-3xl border border-slate-200 bg-white shadow-sm overflow-hidden">
        <div className="bg-[#010D47] px-6 py-6 text-white sm:px-8 border-b border-[#00FFFF]/30">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <span className="inline-flex items-center gap-1.5 rounded-full border border-[#00FFFF]/40 bg-white/10 px-3 py-1 text-xs font-bold text-[#00FFFF] mb-2">
                <Award className="h-3.5 w-3.5" />
                Assigned Team Number: {team.team_number}
              </span>
              <h1 className="text-2xl sm:text-3xl font-extrabold text-white">
                Faculty Guide Selection
              </h1>
              <p className="text-sm text-slate-200 mt-1">
                {team.team_size} Members • Sections:{' '}
                {[...new Set((team.members || []).map((m) => m.section))].join(', ')} • Leader:{' '}
                {team.leader_name} ({team.leader_registration_number})
              </p>
            </div>

            <button
              type="button"
              disabled={refreshing}
              onClick={() => loadStatus({ silent: true })}
              className="inline-flex items-center gap-2 rounded-xl border border-[#00FFFF]/40 bg-white/10 px-4 py-2 text-xs sm:text-sm font-bold text-[#00FFFF] hover:bg-white/20 disabled:opacity-60 transition cursor-pointer"
            >
              <RefreshCw className={`h-4 w-4 ${refreshing ? 'animate-spin' : ''}`} />
              {refreshing ? 'Refreshing...' : 'Refresh Status'}
            </button>
          </div>
        </div>

        {/* Team Members Compact Grid */}
        <div className="p-5 sm:p-6 bg-[#F5F7FC] border-b border-slate-200">
          <div className="flex items-center gap-2 text-xs font-extrabold uppercase tracking-wider text-[#010D47] mb-3">
            <Users className="h-4 w-4 text-[#FF6600]" />
            Team Members ({team.team_size})
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {(team.members || []).map((m) => (
              <div
                key={m.id}
                className="rounded-2xl border border-slate-200 bg-white p-3.5 space-y-1"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-xs font-bold text-[#010D47]">
                    {m.registration_number}
                  </span>
                  {(m.is_leader || m.member_order === 1) && (
                    <span className="inline-flex items-center gap-1 rounded-full bg-[#010D47] px-2 py-0.5 text-[10px] font-bold text-[#00FFFF]">
                      <Crown className="h-2.5 w-2.5 text-[#FF6600]" />
                      LEADER
                    </span>
                  )}
                </div>
                <p className="text-sm font-bold text-[#010D47] truncate">
                  {m.student_name}
                </p>
                <p className="text-[11px] text-slate-500">
                  {m.gender} • Section {m.section}
                </p>
              </div>
            ))}
          </div>
        </div>

        <div className="p-6 sm:p-8 space-y-6">
          {error && <AlertBanner type="error">{error}</AlertBanner>}

          {/* CASE 1: Already Selected (Pending / Approved / Rejected) */}
          {alreadySelected && selection && !reselecting ? (
            <div className="space-y-6">
              {approvalStatus === 'APPROVED' ? (
                <div className="rounded-2xl border border-emerald-200 bg-emerald-50 p-6 text-center space-y-3">
                  <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-full bg-emerald-100 text-emerald-700">
                    <CheckCircle2 className="h-8 w-8" />
                  </div>
                  <h2 className="text-xl sm:text-2xl font-extrabold text-emerald-900">
                    FINAL APPROVED
                  </h2>
                  <p className="text-sm text-emerald-800 max-w-xl mx-auto">
                    Your selected faculty guide has approved your team. Faculty selection is now locked, and you can proceed with project title submission and progress tracking.
                  </p>
                  <span className="inline-flex items-center rounded-full bg-[#166534] px-3.5 py-1 text-xs font-extrabold text-white">
                    FINAL APPROVED
                  </span>
                </div>
              ) : approvalStatus === 'REJECTED' ? (
                <div className="rounded-2xl border border-red-200 bg-red-50 p-6 text-center space-y-4">
                  <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-full bg-red-100 text-red-700">
                    <Lock className="h-7 w-7" />
                  </div>
                  <h2 className="text-xl sm:text-2xl font-extrabold text-red-900">
                    Your Faculty Has Rejected Your Team
                  </h2>
                  <p className="text-sm text-red-800 max-w-2xl mx-auto leading-relaxed">
                    Your faculty has rejected your team due to the following reason:{' '}
                    <strong>{selection.rejection_reason || 'No reason specified'}</strong>. Please contact another available faculty guide and submit a new selection.
                  </p>
                  <div className="flex flex-wrap items-center justify-center gap-3">
                    <span className="inline-flex items-center rounded-full bg-red-600 px-3.5 py-1 text-xs font-extrabold text-white">
                      Rejected
                    </span>
                    {canChooseAnother && serverAvailable && isTeamLeader && (
                      <button
                        type="button"
                        onClick={() => {
                          setSelectedFacultyId(null)
                          setMeetingConfirmed(false)
                          setReselecting(true)
                        }}
                        className="btn-primary py-2 px-5 text-xs sm:text-sm"
                      >
                        Choose Another Faculty
                      </button>
                    )}
                  </div>
                </div>
              ) : (
                <div className="rounded-2xl border border-amber-200 bg-amber-50 p-6 text-center space-y-3">
                  <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-full bg-amber-100 text-amber-700">
                    <Clock className="h-8 w-8" />
                  </div>
                  <h2 className="text-xl sm:text-2xl font-extrabold text-amber-900">
                    Waiting for Faculty Approval
                  </h2>
                  <p className="text-sm text-amber-800 max-w-xl mx-auto">
                    Your faculty guide selection has been submitted successfully. Please meet your selected faculty guide and get your team approved.
                  </p>
                  <span className="inline-flex items-center rounded-full bg-[#FF6600] px-3.5 py-1 text-xs font-extrabold text-white">
                    Pending Approval
                  </span>
                </div>
              )}

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
                <div className="rounded-2xl border border-slate-200 bg-[#F5F7FC] p-4">
                  <p className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
                    Assigned Team Number
                  </p>
                  <p className="mt-1 text-lg font-black text-[#010D47]">
                    {selection.team_number}
                  </p>
                  <p className="text-xs text-slate-500">
                    Academic Year: {selection.academic_year || data.academic_year}
                  </p>
                </div>
                <div className="rounded-2xl border border-slate-200 bg-[#F5F7FC] p-4">
                  <p className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
                    Selected Faculty Name
                  </p>
                  <p className="mt-1 text-lg font-black text-[#010D47]">
                    {selection.faculty_name}
                  </p>
                  <p className="text-xs text-slate-500">
                    {selection.faculty_department}
                    {selection.faculty_designation ? ` • ${selection.faculty_designation}` : ''}
                  </p>
                </div>
                <div className="rounded-2xl border border-slate-200 bg-[#F5F7FC] p-4">
                  <p className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
                    Selection Date and Time
                  </p>
                  <p className="mt-1 text-sm font-bold text-[#010D47]">
                    {new Date(selection.allocated_at).toLocaleString()}
                  </p>
                  <p className="mt-1 text-xs text-slate-600">
                    Status:{' '}
                    <span
                      className={`font-extrabold ${
                        approvalStatus === 'APPROVED'
                          ? 'text-emerald-700'
                          : approvalStatus === 'REJECTED'
                          ? 'text-red-700'
                          : 'text-[#FF6600]'
                      }`}
                    >
                      {approvalStatus === 'APPROVED'
                        ? 'FINAL APPROVED'
                        : approvalStatus === 'REJECTED'
                        ? 'Rejected'
                        : 'Pending Approval'}
                    </span>
                  </p>
                </div>
              </div>

              {selectionHistory.length > 0 && (
                <div className="rounded-2xl border border-slate-200 bg-white p-4 space-y-2">
                  <p className="text-xs font-extrabold uppercase tracking-wider text-[#010D47]">
                    Faculty Selection History
                  </p>
                  <div className="space-y-2 text-xs">
                    {selectionHistory.map((h) => (
                      <div
                        key={h.id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-100 bg-slate-50 px-3 py-2"
                      >
                        <div>
                          <span className="font-bold text-[#010D47]">{h.faculty_name}</span>
                          {h.rejection_reason && (
                            <span className="ml-2 text-red-700">Reason: {h.rejection_reason}</span>
                          )}
                        </div>
                        <div className="flex items-center gap-2 text-slate-500">
                          <span>{new Date(h.created_at).toLocaleString()}</span>
                          <span
                            className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                              h.approval_status === 'APPROVED'
                                ? 'bg-emerald-100 text-emerald-800'
                                : h.approval_status === 'REJECTED'
                                ? 'bg-red-100 text-red-800'
                                : 'bg-amber-100 text-amber-800'
                            }`}
                          >
                            {h.approval_status}
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          ) : !serverAvailable ? (
            /* CASE 2: Faculty Selection Server is OFF */
            <div className="rounded-2xl border border-amber-200 bg-amber-50/70 p-8 text-center space-y-4">
              <div className="mx-auto flex h-16 w-16 items-center justify-center rounded-full bg-amber-100 border border-amber-300 text-amber-700">
                <Lock className="h-8 w-8" />
              </div>
              <div className="space-y-2 max-w-xl mx-auto">
                <h2 className="text-xl sm:text-2xl font-extrabold text-[#010D47]">
                  Faculty Guide Selection Is Currently Not Available!
                </h2>
                <p className="text-sm text-slate-700 leading-relaxed">
                  Please wait. The college administration will notify you once faculty guide selection is activated.
                </p>
              </div>
              <div className="inline-flex items-center gap-2 rounded-full bg-white border border-amber-200 px-4 py-1.5 text-xs font-bold text-amber-800">
                <Clock className="h-3.5 w-3.5" />
                Waiting for Faculty Selection Server activation
              </div>
            </div>
          ) : (
            /* CASE 3: Faculty Selection Server is ON */
            <div className="space-y-6">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-2.5">
                  <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#010D47] text-[#00FFFF]">
                    <GraduationCap className="h-5 w-5" />
                  </div>
                  <div>
                    <h2 className="text-lg sm:text-xl font-extrabold text-[#010D47]">
                      Select Your Faculty Guide
                    </h2>
                    <p className="text-xs text-slate-500">
                      Choose one available faculty member below. Only one faculty guide selection is permitted per team.
                    </p>
                  </div>
                </div>
              </div>

              {!isTeamLeader ? (
                <AlertBanner type="info" title="Team Leader Action Required">
                  Only your Team Leader ({team.leader_name} — {team.leader_registration_number}) can select or change the project faculty guide. You have read-only access to the faculty allocation status.
                </AlertBanner>
              ) : faculties.length === 0 ? (
                <AlertBanner type="warning">
                  Faculty selection will be available soon.
                </AlertBanner>
              ) : (
                <>
                  <div className="rounded-2xl border border-slate-200 bg-[#F5F7FC] p-4 sm:p-5 space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <label
                        htmlFor="project-faculty-select"
                        className="block text-xs font-bold uppercase tracking-wide text-[#010D47]"
                      >
                        Project Faculty ({data.academic_year || 'III Year'} • Team Size: {team.team_size})
                      </label>
                      <span className="text-xs font-semibold text-slate-500">
                        {faculties.filter((f) => f.can_accommodate).length} eligible faculty available
                      </span>
                    </div>

                    <select
                      id="project-faculty-select"
                      value={selectedFacultyId || ''}
                      disabled={submitting || confirmOpen}
                      onChange={(e) =>
                        setSelectedFacultyId(e.target.value ? Number(e.target.value) : null)
                      }
                      className="w-full rounded-xl border border-slate-300 bg-white px-4 py-3 text-sm font-semibold text-[#010D47] focus:border-[#010D47] focus:outline-none focus:ring-2 focus:ring-[#00FFFF]/30"
                    >
                      <option value="">Select Project Faculty</option>
                      {faculties.map((fac) => {
                        const labelParts = [
                          fac.name,
                          fac.designation || fac.department,
                          ...(fac.can_accommodate ? [] : ['Full']),
                        ]
                        return (
                          <option
                            key={fac.id}
                            value={fac.id}
                            disabled={!fac.can_accommodate}
                          >
                            {labelParts.join(' — ')}
                          </option>
                        )
                      })}
                    </select>

                    {selectedFaculty && (
                      <div className="rounded-xl border border-[#010D47]/20 bg-white p-3.5 flex flex-wrap items-center justify-between gap-3 text-xs">
                        <div>
                          <p className="font-extrabold text-[#010D47] text-sm">
                            {selectedFaculty.name}
                          </p>
                          <p className="text-slate-600">
                            {selectedFaculty.designation || 'Faculty'} • {selectedFaculty.department}
                          </p>
                        </div>
                      </div>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-4 border-t border-slate-200 pt-5">
                    <div className="text-xs sm:text-sm text-slate-600">
                      {selectedFaculty ? (
                        <span>
                          Selected Guide:{' '}
                          <strong className="text-[#010D47]">
                            {selectedFaculty.name}
                          </strong>
                        </span>
                      ) : (
                        <span>Please select a faculty guide to proceed.</span>
                      )}
                    </div>

                    <button
                      type="button"
                      disabled={!selectedFacultyId || !selectedFaculty?.can_accommodate || submitting}
                      onClick={() => {
                        if (!selectedFaculty) return
                        setConfirmFaculty({
                          id: selectedFaculty.id,
                          name: selectedFaculty.name,
                          designation: selectedFaculty.designation,
                          department: selectedFaculty.department,
                        })
                        setMeetingConfirmed(false)
                        setConfirmOpen(true)
                      }}
                      className="btn-primary py-2.5 px-6 text-sm disabled:opacity-50 disabled:cursor-not-allowed"
                    >
                      {submitting ? (
                        <>
                          <Loader2 className="h-4 w-4 animate-spin" />
                          Submitting...
                        </>
                      ) : (
                        'Submit Selection'
                      )}
                    </button>
                  </div>
                </>
              )}
            </div>
          )}
        </div>
      </div>

      <ConfirmDialog
        open={confirmOpen}
        title="Confirm Faculty Guide Selection"
        confirmLabel="Submit Selection"
        cancelLabel="Cancel"
        loading={submitting}
        confirmDisabled={!meetingConfirmed}
        loadingLabel="Submitting..."
        onCancel={() => {
          if (!submitting) {
            setConfirmOpen(false)
            setConfirmFaculty(null)
            setMeetingConfirmed(false)
          }
        }}
        onConfirm={handleConfirmSubmit}
      >
        {confirmFaculty && (
          <div className="space-y-3 mt-1">
            <label className="flex items-start gap-3 rounded-xl border border-slate-200 bg-[#F5F7FC] p-3.5 cursor-pointer">
              <input
                type="checkbox"
                checked={meetingConfirmed}
                onChange={(e) => setMeetingConfirmed(e.target.checked)}
                className="mt-1 h-4 w-4 rounded border-slate-300 text-[#010D47] focus:ring-[#010D47]"
              />
              <span className="text-xs sm:text-sm font-semibold text-[#010D47] leading-relaxed">
                I confirm that I have personally met{' '}
                {/^(Dr\.?|Mr\.?|Mrs\.?|Ms\.?|Prof\.?)\b/i.test(String(confirmFaculty.name || '').trim())
                  ? confirmFaculty.name
                  : `Dr. ${confirmFaculty.name}`},
                and the faculty has agreed to guide our team and provided us with a project discussion/meeting slot.
              </span>
            </label>
            <p className="text-xs text-slate-600 leading-relaxed">
              By confirming, I acknowledge that I have discussed the project guidance with the selected faculty.
            </p>
          </div>
        )}
      </ConfirmDialog>
    </div>
  )
}
