import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  BookOpen,
  ClipboardEdit,
  Crown,
  ExternalLink,
  GraduationCap,
  KeyRound,
  Lock,
  Mail,
  Phone,
  Search,
  ShieldCheck,
  Users,
} from 'lucide-react'
import { useAuth } from '../../context/AuthContext'
import { api } from '../../services/api'
import AlertBanner from '../../components/AlertBanner'

function PasswordChangeForm({ forced = false, onSuccess, onCancel }) {
  const { changeFacultyPassword } = useAuth()
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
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
              type="password"
              autoComplete="current-password"
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              placeholder="Enter current password"
              className="w-full rounded-xl border border-slate-300 bg-white px-4 py-2.5 pr-10 text-sm text-[#010D47] focus:border-[#010D47] focus:outline-none focus:ring-2 focus:ring-[#00FFFF]/30"
            />
            <Lock className="h-4 w-4 text-slate-400 absolute right-3.5 top-3" />
          </div>
        </div>

        <div>
          <label className="block text-xs font-bold uppercase tracking-wide text-[#010D47] mb-1">
            New Password (min 8 characters)
          </label>
          <input
            type="password"
            autoComplete="new-password"
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
            placeholder="Enter a strong personal password"
            className="w-full rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-sm text-[#010D47] focus:border-[#010D47] focus:outline-none focus:ring-2 focus:ring-[#00FFFF]/30"
          />
        </div>

        <div>
          <label className="block text-xs font-bold uppercase tracking-wide text-[#010D47] mb-1">
            Confirm New Password
          </label>
          <input
            type="password"
            autoComplete="new-password"
            value={confirmPassword}
            onChange={(e) => setConfirmPassword(e.target.value)}
            placeholder="Re-enter new password"
            className="w-full rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-sm text-[#010D47] focus:border-[#010D47] focus:outline-none focus:ring-2 focus:ring-[#00FFFF]/30"
          />
        </div>

        <div className="flex flex-wrap items-center gap-3 pt-2">
          <button
            type="submit"
            disabled={submitting}
            className="btn-primary py-2.5 px-5 text-sm"
          >
            {submitting ? 'Updating Password...' : 'Save New Password'}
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
  const [dashboard, setDashboard] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [showChangePassword, setShowChangePassword] = useState(false)

  // Search, filter & evaluation state
  const [teamSearch, setTeamSearch] = useState('')
  const [sizeFilter, setSizeFilter] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [editingTeamId, setEditingTeamId] = useState(null)
  const [evalDraft, setEvalDraft] = useState({
    assignment_status: 'SUBMITTED',
    project_title: '',
    submission_url: '',
    evaluation_marks: '',
    evaluation_remarks: '',
  })
  const [savingEval, setSavingEval] = useState(false)

  const loadDashboard = useCallback(async () => {
    if (!user || user.must_change_password) {
      setLoading(false)
      return
    }
    setLoading(true)
    setError('')
    try {
      const data = await api.getFacultyPortalDashboard()
      setDashboard(data)
    } catch (err) {
      setError(err.message || 'Unable to load faculty dashboard.')
    } finally {
      setLoading(false)
    }
  }, [user])

  useEffect(() => {
    loadDashboard()
  }, [loadDashboard])

  if (user?.must_change_password) {
    return (
      <div className="mx-auto max-w-lg px-4 py-12">
        <PasswordChangeForm
          forced
          onSuccess={() => {
            setNotice('Password updated successfully! Welcome to the Faculty Portal.')
          }}
        />
      </div>
    )
  }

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

  const account = dashboard?.account
  const profile = dashboard?.faculty_profile
  const teams = dashboard?.allocated_teams || []
  const evaluations = dashboard?.evaluations || {}

  const filteredTeams = useMemo(() => {
    const q = teamSearch.trim().toLowerCase()
    return teams.filter((team) => {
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
  }, [teams, evaluations, teamSearch, sizeFilter, statusFilter])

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
      {error && <AlertBanner type="error">{error}</AlertBanner>}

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
              <button
                type="button"
                onClick={() => setShowChangePassword((v) => !v)}
                className="inline-flex items-center gap-1.5 rounded-xl border border-[#00FFFF]/40 bg-white/10 px-3.5 py-1.5 text-xs font-bold text-white hover:bg-white/20 transition"
              >
                <KeyRound className="h-3.5 w-3.5" />
                Change Password
              </button>
            </div>
          </div>
        </div>

        <div className="p-5 sm:p-6 space-y-5">
          {profile ? (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
              {[
                { label: 'Allocated Teams', val: profile.allocated_teams },
                { label: '2P Teams', val: profile.two_p_teams },
                { label: '3P Teams', val: profile.three_p_teams },
                { label: '4P Teams', val: profile.four_p_teams },
                { label: 'Total Students', val: profile.total_students },
              ].map((kpi) => (
                <div
                  key={kpi.label}
                  className="rounded-2xl border border-slate-200 bg-[#F5F7FC] p-3.5 text-center"
                >
                  <p className="text-[11px] font-bold uppercase text-slate-500">
                    {kpi.label}
                  </p>
                  <p className="mt-1 text-2xl font-black text-[#010D47]">{kpi.val}</p>
                </div>
              ))}
            </div>
          ) : (
            <AlertBanner type="info">
              Your faculty login account is active. No faculty directory profile is linked yet—contact the coordinator if you expect allocated teams.
            </AlertBanner>
          )}

          {profile?.subjects_assigned && (
            <div className="rounded-2xl border border-slate-200 bg-slate-50/70 p-4 text-xs text-slate-700 flex items-start gap-2.5">
              <BookOpen className="h-4 w-4 text-[#FF6600] shrink-0 mt-0.5" />
              <div>
                <span className="font-bold text-[#010D47]">Subjects Handled: </span>
                {profile.subjects_assigned}
                {profile.section ? ` (Section: ${profile.section})` : ''}
              </div>
            </div>
          )}
        </div>
      </div>

      {showChangePassword && (
        <PasswordChangeForm
          onSuccess={() => {
            setShowChangePassword(false)
            setNotice('Password updated successfully.')
          }}
          onCancel={() => setShowChangePassword(false)}
        />
      )}

      {/* Allocated Teams Section */}
      <div className="rounded-3xl border border-slate-200 bg-white p-5 sm:p-6 shadow-sm space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-base sm:text-lg font-extrabold text-[#010D47] flex items-center gap-2">
            <Users className="h-5 w-5 text-[#FF6600]" />
            Allocated Student Teams ({filteredTeams.length} of {teams.length})
          </h2>
          {profile && (
            <span className="text-xs font-semibold text-slate-500">
              Capacity: {profile.allocated_teams} / {profile.max_teams} teams
            </span>
          )}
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
              ? 'No student teams have been allocated to you yet.'
              : 'No allocated teams match your current search/filter.'}
          </div>
        ) : (
          <div className="space-y-4">
            {filteredTeams.map((team) => {
              const ev = evaluations[team.team_id]
              const statusLabel = ev?.assignment_status || 'SUBMITTED'
              const isEditing = editingTeamId === team.team_id
              return (
              <div
                key={team.team_id}
                className="rounded-2xl border border-slate-200 bg-[#F5F7FC]/60 overflow-hidden"
              >
                <div className="flex flex-wrap items-center justify-between gap-3 bg-white px-4 py-3 border-b border-slate-200">
                  <div className="flex flex-wrap items-center gap-2.5">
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
                  </div>
                  <div className="flex flex-wrap items-center gap-3">
                    <p className="text-xs text-slate-500">
                      Leader:{' '}
                      <strong className="text-[#010D47]">
                        {team.leader_name} ({team.leader_registration_number})
                      </strong>
                    </p>
                    <button
                      type="button"
                      onClick={() =>
                        isEditing ? setEditingTeamId(null) : openEvaluationEditor(team)
                      }
                      className="inline-flex items-center gap-1 rounded-xl border border-[#010D47]/25 bg-[#F5F7FC] px-3 py-1.5 text-xs font-bold text-[#010D47] hover:bg-[#010D47] hover:text-white transition cursor-pointer"
                    >
                      <ClipboardEdit className="h-3.5 w-3.5" />
                      {isEditing ? 'Close' : 'Evaluate / Status'}
                    </button>
                  </div>
                </div>

                {/* Assignment Submission & Evaluation Summary */}
                {(ev?.project_title || ev?.submission_url || ev?.evaluation_marks !== undefined && ev?.evaluation_marks !== null || ev?.evaluation_remarks) && (
                  <div className="bg-slate-50 px-4 py-2.5 border-b border-slate-200 text-xs text-slate-700 flex flex-wrap items-center gap-x-5 gap-y-1">
                    {ev?.project_title && (
                      <span>
                        <strong>Project:</strong> {ev.project_title}
                      </span>
                    )}
                    {ev?.submission_url && (
                      <a
                        href={ev.submission_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 font-bold text-blue-700 hover:underline"
                      >
                        Submission Link <ExternalLink className="h-3 w-3" />
                      </a>
                    )}
                    {ev?.evaluation_marks !== null && ev?.evaluation_marks !== undefined && (
                      <span>
                        <strong>Marks:</strong> {ev.evaluation_marks} / 100
                      </span>
                    )}
                    {ev?.evaluation_remarks && (
                      <span>
                        <strong>Remarks:</strong> {ev.evaluation_remarks}
                      </span>
                    )}
                  </div>
                )}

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
              </div>
            )})}
          </div>
        )}
      </div>
    </div>
  )
}
