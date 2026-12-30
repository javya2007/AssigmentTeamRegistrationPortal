import { useCallback, useEffect, useState } from 'react'
import { Download, Eye, RefreshCw, Search, X } from 'lucide-react'
import { api } from '../../services/api'
import AlertBanner from '../AlertBanner'

function statusBadgeClasses(statusLabel) {
  const s = String(statusLabel || '').toUpperCase()
  if (s === 'FINAL ACCEPTED') {
    return 'bg-emerald-800 text-white'
  }
  if (s === 'APPROVED') {
    return 'bg-emerald-100 text-emerald-800'
  }
  if (s === 'PENDING APPROVAL' || s === 'PENDING') {
    return 'bg-amber-100 text-amber-800'
  }
  if (s === 'REJECTED') {
    return 'bg-red-100 text-red-800'
  }
  if (s === 'PARTIALLY FINALIZED') {
    return 'bg-cyan-100 text-cyan-800'
  }
  if (s === 'CANCELLED' || s === 'NOT ALLOCATED' || s === 'OPEN') {
    return 'bg-slate-200 text-slate-700'
  }
  return 'bg-slate-100 text-slate-700'
}

function formatDateTime(val) {
  if (!val) return '—'
  try {
    return new Date(val).toLocaleString()
  } catch {
    return String(val)
  }
}

