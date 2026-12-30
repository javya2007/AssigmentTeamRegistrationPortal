import { useCallback, useEffect, useState } from 'react'
import { Download, Eye, Info, RefreshCw, Search, X } from 'lucide-react'
import { api } from '../../services/api'
import AlertBanner from '../AlertBanner'

function statusBadgeClasses(statusLabel) {
  const s = String(statusLabel || '').toUpperCase()
  if (s === 'FINAL ACCEPTED') return 'bg-emerald-800 text-white'
  if (s === 'APPROVED') return 'bg-emerald-100 text-emerald-800'
  if (s === 'AWAITING FINAL ACCEPTANCE') return 'bg-purple-100 text-purple-800'
  if (s === 'PENDING APPROVAL' || s === 'PENDING') return 'bg-amber-100 text-amber-800'
  if (s === 'REJECTED') return 'bg-red-100 text-red-800'
  if (s === 'ACTIVE REQUEST' || s === 'REQUEST SUBMITTED') return 'bg-blue-100 text-blue-800'
  if (s === 'NEEDS RESELECTION') return 'bg-amber-100 text-amber-900'
  if (s === 'NEVER SUBMITTED' || s === 'CANCELLED' || s === 'NOT ALLOCATED') return 'bg-slate-200 text-slate-700'
  if (s === 'PARTIALLY FINALIZED') return 'bg-purple-100 text-purple-800'
  return 'bg-slate-100 text-slate-700'
}

