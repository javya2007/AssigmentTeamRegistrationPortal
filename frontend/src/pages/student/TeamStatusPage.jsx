import { useCallback, useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { useAutoRefresh } from '../../hooks/useAutoRefresh'
import { ArrowRight, BookOpen, Crown, ExternalLink, Lock, Pencil, ShieldCheck, UserPlus } from 'lucide-react'
import { api } from '../../services/api'
import { useAuth } from '../../context/AuthContext'
import { formatCgpaDisplay } from '../../services/validation'
import { TeamDetailsSkeleton } from '../../components/Skeletons'
import AlertBanner from '../../components/AlertBanner'
import AuthorizedImage from '../../components/AuthorizedImage'

export default function TeamStatusPage() {
  const { user } = useAuth()
  const location = useLocation()
  const [team, setTeam] = useState(null)
  const [loading, setLoading] = useState(true)
  const [notRegistered, setNotRegistered] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [editOpen, setEditOpen] = useState(false)
  const [editMemberId, setEditMemberId] = useState('')
  const [editMobile, setEditMobile] = useState('')
  const [editEmail, setEditEmail] = useState('')
  const [editGithub, setEditGithub] = useState('')
  const [editLinkedin, setEditLinkedin] = useState('')
  const [editError, setEditError] = useState('')
  const [savingEdit, setSavingEdit] = useState(false)
  const [addMemberOpen, setAddMemberOpen] = useState(false)
  const [addRegNo, setAddRegNo] = useState('')
  const [addVerifiedStudent, setAddVerifiedStudent] = useState(null)
  const [verifyingAddMember, setVerifyingAddMember] = useState(false)
  const [addMobile, setAddMobile] = useState('')
  const [addEmail, setAddEmail] = useState('')
  const [addGithub, setAddGithub] = useState('')
  const [addLinkedin, setAddLinkedin] = useState('')
  const [addMemberError, setAddMemberError] = useState('')
  const [savingAddMember, setSavingAddMember] = useState(false)
  const [titleInput, setTitleInput] = useState('')
  const [titleDescInput, setTitleDescInput] = useState('')
  const [titleSubmitting, setTitleSubmitting] = useState(false)
  const [titleError, setTitleError] = useState('')
  const [showTitleHistory, setShowTitleHistory] = useState(false)
  const [weeklyActivities, setWeeklyActivities] = useState([])
  const [weeklyDrafts, setWeeklyDrafts] = useState({})
  const [expandedActivityIds, setExpandedActivityIds] = useState({})
  const [savingActivityId, setSavingActivityId] = useState(null)
  const [teamVisits, setTeamVisits] = useState([])
  const [teamReviews, setTeamReviews] = useState(null)
  const showRegistrationSuccess = Boolean(location.state?.registrationSuccess)

  const loadTeamStatus = useCallback(async ({ silent = false } = {}) => {
    if (!silent) setLoading(true)
    try {
      const [res, acts, visits, revData] = await Promise.all([
        api.getStudentMyTeam(),
        api.getStudentWeeklyActivities().catch(() => []),
        api.getStudentTeamVisits().catch(() => []),
        api.getStudentTeamReviews().catch(() => null),
      ])
      if (res?.registered && res?.team) {
        setTeam(res.team)
        setNotRegistered(false)
        setWeeklyActivities(Array.isArray(acts) ? acts : [])
        setTeamVisits(Array.isArray(visits) ? visits : [])
        setTeamReviews(revData)
      } else {
        setTeam(null)
        setNotRegistered(true)
      }
    } catch (err) {
      if (err?.status === 404) {
        setNotRegistered(true)
      } else if (!silent) {
        setError(err.message || 'Unable to load team status.')
      }
    } finally {
      if (!silent) setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadTeamStatus()
  }, [loadTeamStatus])

  useAutoRefresh(() => loadTeamStatus({ silent: true }), { intervalMs: 10000 })

  if (loading) return <TeamDetailsSkeleton />

  if (notRegistered) {
    return (
      <div className="mx-auto max-w-4xl px-4 py-10 space-y-4">
        <AlertBanner type="info" title="Registration Status: Not Registered">
          You are not currently registered in a team. You can form your 2 to 4 member team now.
        </AlertBanner>
        <div>
          <Link to="/rules" className="btn-primary inline-flex py-2.5 px-5 text-sm">
            Proceed to Team Registration
            <ArrowRight className="h-4 w-4" />
          </Link>
        </div>
      </div>
    )
  }

  if (error) {
    return (
      <div className="mx-auto max-w-4xl px-4 py-10">
        <AlertBanner type="error" title="Unable to Load Team">
          {error}
        </AlertBanner>
      </div>
    )
  }

  const isTeamLeader = Boolean(
    team &&
      user?.identifier &&
      (team.leader_registration_number === user.identifier ||
        (team.members || []).some(
          (m) => m.registration_number === user.identifier && m.is_leader
        ))
  )

  const openEditModal = (targetMember = null) => {
    if (!team) return
    const member =
      targetMember ||
      (team.members || []).find((m) => m.is_leader) ||
      (team.members || [])[0]
    if (!member) return
    setEditMemberId(String(member.id))
    setEditMobile(member.mobile_number || '')
    setEditEmail(member.email || '')
    setEditGithub(member.github_url || '')
    setEditLinkedin(member.linkedin_url || '')
    setEditError('')
    setEditOpen(true)
  }

  const handleSelectEditMember = (memberIdStr) => {
    setEditMemberId(memberIdStr)
    const found = (team?.members || []).find((m) => String(m.id) === memberIdStr)
    if (found) {
      setEditMobile(found.mobile_number || '')
      setEditEmail(found.email || '')
      setEditGithub(found.github_url || '')
      setEditLinkedin(found.linkedin_url || '')
    }
  }

  const handleVerifyAddMember = async () => {
    const cleanedReg = addRegNo.trim().toUpperCase()
    setAddMemberError('')
    setAddVerifiedStudent(null)
    if (!cleanedReg) {
      setAddMemberError('Enter the student registration number.')
      return
    }
    setVerifyingAddMember(true)
    try {
      const res = await api.verifyMyTeamMember(cleanedReg)
      if (!res?.valid) {
        setAddMemberError(res?.message || 'Student is not eligible to join this team.')
        return
      }
      setAddVerifiedStudent(res)
      if (res.preloaded_mobile_number) {
        setAddMobile(res.preloaded_mobile_number)
      }
      if (res.preloaded_email) {
        setAddEmail(res.preloaded_email)
      }
    } catch (err) {
      setAddMemberError(err.message || 'Unable to verify student registration number.')
    } finally {
      setVerifyingAddMember(false)
    }
  }

  const handleAddMemberSubmit = async (e) => {
    e.preventDefault()
    if (!addVerifiedStudent) {
      setAddMemberError('Please verify the student registration number first.')
      return
    }
    setAddMemberError('')
    setSavingAddMember(true)
    try {
      const updated = await api.addStudentTeamMember({
        registration_number: addVerifiedStudent.registration_number,
        student_name: addVerifiedStudent.student_name,
        gender: addVerifiedStudent.preloaded_gender,
        section: addVerifiedStudent.preloaded_section,
        cgpa: addVerifiedStudent.preloaded_cgpa,
        mobile_number: addMobile.trim(),
        email: addEmail.trim(),
        github_url: addGithub.trim(),
        linkedin_url: addLinkedin.trim(),
      })
      setTeam(updated)
      setAddMemberOpen(false)
      setAddRegNo('')
      setAddVerifiedStudent(null)
      setAddMobile('')
      setAddEmail('')
      setAddGithub('')
      setAddLinkedin('')
      setNotice('New team member added successfully.')
    } catch (err) {
      setAddMemberError(err.message || 'Unable to add team member.')
    } finally {
      setSavingAddMember(false)
    }
  }

  const handleSaveContact = async (e) => {
    e.preventDefault()
    if (savingEdit) return
    setEditError('')
    setNotice('')
    setSavingEdit(true)
    const previousTeam = team
    const targetId = editMemberId ? Number(editMemberId) : null
    if (previousTeam && Array.isArray(previousTeam.members) && targetId) {
      setTeam({
        ...previousTeam,
        members: previousTeam.members.map((m) =>
          m.id === targetId
            ? {
                ...m,
                mobile_number: editMobile.trim(),
                email: editEmail.trim(),
                github_url: editGithub.trim(),
                linkedin_url: editLinkedin.trim(),
              }
            : m
        ),
      })
    }
    try {
      const updated = await api.updateStudentTeamContact({
        member_id: targetId,
        mobile_number: editMobile.trim(),
        email: editEmail.trim(),
        github_url: editGithub.trim(),
        linkedin_url: editLinkedin.trim(),
      })
      setTeam(updated)
      setEditOpen(false)
      setNotice('Team contact details updated successfully.')
    } catch (err) {
      setTeam(previousTeam)
      setEditError(err.message || 'Unable to update team contact details.')
    } finally {
      setSavingEdit(false)
    }
  }

  const handleSubmitProjectTitle = async (e) => {
    e.preventDefault()
    setTitleError('')
    setNotice('')
    const cleaned = titleInput.trim()
    if (cleaned.length < 5) {
      setTitleError('Project title must be at least 5 characters long.')
      return
    }
    setTitleSubmitting(true)
    try {
      const updatedTitle = await api.submitStudentProjectTitle({
        title: cleaned,
        description: titleDescInput.trim() || null,
      })
      setTeam((prev) => (prev ? { ...prev, project_title: updatedTitle } : prev))
      setTitleInput('')
      setTitleDescInput('')
      setNotice('Project title submitted for faculty review.')
    } catch (err) {
      setTitleError(err.message || 'Unable to submit project title.')
    } finally {
      setTitleSubmitting(false)
    }
  }

  const handleSubmitWeeklyActivity = async (e, act) => {
    e.preventDefault()
    setError('')
    setNotice('')
    const draft = weeklyDrafts[act.id] || {}
    const progressDesc = (draft.progress_description ?? draft.work_summary ?? '').trim()
    const workCompleted = (draft.work_completed ?? '').trim()
    if (progressDesc.length < 3 || workCompleted.length < 3) {
      setError('Please provide both Progress Description and Work Completed (min 3 characters).')
      return
    }
    setSavingActivityId(act.id)
    try {
      const fd = new FormData()
      fd.append('progress_description', progressDesc)
      fd.append('work_completed', workCompleted)
      if (draft.challenges_faced?.trim()) fd.append('challenges_faced', draft.challenges_faced.trim())
      if (draft.github_url?.trim()) fd.append('github_url', draft.github_url.trim())
      if (draft.deployment_url?.trim()) fd.append('deployment_url', draft.deployment_url.trim())
      if (draft.document) fd.append('document', draft.document)
      if (draft.screenshot) fd.append('screenshot', draft.screenshot)

      const updated = await api.submitStudentWeeklyActivity(act.id, fd)
      setWeeklyActivities((prev) => prev.map((a) => (a.id === updated.id ? updated : a)))
      setNotice(`Submitted Week ${act.week_number} weekly activity successfully.`)
    } catch (err) {
      setError(err.message || 'Unable to submit weekly activity.')
    } finally {
      setSavingActivityId(null)
    }
  }

  return (
    <div className="mx-auto max-w-5xl px-4 py-8 sm:px-6 space-y-5">
      {notice && <AlertBanner type="success">{notice}</AlertBanner>}
      {showRegistrationSuccess ? (
        <AlertBanner type="success" title="Your team has been successfully registered!">
          Team {team.team_number} has been saved and locked. Review your team details below and click Next to proceed to Faculty Selection.
        </AlertBanner>
      ) : (
        <AlertBanner type="info" title="Team Registration Locked">
          Your registration is already completed. You are a member of Team {team.team_number}. You cannot register another team.
        </AlertBanner>
      )}
      <div className="rounded-3xl border border-slate-200 bg-white shadow-sm overflow-hidden">
        <div className="bg-[#010D47] px-6 py-6 text-white sm:px-8 border-b border-[#00FFFF]/30">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <div className="inline-flex items-center gap-1.5 rounded-full border border-[#00FFFF]/40 bg-white/10 px-3 py-1 text-xs font-bold text-[#00FFFF] mb-2">
                <Lock className="h-3.5 w-3.5" />
                REGISTRATION STATUS: ALREADY REGISTERED
              </div>
              <h1 className="text-2xl sm:text-3xl font-extrabold text-white">
                Team {team.team_number}
              </h1>
              <p className="text-sm text-slate-200 mt-1">
                {team.academic_year || 'Unclassified'} • {team.team_size} Members • Sections:{' '}
                {[...new Set((team.members || []).map((m) => m.section))].join(', ')} • Submitted{' '}
                {new Date(team.submitted_at).toLocaleString()}
              </p>
            </div>

            <div className="w-full sm:w-auto rounded-2xl bg-white/10 px-4 py-3 text-left sm:text-right border border-[#00FFFF]/25 space-y-1.5">
              <p className="text-[11px] uppercase tracking-wider text-[#00FFFF] font-semibold">
                Team Leader
              </p>
              <p className="text-sm font-bold text-white">{team.leader_name}</p>
              <p className="text-xs text-slate-200">
                {team.leader_registration_number}
              </p>
            </div>
          </div>
        </div>

        <div className="p-4 sm:p-8 space-y-6">
          {/* Team Members Header + Add Member (Team Leader Only) */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-base font-extrabold text-[#010D47]">
                Team Members ({team.members?.length || 0} / 4)
              </h2>
              <p className="text-xs text-slate-500">
                {isTeamLeader
                  ? 'As Team Leader, you can edit permitted member contact details or add members up to 4.'
                  : 'Read-only view. Only the Team Leader can add members or edit contact details.'}
              </p>
            </div>
            {isTeamLeader && (team.team_size || 0) < 4 && (
              <button
                type="button"
                onClick={() => {
                  setAddRegNo('')
                  setAddVerifiedStudent(null)
                  setAddMobile('')
                  setAddEmail('')
                  setAddGithub('')
                  setAddLinkedin('')
                  setAddMemberError('')
                  setAddMemberOpen(true)
                }}
                className="inline-flex items-center gap-1.5 rounded-xl bg-[#010D47] px-3.5 py-2 text-xs font-bold text-[#00FFFF] hover:bg-[#021670] transition cursor-pointer"
              >
                <UserPlus className="h-3.5 w-3.5" />
                Add Member
              </button>
            )}
          </div>

          {/* Mobile Member Cards (< 768px) */}
          <div className="md:hidden space-y-3">
            {team.members.map((m) => (
              <div
                key={m.id}
                className={`rounded-2xl border p-4 space-y-2.5 ${
                  m.is_leader
                    ? 'border-[#010D47]/30 bg-[#F5F7FC]'
                    : 'border-slate-200 bg-white'
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2 min-w-0">
                    <span className="text-xs font-bold text-[#010D47]">
                      #{m.member_order}
                    </span>
                    <span className="text-sm font-bold text-[#010D47] truncate">
                      {m.student_name}
                    </span>
                    {user?.identifier === m.registration_number && (
                      <span className="rounded-full bg-[#FF6600] px-2 py-0.5 text-[10px] font-bold uppercase text-white">
                        YOU
                      </span>
                    )}
                  </div>
                  {(m.is_leader || m.member_order === 1) && (
                    <span className="inline-flex items-center gap-1 rounded-full bg-[#010D47] border border-[#00FFFF]/40 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-[#00FFFF]">
                      <Crown className="h-3 w-3 text-[#FF6600]" />
                      TEAM LEADER
                    </span>
                  )}
                </div>
                <div className="grid grid-cols-2 gap-x-3 gap-y-1 text-xs text-slate-600">
                  <div>
                    <span className="font-semibold text-[#010D47]">Reg. No:</span>{' '}
                    <span className="font-mono font-semibold">{m.registration_number}</span>
                  </div>
                  <div>
                    <span className="font-semibold text-[#010D47]">Section:</span>{' '}
                    {m.section}
                  </div>
                  <div>
                    <span className="font-semibold text-[#010D47]">Gender:</span>{' '}
                    {m.gender}
                  </div>
                  <div>
                    <span className="font-semibold text-[#010D47]">CGPA:</span>{' '}
                    {m.cgpa_display || formatCgpaDisplay(m.cgpa)}
                  </div>
                </div>
                <div className="text-xs text-slate-600 space-y-0.5 break-all">
                  <div>{m.mobile_number}</div>
                  <div className="text-slate-500">{m.email}</div>
                </div>
                <div className="flex flex-wrap items-center justify-between gap-3 pt-1 text-xs">
                  <div className="flex flex-wrap gap-4">
                    <a
                      href={m.github_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 font-bold text-[#010D47] hover:text-[#FF6600]"
                    >
                      GitHub <ExternalLink className="h-3 w-3" />
                    </a>
                    <a
                      href={m.linkedin_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 font-bold text-[#010D47] hover:text-[#FF6600]"
                    >
                      LinkedIn <ExternalLink className="h-3 w-3" />
                    </a>
                  </div>
                  {isTeamLeader && (
                    <button
                      type="button"
                      onClick={() => openEditModal(m)}
                      className="inline-flex items-center gap-1 rounded-lg bg-[#FF6600] px-2.5 py-1 text-[11px] font-bold text-white hover:bg-[#e55a00] transition cursor-pointer"
                    >
                      <Pencil className="h-3 w-3" />
                      Edit
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>

          <div className="hidden md:block overflow-x-auto rounded-2xl border border-slate-200">
            <table className="min-w-full divide-y divide-slate-200 text-sm">
              <thead className="bg-[#010D47] text-white">
                <tr className="text-left text-xs font-bold uppercase tracking-wider">
                  <th className="px-4 py-3">#</th>
                  <th className="px-4 py-3">Student</th>
                  <th className="px-4 py-3">Reg. No</th>
                  <th className="px-4 py-3">Gender</th>
                  <th className="px-4 py-3">Section</th>
                  <th className="px-4 py-3">CGPA</th>
                  <th className="px-4 py-3">Contact</th>
                  <th className="px-4 py-3">Profiles</th>
                  {isTeamLeader && <th className="px-4 py-3 text-right">Edit</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 bg-white">
                {team.members.map((m) => (
                  <tr key={m.id} className={m.is_leader ? 'bg-[#F5F7FC]' : ''}>
                    <td className="px-4 py-3 font-bold text-[#010D47]">
                      {m.member_order}
                    </td>
                    <td className="px-4 py-3 font-semibold text-[#010D47]">
                      <div className="flex flex-wrap items-center gap-2">
                        <span>{m.student_name}</span>
                        {user?.identifier === m.registration_number && (
                          <span className="rounded-full bg-[#FF6600] px-2 py-0.5 text-[10px] font-bold uppercase text-white">
                            YOU
                          </span>
                        )}
                        {(m.is_leader || m.member_order === 1) && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-[#010D47] border border-[#00FFFF]/40 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-[#00FFFF]">
                            <Crown className="h-3 w-3 text-[#FF6600]" />
                            TEAM LEADER
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="px-4 py-3 font-mono text-xs font-semibold text-[#010D47]">
                      {m.registration_number}
                    </td>
                    <td className="px-4 py-3 text-slate-700">{m.gender}</td>
                    <td className="px-4 py-3 font-semibold text-[#010D47]">
                      {m.section}
                    </td>
                    <td className="px-4 py-3 font-semibold text-[#010D47]">
                      {m.cgpa_display || formatCgpaDisplay(m.cgpa)}
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-600">
                      <div>{m.mobile_number}</div>
                      <div className="text-slate-500">{m.email}</div>
                    </td>
                    <td className="px-4 py-3 text-xs space-y-1">
                      <div>
                        <a
                          href={m.github_url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 font-bold text-[#010D47] hover:text-[#FF6600]"
                        >
                          GitHub <ExternalLink className="h-3 w-3" />
                        </a>
                      </div>
                      <div>
                        <a
                          href={m.linkedin_url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 font-bold text-[#010D47] hover:text-[#FF6600]"
                        >
                          LinkedIn <ExternalLink className="h-3 w-3" />
                        </a>
                      </div>
                    </td>
                    {isTeamLeader && (
                      <td className="px-4 py-3 text-right">
                        <button
                          type="button"
                          onClick={() => openEditModal(m)}
                          className="inline-flex items-center gap-1 rounded-lg bg-[#FF6600] px-2.5 py-1.5 text-xs font-bold text-white hover:bg-[#e55a00] transition cursor-pointer"
                        >
                          <Pencil className="h-3 w-3" />
                          Edit
                        </button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Faculty Visit Records Section */}
          {/* Project Reviews & Progress */}
          <div className="rounded-2xl border border-slate-200 bg-white p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-base font-extrabold text-[#010D47]">
                Project Reviews &amp; Progress ({teamReviews?.total_reviews || 0})
              </h2>
              <span className="rounded-full bg-[#010D47] px-3 py-0.5 text-xs font-bold text-[#00FFFF]">
                Progress: {teamReviews?.latest_progress_percentage || 0}%
              </span>
            </div>
            <div className="h-2.5 rounded-full bg-slate-100 overflow-hidden">
              <div
                className="h-full bg-emerald-600 transition-all"
                style={{ width: `${teamReviews?.latest_progress_percentage || 0}%` }}
              />
            </div>
            {!teamReviews?.reviews?.length ? (
              <p className="text-xs text-slate-500">
                No project reviews have been recorded by your faculty guide yet.
              </p>
            ) : (
              <div className="space-y-2.5">
                {teamReviews.reviews.map((r) => (
                  <div key={r.id} className="rounded-xl border border-slate-200 bg-[#F5F7FC] p-3.5 text-xs space-y-1">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-extrabold text-[#010D47]">
                        #{r.review_number} • {r.review_stage} ({r.progress_percentage}%)
                      </span>
                      <span className="rounded-full bg-white border border-slate-200 px-2.5 py-0.5 text-[10px] font-bold text-[#010D47]">
                        {r.review_status} • {r.review_date}
                      </span>
                    </div>
                    <p className="text-slate-700">{r.faculty_remarks}</p>
                    <p className="text-[11px] text-slate-500">
                      Reviewed by {r.faculty_name}
                      {r.next_review_date ? ` • Next Review: ${r.next_review_date}` : ''}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="rounded-2xl border border-slate-200 bg-white p-5 space-y-4">
            <h2 className="text-base font-extrabold text-[#010D47]">
              Recorded Faculty Visits ({teamVisits.length})
            </h2>
            {teamVisits.length === 0 ? (
              <p className="text-xs text-slate-500">
                No faculty visit photographs have been uploaded for your team yet.
              </p>
            ) : (
              <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                {teamVisits.map((v) => {
                  const lat = v.device_latitude ?? v.exif_latitude
                  const lon = v.device_longitude ?? v.exif_longitude
                  return (
                    <div
                      key={v.id}
                      className="rounded-xl border border-slate-200 bg-slate-50 p-4 space-y-2 text-xs"
                    >
                      <AuthorizedImage
                        path={api.getStudentVisitPhotoPath(v.id)}
                        alt={`Faculty visit for ${team.team_number}`}
                        className="h-44 w-full rounded-xl object-cover border border-slate-200 bg-white"
                      />
                      <p className="text-slate-700">
                        <strong>Recorded On:</strong>{' '}
                        {new Date(v.uploaded_at).toLocaleString()}
                      </p>
                      {lat !== null && lat !== undefined && lon !== null && lon !== undefined ? (
                        <p className="text-slate-700">
                          <strong>GPS Location:</strong> {lat}, {lon}{' '}
                          <a
                            href={`https://www.openstreetmap.org/?mlat=${lat}&mlon=${lon}#map=17/${lat}/${lon}`}
                            target="_blank"
                            rel="noreferrer"
                            className="font-bold text-blue-700 hover:underline ml-1"
                          >
                            View Map
                          </a>
                        </p>
                      ) : (
                        <p className="text-slate-500">GPS Location: Unavailable ({v.gps_status})</p>
                      )}
                      {v.remarks && (
                        <p className="text-slate-700">
                          <strong>Faculty Remarks:</strong> {v.remarks}
                        </p>
                      )}
                    </div>
                  )
                })}
              </div>
            )}
          </div>

          {team.terms_acceptance && (
            <div className="flex items-start gap-3 rounded-2xl border border-emerald-200 bg-emerald-50 p-4 text-xs sm:text-sm text-emerald-900">
              <ShieldCheck className="h-5 w-5 text-emerald-600 shrink-0 mt-0.5" />
              <div>
                <p className="font-bold">
                  Terms Accepted on{' '}
                  {new Date(team.terms_acceptance.accepted_at).toLocaleString()}
                </p>
                <p className="mt-1 text-emerald-800">
                  {team.terms_acceptance.confirmation_text}
                </p>
              </div>
            </div>
          )}

          {team.updated_at && (
            <p className="text-xs text-slate-500">
              Last contact update: {new Date(team.updated_at).toLocaleString()}
              {team.updated_by ? ` by ${team.updated_by}` : ''}
            </p>
          )}

          {/* Project Title Submission & Review Section */}
          {(() => {
            const pt = team.project_title || { status: 'NOT_SUBMITTED', history: [] }
            const ptStatus = pt.status || 'NOT_SUBMITTED'
            const hasFaculty = Boolean(team.allocated_faculty_id)
            const approvalSt = (team.approval_status || (hasFaculty ? 'PENDING' : 'NOT_SELECTED')).toUpperCase()
            const isFacultyApproved = hasFaculty && approvalSt === 'APPROVED'
            const canSubmitOrRevise =
              isTeamLeader &&
              isFacultyApproved &&
              (ptStatus === 'NOT_SUBMITTED' || ptStatus === 'REJECTED')
            const tone =
              ptStatus === 'APPROVED'
                ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
                : ptStatus === 'REJECTED'
                ? 'border-red-200 bg-red-50 text-red-900'
                : ptStatus === 'PENDING_REVIEW' || ptStatus === 'RESUBMITTED'
                ? 'border-amber-200 bg-amber-50 text-amber-900'
                : 'border-slate-200 bg-slate-50 text-slate-800'

            return (
              <div className="rounded-2xl border border-slate-200 bg-white p-5 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <BookOpen className="h-5 w-5 text-[#FF6600]" />
                    <h2 className="text-base font-extrabold text-[#010D47]">
                      Project Title &amp; Review
                    </h2>
                  </div>
                  <span
                    className={`rounded-full border px-3 py-1 text-xs font-bold ${tone}`}
                  >
                    {ptStatus.replace(/_/g, ' ')}
                  </span>
                </div>

                {!hasFaculty || approvalSt === 'NOT_SELECTED' ? (
                  <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 space-y-2.5 text-xs">
                    <p className="font-extrabold text-[#010D47]">Faculty Guide Not Selected</p>
                    <p className="text-slate-600">
                      Your previous faculty allocation has been cleared by the administrator. Please select an available faculty guide again to continue your project.
                    </p>
                    <Link to="/faculty-guide" className="btn-primary inline-flex py-1.5 px-4 text-xs">
                      Select Faculty Guide
                    </Link>
                  </div>
                ) : approvalSt === 'PENDING' ? (
                  <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 space-y-1.5 text-xs text-amber-900">
                    <p className="font-extrabold">Faculty Approval Pending</p>
                    <p>
                      Your team must be approved by your selected faculty guide before you can submit your project title. Please meet your faculty guide and wait for approval.
                    </p>
                  </div>
                ) : approvalSt === 'REJECTED' ? (
                  <div className="rounded-xl border border-red-200 bg-red-50 p-4 space-y-2.5 text-xs text-red-900">
                    <p className="font-extrabold">Faculty Approval Rejected</p>
                    <p>
                      Your selected faculty has rejected your team. Please review the rejection reason and choose another available faculty guide.
                    </p>
                    {team.rejection_reason && (
                      <p>
                        <strong>Rejection Reason:</strong> {team.rejection_reason}
                      </p>
                    )}
                    <Link to="/faculty-guide" className="btn-primary inline-flex py-1.5 px-4 text-xs">
                      Choose Another Faculty
                    </Link>
                  </div>
                ) : (
                  <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs font-bold text-emerald-800">
                    Faculty Approved – Project Title Submission Enabled
                  </div>
                )}

                {pt.current_title ? (
                  <div className={`rounded-xl border p-4 space-y-1.5 text-xs ${tone}`}>
                    <p className="text-sm font-extrabold">{pt.current_title}</p>
                    {pt.description && <p className="opacity-90">{pt.description}</p>}
                    <div className="flex flex-wrap gap-x-4 gap-y-1 pt-1 opacity-85">
                      {pt.submitted_at && (
                        <span>
                          Submitted: {new Date(pt.submitted_at).toLocaleString()}
                        </span>
                      )}
                      {pt.updated_at && (
                        <span>
                          Last Updated: {new Date(pt.updated_at).toLocaleString()}
                        </span>
                      )}
                      {pt.reviewed_at && (
                        <span>
                          Reviewed: {new Date(pt.reviewed_at).toLocaleString()}
                        </span>
                      )}
                      {pt.reviewed_by_faculty_name && (
                        <span>Faculty: {pt.reviewed_by_faculty_name}</span>
                      )}
                    </div>
                    {ptStatus === 'REJECTED' && (
                      <div className="mt-2 rounded-lg bg-white/80 p-3 text-red-900 space-y-1">
                        {pt.rejection_reason && (
                          <p>
                            <strong>Reason for Rejection:</strong> {pt.rejection_reason}
                          </p>
                        )}
                        {pt.faculty_suggestions && (
                          <p>
                            <strong>Faculty Suggestions:</strong> {pt.faculty_suggestions}
                          </p>
                        )}
                      </div>
                    )}
                  </div>
                ) : isFacultyApproved ? (
                  <p className="text-xs text-slate-600">
                    Status: <strong>NOT SUBMITTED</strong>.{' '}
                    {isTeamLeader
                      ? 'Submit your team project title below for faculty review.'
                      : 'Waiting for your team leader to submit the project title.'}
                  </p>
                ) : null}

                {canSubmitOrRevise && (
                  <form onSubmit={handleSubmitProjectTitle} className="space-y-3 pt-1">
                    {titleError && <AlertBanner type="error">{titleError}</AlertBanner>}
                    <div>
                      <label className="block text-xs font-bold uppercase text-[#010D47] mb-1">
                        {ptStatus === 'REJECTED'
                          ? 'Revised Project Title *'
                          : 'Project Title *'}
                      </label>
                      <input
                        type="text"
                        required
                        value={titleInput}
                        onChange={(e) => setTitleInput(e.target.value)}
                        placeholder="Enter your project title (minimum 5 characters)"
                        className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm text-[#010D47]"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-bold uppercase text-[#010D47] mb-1">
                        Brief Description (Optional)
                      </label>
                      <textarea
                        rows={2}
                        value={titleDescInput}
                        onChange={(e) => setTitleDescInput(e.target.value)}
                        placeholder="Short summary of project scope or objective"
                        className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm text-[#010D47]"
                      />
                    </div>
                    <button
                      type="submit"
                      disabled={titleSubmitting}
                      className="btn-primary py-2 px-5 text-xs sm:text-sm"
                    >
                      {titleSubmitting
                        ? 'Submitting...'
                        : ptStatus === 'REJECTED'
                        ? 'Resubmit Project Title'
                        : 'Submit Project Title'}
                    </button>
                  </form>
                )}

                {Array.isArray(pt.history) && pt.history.length > 0 && (
                  <div>
                    <button
                      type="button"
                      onClick={() => setShowTitleHistory((v) => !v)}
                      className="text-xs font-bold text-[#010D47] hover:text-[#FF6600] cursor-pointer"
                    >
                      {showTitleHistory
                        ? 'Hide Submission History'
                        : `View Submission & Review History (${pt.history.length})`}
                    </button>
                    {showTitleHistory && (
                      <div className="mt-2 space-y-2">
                        {pt.history.map((h) => (
                          <div
                            key={h.id}
                            className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs space-y-1"
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <span className="font-bold text-[#010D47]">
                                v{h.version}: {h.title}
                              </span>
                              <span className="font-bold text-slate-600">
                                {h.status.replace(/_/g, ' ')}
                              </span>
                            </div>
                            <p className="text-slate-500">
                              Submitted {new Date(h.submitted_at).toLocaleString()} by{' '}
                              {h.submitted_by}
                              {h.reviewed_at
                                ? ` • Reviewed ${new Date(h.reviewed_at).toLocaleString()}`
                                : ''}
                            </p>
                            {h.rejection_reason && (
                              <p className="text-red-800">
                                <strong>Reason:</strong> {h.rejection_reason}
                              </p>
                            )}
                            {h.faculty_suggestions && (
                              <p className="text-slate-700">
                                <strong>Suggestions:</strong> {h.faculty_suggestions}
                              </p>
                            )}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>
            )
          })()}

          {/* Weekly Activities Dashboard & Submissions Section */}
          {(() => {
            const totalActs = weeklyActivities.length
            const completedActs = weeklyActivities.filter((a) => a.current_status === 'COMPLETED').length
            const overdueActs = weeklyActivities.filter((a) => a.is_overdue).length
            const pendingActs = weeklyActivities.filter((a) => a.current_status !== 'COMPLETED').length
            const progressPct = totalActs > 0 ? Math.round((completedActs / totalActs) * 100) : 0
            const dueSoonActs = weeklyActivities.filter((a) => a.due_soon)
            const revisionActs = weeklyActivities.filter((a) => a.current_status === 'REVISION_REQUIRED')

            const statusBadgeClass = (act) => {
              if (act.is_overdue && act.current_status !== 'COMPLETED') return 'bg-red-100 text-red-800 border-red-200'
              const st = act.current_status
              if (st === 'COMPLETED') return 'bg-emerald-100 text-emerald-800 border-emerald-200'
              if (st === 'IN_PROGRESS') return 'bg-blue-100 text-blue-800 border-blue-200'
              if (st === 'SUBMITTED') return 'bg-orange-100 text-orange-800 border-orange-200'
              if (st === 'UNDER_REVIEW') return 'bg-purple-100 text-purple-800 border-purple-200'
              if (st === 'REVISION_REQUIRED') return 'bg-red-100 text-orange-900 border-red-300'
              return 'bg-slate-200 text-slate-700 border-slate-300'
            }

            return (
              <div className="rounded-2xl border border-slate-200 bg-white p-5 space-y-5">
                <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-4">
                  <div>
                    <h2 className="text-base sm:text-lg font-extrabold text-[#010D47]">
                      Weekly Activities
                    </h2>
                    <p className="text-xs text-slate-500">
                      Team {team.team_number} • {team.academic_year || 'Academic Year'} • Guide:{' '}
                      <strong className="text-[#010D47]">{team.allocated_faculty_name || 'Not Assigned'}</strong>
                    </p>
                  </div>
                  <span className="rounded-full bg-[#010D47] px-3 py-1 text-xs font-bold text-[#00FFFF]">
                    Overall Progress: {progressPct}%
                  </span>
                </div>

                {/* Dashboard Summary Cards */}
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
                  {[
                    { label: 'Total Activities', val: totalActs, tone: 'bg-[#F5F7FC] border-slate-200 text-[#010D47]' },
                    { label: 'Completed', val: completedActs, tone: 'bg-emerald-50 border-emerald-200 text-emerald-800' },
                    { label: 'Pending', val: pendingActs, tone: 'bg-amber-50 border-amber-200 text-amber-800' },
                    { label: 'Overdue', val: overdueActs, tone: 'bg-red-50 border-red-200 text-red-800' },
                    { label: 'Progress %', val: `${progressPct}%`, tone: 'bg-blue-50 border-blue-200 text-blue-800' },
                  ].map((c) => (
                    <div key={c.label} className={`rounded-xl border p-3 text-center ${c.tone}`}>
                      <p className="text-[10px] font-bold uppercase opacity-80">{c.label}</p>
                      <p className="mt-1 text-lg font-black">{c.val}</p>
                    </div>
                  ))}
                </div>

                <div className="h-2.5 rounded-full bg-slate-100 overflow-hidden">
                  <div className="h-full bg-emerald-600 transition-all" style={{ width: `${progressPct}%` }} />
                </div>

                {/* Notifications & Deadlines */}
                {dueSoonActs.length > 0 && (
                  <AlertBanner type="warning" title="Upcoming Deadline Reminder">
                    {dueSoonActs.length} weekly activity(s) due within 48 hours:{' '}
                    {dueSoonActs.map((a) => `Week ${a.week_number} (${a.due_date})`).join(', ')}.
                  </AlertBanner>
                )}
                {revisionActs.length > 0 && (
                  <AlertBanner type="error" title="Revision Requested by Faculty">
                    {revisionActs.length} weekly activity(s) require revision. Please review faculty remarks and resubmit.
                  </AlertBanner>
                )}

                {weeklyActivities.length === 0 ? (
                  <p className="text-xs text-slate-500">
                    No weekly activities have been assigned by your faculty guide yet.
                  </p>
                ) : (
                  <div className="space-y-4">
                    {weeklyActivities.map((act) => {
                      const draft = weeklyDrafts[act.id] || {
                        progress_description: act.work_summary || '',
                        work_completed: act.work_completed || '',
                        challenges_faced: act.challenges_faced || '',
                        github_url: act.github_url || '',
                        deployment_url: act.deployment_url || '',
                        document: null,
                        screenshot: null,
                      }
                      const showDetails = Boolean(expandedActivityIds[act.id])
                      return (
                        <div
                          key={act.id}
                          className="rounded-2xl border border-slate-200 bg-slate-50/70 p-4 space-y-3 text-xs"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="rounded-full bg-orange-100 px-2.5 py-0.5 font-bold text-orange-800">
                                Week {act.week_number}
                              </span>
                              <span className="font-extrabold text-sm text-[#010D47]">
                                {act.title}
                              </span>
                              {act.due_soon && (
                                <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-bold text-amber-800">
                                  Due Soon
                                </span>
                              )}
                            </div>
                            <div className="flex items-center gap-2">
                              <span className={`rounded-full border px-2.5 py-0.5 font-bold ${statusBadgeClass(act)}`}>
                                {act.is_overdue && act.current_status !== 'COMPLETED'
                                  ? 'OVERDUE'
                                  : act.current_status.replace(/_/g, ' ')}
                              </span>
                              <button
                                type="button"
                                onClick={() =>
                                  setExpandedActivityIds((prev) => ({
                                    ...prev,
                                    [act.id]: !prev[act.id],
                                  }))
                                }
                                className="rounded-xl border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-bold text-[#010D47] hover:bg-slate-100 cursor-pointer"
                              >
                                {showDetails ? 'Hide Details' : 'Activity Details'}
                              </button>
                            </div>
                          </div>

                          <p className="text-slate-700">{act.description}</p>
                          <div className="flex flex-wrap gap-x-4 gap-y-1 text-slate-500">
                            <span>Assigned: {act.start_date}</span>
                            <span>Due: <strong className="text-[#010D47]">{act.due_date}</strong></span>
                            <span>Expected Deliverables: {act.expected_work}</span>
                          </div>

                          {act.faculty_remarks && (
                            <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-amber-900">
                              <strong>Faculty Remarks:</strong> {act.faculty_remarks}
                            </div>
                          )}

                          {showDetails && (
                            <div className="rounded-xl border border-slate-200 bg-white p-3.5 space-y-2">
                              {act.requirements && (
                                <p><strong>Requirements:</strong> {act.requirements}</p>
                              )}
                              {act.instructions && (
                                <p><strong>Instructions:</strong> {act.instructions}</p>
                              )}
                              {act.reference_links && (
                                <p><strong>Reference Links:</strong> {act.reference_links}</p>
                              )}
                              {act.work_summary && (
                                <p><strong>Latest Progress:</strong> {act.work_summary}</p>
                              )}
                              {act.work_completed && (
                                <p><strong>Work Completed:</strong> {act.work_completed}</p>
                              )}
                              {act.challenges_faced && (
                                <p><strong>Challenges Faced:</strong> {act.challenges_faced}</p>
                              )}
                              <div className="flex flex-wrap gap-3">
                                {act.github_url && (
                                  <a href={act.github_url} target="_blank" rel="noreferrer" className="font-bold text-blue-700 underline">
                                    GitHub Repo
                                  </a>
                                )}
                                {act.deployment_url && (
                                  <a href={act.deployment_url} target="_blank" rel="noreferrer" className="font-bold text-blue-700 underline">
                                    Deployment URL
                                  </a>
                                )}
                              </div>
                              {act.attachments?.length > 0 && (
                                <div className="flex flex-wrap gap-2 pt-1">
                                  {act.attachments.map((att) => (
                                    <span key={att.id} className="rounded-lg bg-slate-100 px-2.5 py-1 text-[11px] font-semibold text-[#010D47]">
                                      {att.attachment_kind}: {att.file_name}
                                    </span>
                                  ))}
                                </div>
                              )}
                            </div>
                          )}

                          {isTeamLeader && !act.is_locked && (
                            <form
                              onSubmit={(e) => handleSubmitWeeklyActivity(e, act)}
                              className="rounded-xl border border-slate-200 bg-white p-3.5 space-y-3"
                            >
                              <p className="font-extrabold text-[#010D47] uppercase text-[11px]">
                                Submit Weekly Activity Progress
                              </p>
                              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                                <div>
                                  <label className="block text-[10px] font-bold uppercase text-slate-600 mb-1">
                                    Progress Description *
                                  </label>
                                  <input
                                    type="text"
                                    required
                                    value={draft.progress_description}
                                    onChange={(e) =>
                                      setWeeklyDrafts((prev) => ({
                                        ...prev,
                                        [act.id]: { ...draft, progress_description: e.target.value },
                                      }))
                                    }
                                    placeholder="Describe current progress..."
                                    className="w-full rounded-xl border border-slate-300 px-3 py-1.5 text-xs"
                                  />
                                </div>
                                <div>
                                  <label className="block text-[10px] font-bold uppercase text-slate-600 mb-1">
                                    Work Completed *
                                  </label>
                                  <input
                                    type="text"
                                    required
                                    value={draft.work_completed}
                                    onChange={(e) =>
                                      setWeeklyDrafts((prev) => ({
                                        ...prev,
                                        [act.id]: { ...draft, work_completed: e.target.value },
                                      }))
                                    }
                                    placeholder="Tasks completed this week..."
                                    className="w-full rounded-xl border border-slate-300 px-3 py-1.5 text-xs"
                                  />
                                </div>
                                <div>
                                  <label className="block text-[10px] font-bold uppercase text-slate-600 mb-1">
                                    Challenges Faced (Optional)
                                  </label>
                                  <input
                                    type="text"
                                    value={draft.challenges_faced}
                                    onChange={(e) =>
                                      setWeeklyDrafts((prev) => ({
                                        ...prev,
                                        [act.id]: { ...draft, challenges_faced: e.target.value },
                                      }))
                                    }
                                    placeholder="Any blockers..."
                                    className="w-full rounded-xl border border-slate-300 px-3 py-1.5 text-xs"
                                  />
                                </div>
                                <div className="grid grid-cols-2 gap-2">
                                  <div>
                                    <label className="block text-[10px] font-bold uppercase text-slate-600 mb-1">
                                      GitHub URL (Optional)
                                    </label>
                                    <input
                                      type="url"
                                      value={draft.github_url}
                                      onChange={(e) =>
                                        setWeeklyDrafts((prev) => ({
                                          ...prev,
                                          [act.id]: { ...draft, github_url: e.target.value },
                                        }))
                                      }
                                      placeholder="https://github.com/..."
                                      className="w-full rounded-xl border border-slate-300 px-2.5 py-1.5 text-xs"
                                    />
                                  </div>
                                  <div>
                                    <label className="block text-[10px] font-bold uppercase text-slate-600 mb-1">
                                      Deployment URL (Optional)
                                    </label>
                                    <input
                                      type="url"
                                      value={draft.deployment_url}
                                      onChange={(e) =>
                                        setWeeklyDrafts((prev) => ({
                                          ...prev,
                                          [act.id]: { ...draft, deployment_url: e.target.value },
                                        }))
                                      }
                                      placeholder="https://..."
                                      className="w-full rounded-xl border border-slate-300 px-2.5 py-1.5 text-xs"
                                    />
                                  </div>
                                </div>
                                <div>
                                  <label className="block text-[10px] font-bold uppercase text-slate-600 mb-1">
                                    Document / PDF Upload (Optional)
                                  </label>
                                  <input
                                    type="file"
                                    accept=".pdf,.doc,.docx,application/pdf"
                                    onChange={(e) =>
                                      setWeeklyDrafts((prev) => ({
                                        ...prev,
                                        [act.id]: { ...draft, document: e.target.files?.[0] || null },
                                      }))
                                    }
                                    className="w-full rounded-xl border border-slate-300 px-2.5 py-1 text-xs"
                                  />
                                </div>
                                <div>
                                  <label className="block text-[10px] font-bold uppercase text-slate-600 mb-1">
                                    Screenshot Upload (Optional)
                                  </label>
                                  <input
                                    type="file"
                                    accept="image/jpeg,image/png,image/webp"
                                    onChange={(e) =>
                                      setWeeklyDrafts((prev) => ({
                                        ...prev,
                                        [act.id]: { ...draft, screenshot: e.target.files?.[0] || null },
                                      }))
                                    }
                                    className="w-full rounded-xl border border-slate-300 px-2.5 py-1 text-xs"
                                  />
                                </div>
                              </div>
                              <div className="flex justify-end">
                                <button
                                  type="submit"
                                  disabled={savingActivityId === act.id}
                                  className="btn-primary py-2 px-5 text-xs"
                                >
                                  {savingActivityId === act.id ? 'Submitting...' : 'Submit Weekly Activity'}
                                </button>
                              </div>
                            </form>
                          )}
                          {act.is_locked && (
                            <p className="text-[11px] font-bold text-emerald-700">
                              Submission locked/completed by faculty guide.
                            </p>
                          )}
                        </div>
                      )
                    })}
                  </div>
                )}
              </div>
            )
          })()}

          {(() => {
            const isFacultyApproved =
              Boolean(team.allocated_faculty_id) &&
              (team.approval_status || '').toUpperCase() === 'APPROVED'
            return (
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 pt-5">
                {!isFacultyApproved && (
                  <p className="text-xs sm:text-sm text-slate-500">
                    Proceed to select your team&apos;s Faculty Guide.
                  </p>
                )}
                <Link
                  to="/faculty-guide"
                  className={`btn-primary py-2.5 px-6 text-sm ${isFacultyApproved ? 'ml-auto' : ''}`}
                >
                  Next
                  <ArrowRight className="h-4 w-4" />
                </Link>
              </div>
            )
          })()}
        </div>
      </div>

      {editOpen && isTeamLeader && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-xs"
          role="dialog"
          aria-modal="true"
        >
          <form
            onSubmit={handleSaveContact}
            className="w-full max-w-lg rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl space-y-4"
          >
            <div>
              <h3 className="text-lg font-extrabold text-[#010D47]">
                Edit Team Contact Details
              </h3>
              <p className="mt-1 text-xs text-slate-600">
                Only the team leader can update permitted contact details for members of Team {team.team_number}.
              </p>
            </div>

            {editError && <AlertBanner type="error">{editError}</AlertBanner>}

            <div>
              <label className="block text-xs font-bold uppercase text-[#010D47] mb-1">
                Editing Team Member
              </label>
              {(() => {
                const selectedMember = (team.members || []).find(
                  (m) => String(m.id) === String(editMemberId)
                )
                return (
                  <div className="rounded-xl border border-slate-200 bg-[#F5F7FC] px-3 py-2 text-sm font-bold text-[#010D47]">
                    {selectedMember
                      ? `${selectedMember.student_name} (${selectedMember.registration_number})${selectedMember.is_leader ? ' — Leader' : ''}`
                      : 'Selected Member'}
                  </div>
                )
              })()}
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="block text-xs font-bold uppercase text-[#010D47] mb-1">
                  Mobile Number *
                </label>
                <input
                  type="tel"
                  required
                  value={editMobile}
                  onChange={(e) => setEditMobile(e.target.value)}
                  placeholder="10-digit mobile number"
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-bold uppercase text-[#010D47] mb-1">
                  Email ID *
                </label>
                <input
                  type="email"
                  required
                  value={editEmail}
                  onChange={(e) => setEditEmail(e.target.value)}
                  placeholder="student@example.com"
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-bold uppercase text-[#010D47] mb-1">
                GitHub URL *
              </label>
              <input
                type="url"
                required
                value={editGithub}
                onChange={(e) => setEditGithub(e.target.value)}
                placeholder="https://github.com/username"
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              />
            </div>

            <div>
              <label className="block text-xs font-bold uppercase text-[#010D47] mb-1">
                LinkedIn URL *
              </label>
              <input
                type="url"
                required
                value={editLinkedin}
                onChange={(e) => setEditLinkedin(e.target.value)}
                placeholder="https://www.linkedin.com/in/username"
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              />
            </div>

            <div className="flex flex-col-reverse sm:flex-row justify-end gap-2.5 pt-2">
              <button
                type="button"
                disabled={savingEdit}
                onClick={() => setEditOpen(false)}
                className="rounded-xl border border-slate-300 px-4 py-2 text-xs font-bold text-slate-700 hover:bg-slate-100 cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={savingEdit}
                className="btn-primary px-4 py-2 text-xs"
              >
                {savingEdit ? 'Saving...' : 'Save Contact Details'}
              </button>
            </div>
          </form>
        </div>
      )}
      {addMemberOpen && isTeamLeader && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-xs"
          role="dialog"
          aria-modal="true"
        >
          <form
            onSubmit={handleAddMemberSubmit}
            className="w-full max-w-lg rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl space-y-4"
          >
            <div>
              <h3 className="text-lg font-extrabold text-[#010D47]">
                Add Team Member
              </h3>
              <p className="mt-1 text-xs text-slate-600">
                Add an eligible student to Team {team.team_number} (maximum 4 members).
              </p>
            </div>

            {addMemberError && <AlertBanner type="error">{addMemberError}</AlertBanner>}

            <div>
              <label className="block text-xs font-bold uppercase text-[#010D47] mb-1">
                Student Registration Number
              </label>
              <div className="flex gap-2">
                <input
                  type="text"
                  value={addRegNo}
                  onChange={(e) => {
                    setAddRegNo(e.target.value)
                    setAddVerifiedStudent(null)
                  }}
                  placeholder="e.g., 24091A0501"
                  className="flex-1 rounded-xl border border-slate-300 px-3 py-2 text-sm uppercase"
                />
                <button
                  type="button"
                  disabled={verifyingAddMember}
                  onClick={handleVerifyAddMember}
                  className="rounded-xl bg-[#010D47] px-3.5 py-2 text-xs font-bold text-[#00FFFF] hover:bg-[#021670] cursor-pointer"
                >
                  {verifyingAddMember ? 'Checking...' : 'Verify'}
                </button>
              </div>
              {addVerifiedStudent && (
                <p className="mt-1.5 text-xs font-semibold text-emerald-700">
                  Verified: {addVerifiedStudent.student_name} ({addVerifiedStudent.preloaded_section || '—'} • {addVerifiedStudent.preloaded_gender || '—'})
                </p>
              )}
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="block text-xs font-bold uppercase text-[#010D47] mb-1">
                  Mobile Number *
                </label>
                <input
                  type="text"
                  required
                  value={addMobile}
                  onChange={(e) => setAddMobile(e.target.value)}
                  placeholder="10-digit mobile"
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-bold uppercase text-[#010D47] mb-1">
                  Email ID *
                </label>
                <input
                  type="email"
                  required
                  value={addEmail}
                  onChange={(e) => setAddEmail(e.target.value)}
                  placeholder="student@rgmcet.edu.in"
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-bold uppercase text-[#010D47] mb-1">
                GitHub URL *
              </label>
              <input
                type="text"
                required
                value={addGithub}
                onChange={(e) => setAddGithub(e.target.value)}
                placeholder="https://github.com/username"
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              />
            </div>

            <div>
              <label className="block text-xs font-bold uppercase text-[#010D47] mb-1">
                LinkedIn URL *
              </label>
              <input
                type="text"
                required
                value={addLinkedin}
                onChange={(e) => setAddLinkedin(e.target.value)}
                placeholder="https://www.linkedin.com/in/username"
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              />
            </div>

            <div className="flex flex-col-reverse sm:flex-row justify-end gap-2.5 pt-2">
              <button
                type="button"
                disabled={savingAddMember}
                onClick={() => setAddMemberOpen(false)}
                className="rounded-xl border border-slate-300 px-4 py-2 text-xs font-bold text-slate-700 hover:bg-slate-100 cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={savingAddMember || !addVerifiedStudent}
                className="btn-primary px-4 py-2 text-xs"
              >
                {savingAddMember ? 'Adding...' : 'Add Member'}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  )
}