function TeamGroupTable({ title, teams, emptyText }) {
  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <h4 className="text-xs font-extrabold uppercase tracking-wide text-[#010D47]">
          {title} ({teams.length})
        </h4>
      </div>
      {teams.length === 0 ? (
        <p className="rounded-xl border border-dashed border-slate-200 bg-slate-50 px-3 py-2.5 text-xs text-slate-500">
          {emptyText}
        </p>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-slate-200">
          <table className="min-w-full divide-y divide-slate-200 text-xs">
            <thead className="bg-slate-50 text-left text-[11px] font-bold uppercase text-slate-600">
              <tr>
                <th className="px-3 py-2">Team ID</th>
                <th className="px-3 py-2">Year</th>
                <th className="px-3 py-2">Size</th>
                <th className="px-3 py-2">Leader / Reg No</th>
                <th className="px-3 py-2">Members</th>
                <th className="px-3 py-2">Status</th>
                <th className="px-3 py-2">Approved At</th>
                <th className="px-3 py-2">Final Accepted At</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {teams.map((t) => (
                <tr key={`${t.team_id}-${t.source}`} className="align-top">
                  <td className="px-3 py-2 font-mono font-bold text-[#010D47] whitespace-nowrap">
                    {t.team_number}
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap">{t.academic_year}</td>
                  <td className="px-3 py-2 whitespace-nowrap">{t.team_size}P</td>
                  <td className="px-3 py-2">
                    <div className="font-semibold text-slate-800">{t.leader_name || '—'}</div>
                    <div className="font-mono text-[11px] text-slate-500">
                      {t.leader_registration_number || '—'}
                    </div>
                  </td>
                  <td className="px-3 py-2">
                    <ul className="space-y-0.5">
                      {(t.members || []).map((m, idx) => (
                        <li key={`${t.team_id}-m-${idx}`} className="text-[11px] text-slate-700">
                          {m.student_name}{' '}
                          <span className="font-mono text-slate-500">({m.registration_number})</span>
                        </li>
                      ))}
                    </ul>
                    {t.rejection_reason && (
                      <p className="mt-1 rounded bg-red-50 px-2 py-0.5 text-[11px] text-red-700">
                        Reason: {t.rejection_reason}
                      </p>
                    )}
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap">
                    <span
                      className={`inline-flex rounded-full px-2 py-0.5 text-[10px] font-bold ${statusBadgeClasses(
                        t.approval_status
                      )}`}
                    >
                      {t.approval_status}
                    </span>
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap text-[11px] text-slate-600">
                    {formatDateTime(t.approved_at)}
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap text-[11px] text-slate-600">
                    {formatDateTime(t.final_accepted_at)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

export default function FacultyApprovalReportSection() {
  const [academicYear, setAcademicYear] = useState('')
  const [facultyFilter, setFacultyFilter] = useState('')
  const [teamSize, setTeamSize] = useState('')
  const [approvalStatus, setApprovalStatus] = useState('')
  const [finalAcceptanceStatus, setFinalAcceptanceStatus] = useState('')
  const [searchInput, setSearchInput] = useState('')
  const [debouncedSearch, setDebouncedSearch] = useState('')

  const [report, setReport] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [exporting, setExporting] = useState(false)

  const [detailFacultyId, setDetailFacultyId] = useState(null)
  const [detailData, setDetailData] = useState(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [detailError, setDetailError] = useState('')

  useEffect(() => {
    const id = setTimeout(() => setDebouncedSearch(searchInput.trim()), 300)
    return () => clearTimeout(id)
  }, [searchInput])

  const loadReport = useCallback(
    async ({ signal } = {}) => {
      setLoading(true)
      setError('')
      try {
        const res = await api.getFacultyApprovalReport(
          {
            academic_year: academicYear,
            faculty_id: facultyFilter,
            team_size: teamSize,
            approval_status: approvalStatus,
            final_acceptance_status: finalAcceptanceStatus,
            search: debouncedSearch,
          },
          signal ? { signal } : {}
        )
        if (!signal?.aborted) setReport(res)
      } catch (err) {
        if (signal?.aborted) return
        setError(err?.message || 'Unable to load faculty approval report. Please try again.')
      } finally {
        if (!signal?.aborted) setLoading(false)
      }
    },
    [academicYear, facultyFilter, teamSize, approvalStatus, finalAcceptanceStatus, debouncedSearch]
  )

  useEffect(() => {
    const controller = new AbortController()
    loadReport({ signal: controller.signal })
    return () => controller.abort()
  }, [loadReport])

  const openDetail = useCallback(
    async (facId) => {
      setDetailFacultyId(facId)
      setDetailData(null)
      setDetailError('')
      setDetailLoading(true)
      try {
        const res = await api.getFacultyApprovalReportDetail(facId, {
          academic_year: academicYear,
          team_size: teamSize,
          approval_status: approvalStatus,
          final_acceptance_status: finalAcceptanceStatus,
          search: debouncedSearch,
          page: 1,
          page_size: 200,
        })
        setDetailData(res)
      } catch (err) {
        setDetailError(err?.message || 'Unable to load faculty details.')
      } finally {
        setDetailLoading(false)
      }
    },
    [academicYear, teamSize, approvalStatus, finalAcceptanceStatus, debouncedSearch]
  )

  const handleExport = async () => {
    setExporting(true)
    setError('')
    try {
      await api.downloadFacultyApprovalReportExcel({
        academic_year: academicYear,
        faculty_id: facultyFilter,
        team_size: teamSize,
        approval_status: approvalStatus,
        final_acceptance_status: finalAcceptanceStatus,
        search: debouncedSearch,
      })
    } catch (err) {
      setError(err?.message || 'Unable to export Excel report.')
    } finally {
      setExporting(false)
    }
  }

  const summary = report?.summary
  const sySummary = report?.second_year_summary
  const tySummary = report?.third_year_summary
  const rows = report?.rows || []
  const facultyOptions = report?.faculty_options || []

  const summaryCards = summary
    ? [
        { label: 'Total Faculty', val: summary.total_faculty, tone: 'border-slate-200 bg-white text-[#010D47]' },
        { label: 'With Approved Teams', val: summary.faculty_with_approved_teams, tone: 'border-emerald-200 bg-emerald-50 text-emerald-800' },
        { label: 'Without Approved Teams', val: summary.faculty_without_approved_teams, tone: 'border-slate-200 bg-slate-50 text-slate-700' },
        { label: 'Total Approved Teams', val: summary.total_approved_teams, tone: 'border-emerald-200 bg-emerald-50 text-emerald-800' },
        { label: 'Total Approved Students', val: summary.total_approved_students, tone: 'border-emerald-200 bg-emerald-50 text-emerald-900' },
        { label: 'Approved 2P Teams', val: summary.approved_2p_teams, tone: 'border-blue-200 bg-blue-50 text-blue-800' },
        { label: 'Approved 3P Teams', val: summary.approved_3p_teams, tone: 'border-indigo-200 bg-indigo-50 text-indigo-800' },
        { label: 'Approved 4P Teams', val: summary.approved_4p_teams, tone: 'border-violet-200 bg-violet-50 text-violet-800' },
        { label: 'Pending Teams', val: summary.pending_teams, tone: 'border-amber-200 bg-amber-50 text-amber-800' },
        { label: 'Rejected Teams', val: summary.rejected_teams, tone: 'border-red-200 bg-red-50 text-red-800' },
        { label: 'Final-Accepted Teams', val: summary.final_accepted_teams, tone: 'border-emerald-700 bg-emerald-800 text-white' },
      ]
    : []

  return (
    <div className="space-y-5">
      {/* Header & Actions */}
      <div className="portal-card p-5 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base sm:text-lg font-extrabold text-[#010D47]">
            Faculty Approval Report (Read-Only)
          </h2>
          <p className="text-xs text-slate-500">
            Independent Second Year (25CSE) and Third Year (24CSE) approved, pending, rejected, and final-accepted counts.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => loadReport()}
            disabled={loading}
            className="btn-secondary py-2 px-3 text-xs inline-flex items-center gap-1.5"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
          <button
            type="button"
            onClick={handleExport}
            disabled={exporting || loading}
            className="btn-primary py-2 px-3.5 text-xs inline-flex items-center gap-1.5"
          >
            <Download className="h-3.5 w-3.5" />
            {exporting ? 'Generating Excel...' : 'Download Excel Report'}
          </button>
        </div>
      </div>

      {error && <AlertBanner type="error">{error}</AlertBanner>}

      {/* Filters */}
      <div className="portal-card p-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-6">
        <select
          value={academicYear}
          onChange={(e) => setAcademicYear(e.target.value)}
          className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-[#010D47]"
        >
          <option value="">All Academic Years</option>
          <option value="Second Year">Second Year (25CSE)</option>
          <option value="Third Year">Third Year (24CSE)</option>
        </select>

        <select
          value={facultyFilter}
          onChange={(e) => setFacultyFilter(e.target.value)}
          className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-[#010D47]"
        >
          <option value="">All Faculty</option>
          {facultyOptions.map((f) => (
            <option key={f.id} value={f.id}>
              {f.name}
            </option>
          ))}
        </select>

        <select
          value={teamSize}
          onChange={(e) => setTeamSize(e.target.value)}
          className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-[#010D47]"
        >
          <option value="">All Sizes (2P / 3P / 4P)</option>
          <option value="2">2P Teams</option>
          <option value="3">3P Teams</option>
          <option value="4">4P Teams</option>
        </select>

        <select
          value={approvalStatus}
          onChange={(e) => setApprovalStatus(e.target.value)}
          className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-[#010D47]"
        >
          <option value="">All Approval Statuses</option>
          <option value="APPROVED_ALL">Approved + Final Accepted</option>
          <option value="APPROVED">Approved Only</option>
          <option value="FINAL_ACCEPTED">Final Accepted Only</option>
          <option value="PENDING">Pending Approval</option>
          <option value="REJECTED">Rejected</option>
          <option value="CANCELLED">Cancelled</option>
        </select>

        <select
          value={finalAcceptanceStatus}
          onChange={(e) => setFinalAcceptanceStatus(e.target.value)}
          className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-[#010D47]"
        >
          <option value="">All Final Statuses</option>
          <option value="FINAL_ACCEPTED">Final Accepted</option>
          <option value="NOT_FINALIZED">Not Finalized</option>
        </select>

        <div className="relative">
          <Search className="absolute left-3 top-2.5 h-3.5 w-3.5 text-slate-400" />
          <input
            type="text"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder="Team ID, student or reg no"
            className="w-full rounded-xl border border-slate-300 bg-white pl-8 pr-3 py-2 text-xs text-[#010D47]"
          />
        </div>
      </div>

      {/* Summary Cards */}
      {summaryCards.length > 0 && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          {summaryCards.map((c) => (
            <div key={c.label} className={`rounded-2xl border p-3.5 text-center shadow-xs ${c.tone}`}>
              <p className="text-[10px] font-bold uppercase opacity-80">{c.label}</p>
              <p className="mt-1 text-xl font-black">{c.val}</p>
            </div>
          ))}
        </div>
      )}

      {/* Independent Year-wise Summary Strip */}
      {sySummary && tySummary && (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {[
            { title: 'Second Year (25CSE) Totals', data: sySummary },
            { title: 'Third Year (24CSE) Totals', data: tySummary },
          ].map(({ title, data }) => (
            <div key={title} className="portal-card p-4 space-y-2">
              <h3 className="text-xs font-extrabold uppercase tracking-wide text-[#010D47]">{title}</h3>
              <div className="flex flex-wrap gap-3 text-xs text-slate-700">
                <span>Approved: <strong className="text-emerald-700">{data.total_approved_teams}</strong> ({data.total_approved_students} students)</span>
                <span>2P: <strong>{data.approved_2p_teams}</strong></span>
                <span>3P: <strong>{data.approved_3p_teams}</strong></span>
                <span>4P: <strong>{data.approved_4p_teams}</strong></span>
                <span>Pending: <strong className="text-amber-700">{data.pending_teams}</strong></span>
                <span>Rejected: <strong className="text-red-700">{data.rejected_teams}</strong></span>
                <span>Final: <strong className="text-emerald-900">{data.final_accepted_teams}</strong></span>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Faculty-wise Table */}
      <div className="portal-card overflow-hidden">
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-xs">
            <thead className="bg-[#010D47] text-left text-[11px] font-bold uppercase tracking-wide text-white">
              <tr>
                <th className="px-3 py-3">Faculty Name</th>
                <th className="px-3 py-3">Designation</th>
                <th className="px-3 py-3">Academic Year</th>
                <th className="px-3 py-3 text-right">2P</th>
                <th className="px-3 py-3 text-right">3P</th>
                <th className="px-3 py-3 text-right">4P</th>
                <th className="px-3 py-3 text-right">Approved Teams</th>
                <th className="px-3 py-3 text-right">Approved Students</th>
                <th className="px-3 py-3 text-right">Pending</th>
                <th className="px-3 py-3 text-right">Rejected</th>
                <th className="px-3 py-3">Final Status</th>
                <th className="px-3 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {loading && !report ? (
                <tr>
                  <td colSpan={12} className="px-4 py-8 text-center text-slate-500">
                    Loading faculty approval report...
                  </td>
                </tr>
              ) : rows.length === 0 ? (
                <tr>
                  <td colSpan={12} className="px-4 py-8 text-center text-slate-500">
                    No matching faculty approval records found.
                  </td>
                </tr>
              ) : (
                rows.map((r) => (
                  <tr key={r.faculty_id} className="hover:bg-slate-50">
                    <td className="px-3 py-2.5 font-bold text-[#010D47]">
                      {r.faculty_name}
                      <div className="font-mono text-[10px] font-normal text-slate-400">
                        {r.faculty_code}
                      </div>
                    </td>
                    <td className="px-3 py-2.5 text-slate-600">{r.designation}</td>
                    <td className="px-3 py-2.5 whitespace-nowrap">{r.academic_year}</td>
                    <td className="px-3 py-2.5 text-right font-semibold">{r.approved_2p_teams}</td>
                    <td className="px-3 py-2.5 text-right font-semibold">{r.approved_3p_teams}</td>
                    <td className="px-3 py-2.5 text-right font-semibold">{r.approved_4p_teams}</td>
                    <td className="px-3 py-2.5 text-right font-black text-emerald-700">
                      {r.total_approved_teams}
                    </td>
                    <td className="px-3 py-2.5 text-right font-black text-[#010D47]">
                      {r.total_approved_students}
                    </td>
                    <td className="px-3 py-2.5 text-right font-semibold text-amber-700">
                      {r.pending_teams}
                    </td>
                    <td className="px-3 py-2.5 text-right font-semibold text-red-700">
                      {r.rejected_teams}
                    </td>
                    <td className="px-3 py-2.5 whitespace-nowrap">
                      <span
                        className={`inline-flex rounded-full px-2 py-0.5 text-[10px] font-bold ${statusBadgeClasses(
                          r.final_acceptance_status
                        )}`}
                      >
                        {r.final_acceptance_status}
                      </span>
                    </td>
                    <td className="px-3 py-2.5 text-right">
                      <button
                        type="button"
                        onClick={() => openDetail(r.faculty_id)}
                        className="inline-flex items-center gap-1 rounded-lg bg-[#010D47] px-2.5 py-1 text-[11px] font-bold text-[#00FFFF] hover:bg-[#021670] cursor-pointer"
                      >
                        <Eye className="h-3 w-3" />
                        View Details
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* View Details Modal */}
      {detailFacultyId !== null && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4">
          <div className="max-h-[90vh] w-full max-w-5xl overflow-y-auto rounded-3xl bg-white p-6 shadow-2xl space-y-5">
            <div className="flex items-start justify-between gap-3 border-b border-slate-200 pb-3">
              <div>
                <h3 className="text-lg font-extrabold text-[#010D47]">
                  {detailData?.faculty?.name || 'Faculty Details'}
                </h3>
                <p className="text-xs text-slate-500">
                  {detailData?.faculty
                    ? `${detailData.faculty.faculty_code} • ${detailData.faculty.designation} • ${detailData.faculty.department}`
                    : 'Read-only faculty approval breakdown'}
                </p>
              </div>
              <button
                type="button"
                onClick={() => {
                  setDetailFacultyId(null)
                  setDetailData(null)
                }}
                className="rounded-xl p-1.5 text-slate-500 hover:bg-slate-100 cursor-pointer"
                aria-label="Close modal"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            {detailLoading && (
              <p className="py-8 text-center text-xs text-slate-500">Loading detailed teams...</p>
            )}
            {detailError && <AlertBanner type="error">{detailError}</AlertBanner>}
            {detailData && (
              <div className="space-y-5">
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  {[
                    { label: 'Second Year (25CSE)', c: detailData.second_year_counts },
                    { label: 'Third Year (24CSE)', c: detailData.third_year_counts },
                  ].map(({ label, c }) => (
                    <div key={label} className="rounded-2xl border border-slate-200 bg-slate-50 p-3 text-xs space-y-1">
                      <div className="flex items-center justify-between">
                        <span className="font-extrabold text-[#010D47]">{label}</span>
                        <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${statusBadgeClasses(c.final_acceptance_status)}`}>
                          {c.final_acceptance_status}
                        </span>
                      </div>
                      <div className="flex flex-wrap gap-3 text-slate-700">
                        <span>Approved: <strong>{c.total_approved_teams}</strong> ({c.total_approved_students} students)</span>
                        <span>2P: <strong>{c.approved_2p_teams}</strong></span>
                        <span>3P: <strong>{c.approved_3p_teams}</strong></span>
                        <span>4P: <strong>{c.approved_4p_teams}</strong></span>
                        <span>Pending: <strong className="text-amber-700">{c.pending_teams}</strong></span>
                        <span>Rejected: <strong className="text-red-700">{c.rejected_teams}</strong></span>
                      </div>
                    </div>
                  ))}
                </div>

                <div className="space-y-4">
                  <h3 className="text-sm font-extrabold text-emerald-800 border-b border-emerald-200 pb-1">
                    Approved Teams (Includes Final Accepted)
                  </h3>
                  <TeamGroupTable
                    title="Approved 2P Teams"
                    teams={detailData.approved_2p || []}
                    emptyText="No approved 2P teams."
                  />
                  <TeamGroupTable
                    title="Approved 3P Teams"
                    teams={detailData.approved_3p || []}
                    emptyText="No approved 3P teams."
                  />
                  <TeamGroupTable
                    title="Approved 4P Teams"
                    teams={detailData.approved_4p || []}
                    emptyText="No approved 4P teams."
                  />
                </div>

                <div className="space-y-4">
                  <h3 className="text-sm font-extrabold text-slate-800 border-b border-slate-200 pb-1">
                    Not Approved Teams
                  </h3>
                  <TeamGroupTable
                    title="Pending Approval"
                    teams={detailData.pending_teams || []}
                    emptyText="No pending teams."
                  />
                  <TeamGroupTable
                    title="Rejected Teams (Active + Allocation History)"
                    teams={detailData.rejected_teams || []}
                    emptyText="No rejected teams."
                  />
                  {(detailData.other_teams || []).length > 0 && (
                    <TeamGroupTable
                      title="Other Unresolved Statuses"
                      teams={detailData.other_teams}
                      emptyText=""
                    />
                  )}
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