function ProgressBar({ value, colorClass = 'bg-blue-600' }) {
  const pct = Math.max(0, Math.min(100, Number(value) || 0))
  return (
    <div className="h-2 w-full overflow-hidden rounded-full bg-slate-200/80">
      <div
        className={`h-full rounded-full transition-all ${colorClass}`}
        style={{ width: `${pct}%` }}
      />
    </div>
  )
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

  const [bucketModal, setBucketModal] = useState(null) // { key, title }
  const [bucketData, setBucketData] = useState(null)
  const [bucketLoading, setBucketLoading] = useState(false)
  const [bucketError, setBucketError] = useState('')
  const [bucketSearch, setBucketSearch] = useState('')

  const openBucketModal = useCallback(
    async (key, title, page = 1, searchOverride = '') => {
      setBucketModal({ key, title })
      setBucketLoading(true)
      setBucketError('')
      try {
        const res = await api.getFacultyApprovalCoverageTeams({
          bucket: key,
          academic_year: academicYear,
          search: searchOverride,
          page,
          page_size: 100,
        })
        setBucketData(res)
      } catch (err) {
        setBucketError(err?.message || 'Unable to load team list.')
      } finally {
        setBucketLoading(false)
      }
    },
    [academicYear]
  )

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
  const cov = report?.request_coverage
  const activeCov = cov?.active
  const covAll = cov?.all_years
  const covSy = cov?.second_year
  const covTy = cov?.third_year
  const rows = report?.rows || []
  const facultyOptions = report?.faculty_options || []

  const overviewCards = activeCov && summary
    ? [
        { key: 'all', label: 'Total Registered Teams', val: activeCov.total_registered_teams, tone: 'border-slate-200 bg-white text-[#010D47]', tip: 'Distinct registered teams in selected academic year scope.' },
        { key: 'submitted', label: 'Requests Submitted', val: activeCov.requests_submitted_teams, tone: 'border-blue-200 bg-blue-50 text-blue-800', tip: 'Distinct teams that have submitted at least one faculty guide request.' },
        { key: 'never_submitted', label: 'Never Submitted Request', val: activeCov.requests_not_submitted_teams, tone: 'border-slate-300 bg-slate-100 text-slate-800', tip: 'Registered teams that have never submitted any faculty guide request.' },
        { key: 'active_request', label: 'Active Faculty Request', val: activeCov.active_request_teams, tone: 'border-blue-300 bg-blue-50 text-blue-900', tip: 'Teams currently holding an active PENDING or APPROVED request.' },
        { key: 'needs_reselection', label: 'Requiring Reselection', val: activeCov.needs_reselection_teams, tone: 'border-amber-300 bg-amber-50 text-amber-900', tip: 'Teams whose previous request was rejected or withdrawn and need a new guide.' },
        { key: 'submitted', label: 'Request Submission %', val: `${activeCov.request_submission_pct}%`, pct: activeCov.request_submission_pct, barColor: 'bg-blue-600', tone: 'border-blue-200 bg-white text-blue-800', tip: 'Distinct teams submitting a request / Total registered teams.' },
        { key: 'approved', label: 'Total Approved Teams', val: summary.total_approved_teams, tone: 'border-emerald-200 bg-emerald-50 text-emerald-800', tip: 'Includes both individually approved and final-accepted teams (no double counting).' },
        { key: 'approved', label: 'Total Approved Students', val: summary.total_approved_students, tone: 'border-emerald-200 bg-emerald-50 text-emerald-900', tip: 'Distinct students in approved and final-accepted teams.' },
        { key: 'pending', label: 'Pending Approval Teams', val: summary.pending_teams, tone: 'border-amber-200 bg-amber-50 text-amber-800', tip: 'Teams awaiting faculty guide approval decision.' },
        { key: 'rejected', label: 'Rejected Teams', val: summary.rejected_teams, tone: 'border-red-200 bg-red-50 text-red-800', tip: 'Rejected faculty-team records (active + allocation history).' },
        { key: 'final_accepted', label: 'Final Accepted Teams', val: summary.final_accepted_teams, tone: 'border-emerald-800 bg-emerald-800 text-white', tip: 'Teams finalized via faculty final acceptance.' },
        { key: 'awaiting_final_acceptance', label: 'Awaiting Final Acceptance', val: activeCov.awaiting_final_acceptance_teams, tone: 'border-purple-200 bg-purple-50 text-purple-800', tip: 'Approved teams whose faculty has not yet completed final acceptance for that year.' },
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

      {/* Faculty Guide Request Overview (Clickable Cards) */}
      {overviewCards.length > 0 && (
        <div className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-xs font-extrabold uppercase tracking-wide text-[#010D47]">
              Faculty Guide Request Overview — Click any card to view teams
            </h3>
            <span className="inline-flex items-center gap-1 text-[11px] text-slate-500">
              <Info className="h-3.5 w-3.5" />
              Calculated using distinct registered team IDs
            </span>
          </div>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6">
            {overviewCards.map((c) => (
              <button
                key={c.label}
                type="button"
                title={c.tip}
                onClick={() => {
                  setBucketSearch('')
                  openBucketModal(c.key, c.label, 1, '')
                }}
                className={`rounded-2xl border p-3.5 text-left shadow-xs transition hover:shadow-md hover:ring-2 hover:ring-[#010D47]/20 cursor-pointer space-y-1.5 ${c.tone}`}
              >
                <p className="text-[10px] font-bold uppercase opacity-85">{c.label}</p>
                <p className="text-2xl font-black">{c.val}</p>
                {typeof c.pct === 'number' && <ProgressBar value={c.pct} colorClass={c.barColor} />}
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Year-wise Comparison Table (25CSE vs 24CSE vs Combined) */}
      {covAll && covSy && covTy && (
        <div className="portal-card overflow-hidden">
          <div className="border-b border-slate-200 bg-slate-50 px-4 py-2.5 flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-xs font-extrabold uppercase tracking-wide text-[#010D47]">
              Year-wise Request Coverage & Approval Comparison
            </h3>
            <span className="text-[11px] text-slate-500">Independent 25CSE &amp; 24CSE calculations</span>
          </div>
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-xs">
              <thead className="bg-white text-[11px] font-bold uppercase text-slate-600">
                <tr>
                  <th className="px-4 py-2.5 text-left">Metric</th>
                  <th className="px-4 py-2.5 text-right">Second Year — 25CSE</th>
                  <th className="px-4 py-2.5 text-right">Third Year — 24CSE</th>
                  <th className="px-4 py-2.5 text-right">Combined Total</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 bg-white">
                {[
                  { label: 'Total Registered Teams', field: 'total_registered_teams' },
                  { label: 'Requests Submitted', field: 'requests_submitted_teams', cls: 'text-blue-700 font-bold' },
                  { label: 'Requests Not Submitted', field: 'requests_not_submitted_teams', cls: 'text-slate-700 font-semibold' },
                  { label: 'Approved 2P Teams', field: 'approved_2p_teams' },
                  { label: 'Approved 3P Teams', field: 'approved_3p_teams' },
                  { label: 'Approved 4P Teams', field: 'approved_4p_teams' },
                  { label: 'Total Approved Teams', field: 'total_approved_teams', cls: 'text-emerald-700 font-black' },
                  { label: 'Pending Teams', field: 'pending_teams', cls: 'text-amber-700 font-semibold' },
                  { label: 'Rejected Teams', field: 'rejected_teams', cls: 'text-red-700 font-semibold' },
                  { label: 'Final Accepted Teams', field: 'final_accepted_teams', cls: 'text-emerald-900 font-black' },
                  { label: 'Awaiting Final Acceptance', field: 'awaiting_final_acceptance_teams', cls: 'text-purple-700 font-bold' },
                ].map((m) => (
                  <tr key={m.field} className="hover:bg-slate-50">
                    <td className="px-4 py-2 font-medium text-slate-700">{m.label}</td>
                    <td className={`px-4 py-2 text-right ${m.cls || ''}`}>{covSy[m.field]}</td>
                    <td className={`px-4 py-2 text-right ${m.cls || ''}`}>{covTy[m.field]}</td>
                    <td className={`px-4 py-2 text-right bg-slate-50/70 ${m.cls || 'font-bold'}`}>{covAll[m.field]}</td>
                  </tr>
                ))}
                <tr className="bg-blue-50/40">
                  <td className="px-4 py-2.5 font-bold text-blue-900">Request Submission %</td>
                  <td className="px-4 py-2.5 text-right min-w-[140px]">
                    <div className="font-bold text-blue-800 mb-1">{covSy.request_submission_pct}%</div>
                    <ProgressBar value={covSy.request_submission_pct} colorClass="bg-blue-600" />
                  </td>
                  <td className="px-4 py-2.5 text-right min-w-[140px]">
                    <div className="font-bold text-blue-800 mb-1">{covTy.request_submission_pct}%</div>
                    <ProgressBar value={covTy.request_submission_pct} colorClass="bg-blue-600" />
                  </td>
                  <td className="px-4 py-2.5 text-right min-w-[140px]">
                    <div className="font-black text-blue-900 mb-1">{covAll.request_submission_pct}%</div>
                    <ProgressBar value={covAll.request_submission_pct} colorClass="bg-blue-700" />
                  </td>
                </tr>
                <tr className="bg-emerald-50/40">
                  <td className="px-4 py-2.5 font-bold text-emerald-900">Approval %</td>
                  <td className="px-4 py-2.5 text-right">
                    <div className="font-bold text-emerald-800 mb-1">{covSy.approval_pct}%</div>
                    <ProgressBar value={covSy.approval_pct} colorClass="bg-emerald-600" />
                  </td>
                  <td className="px-4 py-2.5 text-right">
                    <div className="font-bold text-emerald-800 mb-1">{covTy.approval_pct}%</div>
                    <ProgressBar value={covTy.approval_pct} colorClass="bg-emerald-600" />
                  </td>
                  <td className="px-4 py-2.5 text-right">
                    <div className="font-black text-emerald-900 mb-1">{covAll.approval_pct}%</div>
                    <ProgressBar value={covAll.approval_pct} colorClass="bg-emerald-700" />
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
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
                <th className="px-3 py-3 text-right" title="Individually approved teams awaiting final acceptance.">Awaiting Final</th>
                <th className="px-3 py-3">Final Status</th>
                <th className="px-3 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {loading && !report ? (
                <tr>
                  <td colSpan={13} className="px-4 py-8 text-center text-slate-500">
                    Loading faculty approval report...
                  </td>
                </tr>
              ) : rows.length === 0 ? (
                <tr>
                  <td colSpan={13} className="px-4 py-8 text-center text-slate-500">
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
                    <td className="px-3 py-2.5 text-right font-bold text-purple-700">
                      {r.awaiting_final_acceptance_teams ?? Math.max(0, r.total_approved_teams - r.final_accepted_teams)}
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

      {/* Clickable Summary Card Filtered Team List Modal */}
      {bucketModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4">
          <div className="max-h-[90vh] w-full max-w-6xl overflow-y-auto rounded-3xl bg-white p-6 shadow-2xl space-y-4">
            <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-200 pb-3">
              <div>
                <h3 className="text-lg font-extrabold text-[#010D47]">
                  {bucketModal.title} ({bucketData?.total ?? '—'})
                </h3>
                <p className="text-xs text-slate-500">
                  Read-only administrator view • Scope: {bucketData?.academic_year || academicYear || 'All Years'}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <input
                  type="text"
                  value={bucketSearch}
                  onChange={(e) => setBucketSearch(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') openBucketModal(bucketModal.key, bucketModal.title, 1, bucketSearch)
                  }}
                  placeholder="Search team / student / faculty"
                  className="rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-xs text-[#010D47]"
                />
                <button
                  type="button"
                  onClick={() => openBucketModal(bucketModal.key, bucketModal.title, 1, bucketSearch)}
                  className="rounded-xl bg-[#010D47] px-3 py-1.5 text-xs font-bold text-[#00FFFF] cursor-pointer"
                >
                  Filter
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setBucketModal(null)
                    setBucketData(null)
                  }}
                  className="rounded-xl p-1.5 text-slate-500 hover:bg-slate-100 cursor-pointer"
                  aria-label="Close modal"
                >
                  <X className="h-5 w-5" />
                </button>
              </div>
            </div>

            {bucketLoading && <p className="py-8 text-center text-xs text-slate-500">Loading team list...</p>}
            {bucketError && <AlertBanner type="error">{bucketError}</AlertBanner>}
            {!bucketLoading && bucketData && (
              <div className="overflow-x-auto rounded-xl border border-slate-200">
                <table className="min-w-full divide-y divide-slate-200 text-xs">
                  <thead className="bg-slate-50 text-left text-[11px] font-bold uppercase text-slate-600">
                    <tr>
                      <th className="px-3 py-2">Team ID</th>
                      <th className="px-3 py-2">Year</th>
                      <th className="px-3 py-2">Size</th>
                      <th className="px-3 py-2">Leader</th>
                      <th className="px-3 py-2">Members</th>
                      <th className="px-3 py-2">Selected Faculty</th>
                      <th className="px-3 py-2">Request Status</th>
                      <th className="px-3 py-2">Approval Status</th>
                      <th className="px-3 py-2">Final Status</th>
                      <th className="px-3 py-2">Submitted At</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 bg-white">
                    {(bucketData.items || []).length === 0 ? (
                      <tr>
                        <td colSpan={10} className="px-4 py-6 text-center text-slate-500">
                          No teams in this category for the selected filters.
                        </td>
                      </tr>
                    ) : (
                      (bucketData.items || []).map((t) => (
                        <tr key={t.team_id} className="align-top hover:bg-slate-50">
                          <td className="px-3 py-2 font-mono font-bold text-[#010D47] whitespace-nowrap">{t.team_number}</td>
                          <td className="px-3 py-2 whitespace-nowrap">{t.academic_year}</td>
                          <td className="px-3 py-2 whitespace-nowrap">{t.team_size}P</td>
                          <td className="px-3 py-2">
                            <div className="font-semibold text-slate-800">{t.leader_name || '—'}</div>
                            <div className="font-mono text-[10px] text-slate-500">{t.leader_registration_number}</div>
                          </td>
                          <td className="px-3 py-2">
                            <ul className="space-y-0.5">
                              {(t.members || []).map((m, idx) => (
                                <li key={`${t.team_id}-bm-${idx}`} className="text-[11px] text-slate-700">
                                  {m.student_name} <span className="font-mono text-slate-500">({m.registration_number})</span>
                                </li>
                              ))}
                            </ul>
                            {t.rejection_reason && (
                              <p className="mt-1 rounded bg-red-50 px-2 py-0.5 text-[10px] text-red-700">Reason: {t.rejection_reason}</p>
                            )}
                          </td>
                          <td className="px-3 py-2 whitespace-nowrap text-slate-700">{t.faculty_name || '—'}</td>
                          <td className="px-3 py-2 whitespace-nowrap">
                            <span className={`inline-flex rounded-full px-2 py-0.5 text-[10px] font-bold ${statusBadgeClasses(t.request_status)}`}>
                              {t.request_status}
                            </span>
                          </td>
                          <td className="px-3 py-2 whitespace-nowrap">
                            <span className={`inline-flex rounded-full px-2 py-0.5 text-[10px] font-bold ${statusBadgeClasses(t.approval_status)}`}>
                              {t.approval_status}
                            </span>
                          </td>
                          <td className="px-3 py-2 whitespace-nowrap">
                            <span className={`inline-flex rounded-full px-2 py-0.5 text-[10px] font-bold ${statusBadgeClasses(t.final_acceptance_status)}`}>
                              {t.final_acceptance_status}
                            </span>
                          </td>
                          <td className="px-3 py-2 whitespace-nowrap text-[11px] text-slate-600">{formatDateTime(t.request_submitted_at)}</td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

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
