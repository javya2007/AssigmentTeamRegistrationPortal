import { useCallback, useEffect, useState } from 'react'
import { Download, FileText, Printer, RefreshCw, Search } from 'lucide-react'
import { api } from '../../services/api'
import AlertBanner from '../AlertBanner'

function approvalBadgeClass(status) {
  if (status === 'Approved') return 'bg-emerald-100 text-emerald-800'
  if (status === 'Rejected') return 'bg-red-100 text-red-800'
  return 'bg-amber-100 text-amber-800'
}

function AllocatedMergedTable({ title, summary, groups }) {
  return (
    <div className="portal-card overflow-hidden break-inside-auto">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-slate-50 px-4 py-3">
        <div>
          <h3 className="text-sm font-extrabold text-[#010D47]">{title}</h3>
          <p className="text-[11px] text-slate-500">
            {summary?.allocated_faculties || 0} faculty • {summary?.allocated_teams || 0} allocated teams •{' '}
            {summary?.allocated_students || 0} students
          </p>
        </div>
      </div>

      <div className="overflow-x-auto">
        <table className="min-w-full border-collapse text-xs">
          <thead>
            <tr className="bg-[#010D47] text-left text-[11px] font-bold uppercase tracking-wide text-white">
              <th className="border border-slate-300 px-3 py-2.5 min-w-[180px]">Faculty Name</th>
              <th className="border border-slate-300 px-2.5 py-2.5 text-center whitespace-nowrap">Team Number</th>
              <th className="border border-slate-300 px-2 py-2.5 text-center whitespace-nowrap">Year</th>
              <th className="border border-slate-300 px-2 py-2.5 text-center whitespace-nowrap">Section</th>
              <th className="border border-slate-300 px-2 py-2.5 text-center whitespace-nowrap">Size</th>
              <th className="border border-slate-300 px-2.5 py-2.5 text-center whitespace-nowrap">Reg No</th>
              <th className="border border-slate-300 px-3 py-2.5 min-w-[160px]">Student Name</th>
              <th className="border border-slate-300 px-2 py-2.5 text-center whitespace-nowrap">Gender</th>
              <th className="border border-slate-300 px-2.5 py-2.5 text-center whitespace-nowrap">Approval Status</th>
              <th className="border border-slate-300 px-2.5 py-2.5 min-w-[140px]">Rejection Reason</th>
              <th className="border border-slate-300 px-2.5 py-2.5 min-w-[140px]">Faculty Remarks</th>
            </tr>
          </thead>
          <tbody>
            {groups.length === 0 ? (
              <tr>
                <td colSpan={11} className="border border-slate-200 px-4 py-8 text-center text-slate-500">
                  No allocated teams found for this academic year and filter selection.
                </td>
              </tr>
            ) : (
              groups.flatMap((grp, gIdx) => {
                const bgClass = gIdx % 2 === 0 ? 'bg-slate-50/70' : 'bg-white'
                const teamRowCounts = grp.teams.map((t) => Math.max(1, (t.members || []).length))
                const facultyRowSpan = teamRowCounts.reduce((acc, n) => acc + n, 0)
                let facultyCellRendered = false

                return grp.teams.flatMap((team, tIdx) => {
                  const members =
                    team.members && team.members.length > 0
                      ? team.members
                      : [
                          {
                            student_name: '—',
                            registration_number: '—',
                            gender: '—',
                            section: '—',
                            academic_year: team.academic_year,
                          },
                        ]
                  const teamRowSpan = members.length
                  const isLastTeamInFaculty = tIdx === grp.teams.length - 1

                  return members.map((m, mIdx) => {
                    const isFirstInFaculty = !facultyCellRendered
                    if (isFirstInFaculty) facultyCellRendered = true
                    const isFirstInTeam = mIdx === 0
                    const isLastRowInFaculty = isLastTeamInFaculty && mIdx === members.length - 1
                    const bottomBorder = isLastRowInFaculty
                      ? 'border-b-2 border-b-slate-400'
                      : 'border-b border-b-slate-200'
                    const mergedBottom = isLastTeamInFaculty ? 'border-b-2 border-b-slate-400' : ''

                    return (
                      <tr key={`${grp.faculty_id}-${team.team_id}-${mIdx}`} className={`${bgClass} break-inside-avoid`}>
                        {isFirstInFaculty && (
                          <td
                            rowSpan={facultyRowSpan}
                            className="border border-slate-300 border-b-2 border-b-slate-400 px-3 py-2 align-middle font-bold text-[#010D47]"
                          >
                            <div>{grp.faculty_name}</div>
                            <div className="mt-0.5 text-[10px] font-medium text-slate-500">
                              {grp.total_teams} team(s) • {grp.total_students} student(s)
                            </div>
                          </td>
                        )}
                        {isFirstInTeam && (
                          <td
                            rowSpan={teamRowSpan}
                            className={`border border-slate-300 px-2.5 py-2 text-center align-middle font-mono font-bold text-[#010D47] whitespace-nowrap ${mergedBottom}`}
                          >
                            {team.team_number}
                          </td>
                        )}
                        <td className={`border-x border-slate-200 px-2 py-1.5 text-center text-slate-700 whitespace-nowrap ${bottomBorder}`}>
                          {m.academic_year}
                        </td>
                        <td className={`border-x border-slate-200 px-2 py-1.5 text-center text-slate-700 whitespace-nowrap ${bottomBorder}`}>
                          {m.section}
                        </td>
                        {isFirstInTeam && (
                          <td
                            rowSpan={teamRowSpan}
                            className={`border border-slate-300 px-2 py-2 text-center align-middle font-bold text-[#010D47] whitespace-nowrap ${mergedBottom}`}
                          >
                            {team.team_size}P
                          </td>
                        )}
                        <td className={`border-x border-slate-200 px-2 py-1.5 text-center font-mono text-slate-700 whitespace-nowrap ${bottomBorder}`}>
                          {m.registration_number}
                        </td>
                        <td className={`border-x border-slate-200 px-3 py-1.5 font-medium text-slate-800 ${bottomBorder}`}>
                          {m.student_name}
                          {m.is_leader && (
                            <span className="ml-1.5 rounded bg-amber-100 px-1.5 py-0.5 text-[9px] font-bold uppercase text-amber-800">
                              Leader
                            </span>
                          )}
                        </td>
                        <td className={`border-x border-slate-200 px-2 py-1.5 text-center text-slate-700 whitespace-nowrap ${bottomBorder}`}>
                          {m.gender}
                        </td>
                        {isFirstInTeam && (
                          <td
                            rowSpan={teamRowSpan}
                            className={`border border-slate-300 px-2 py-2 text-center align-middle whitespace-nowrap ${mergedBottom}`}
                          >
                            <span className={`inline-flex rounded-full px-2 py-0.5 text-[10px] font-bold ${approvalBadgeClass(team.approval_status)}`}>
                              {team.approval_status || 'Pending'}
                            </span>
                          </td>
                        )}
                        {isFirstInTeam && (
                          <td
                            rowSpan={teamRowSpan}
                            className={`border border-slate-300 px-2.5 py-2 align-middle text-[11px] text-red-700 ${mergedBottom}`}
                          >
                            {team.rejection_reason || ''}
                          </td>
                        )}
                        {isFirstInTeam && (
                          <td
                            rowSpan={teamRowSpan}
                            className={`border border-slate-300 px-2.5 py-2 align-middle text-[11px] text-slate-700 ${mergedBottom}`}
                          >
                            {team.faculty_remarks || ''}
                          </td>
                        )}
                      </tr>
                    )
                  })
                })
              })
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function UnallocatedMergedTable({ title, teams }) {
  return (
    <div className="portal-card overflow-hidden">
      <div className="border-b border-amber-200 bg-amber-50 px-4 py-3">
        <h3 className="text-sm font-extrabold text-amber-900">
          {title} ({teams.length} unallocated team{teams.length === 1 ? '' : 's'})
        </h3>
        <p className="text-[11px] text-amber-800/80">
          Registered teams not yet allocated to any faculty guide.
        </p>
      </div>
      <div className="overflow-x-auto">
        <table className="min-w-full border-collapse text-xs">
          <thead>
            <tr className="bg-slate-800 text-left text-[11px] font-bold uppercase tracking-wide text-white">
              <th className="border border-slate-300 px-3 py-2 text-center whitespace-nowrap">Team Number</th>
              <th className="border border-slate-300 px-3 py-2 min-w-[180px]">Student Name</th>
              <th className="border border-slate-300 px-3 py-2 text-center whitespace-nowrap">Registration Number</th>
              <th className="border border-slate-300 px-3 py-2 text-center whitespace-nowrap">Gender</th>
              <th className="border border-slate-300 px-3 py-2 text-center whitespace-nowrap">Section</th>
              <th className="border border-slate-300 px-3 py-2 text-center whitespace-nowrap">Academic Year</th>
              <th className="border border-slate-300 px-3 py-2 text-center whitespace-nowrap">Team Size</th>
            </tr>
          </thead>
          <tbody>
            {teams.length === 0 ? (
              <tr>
                <td colSpan={7} className="border border-slate-200 px-4 py-6 text-center text-slate-500">
                  No unallocated teams in this section.
                </td>
              </tr>
            ) : (
              teams.flatMap((team, tIdx) => {
                const bgClass = tIdx % 2 === 0 ? 'bg-slate-50/70' : 'bg-white'
                const members =
                  team.members && team.members.length > 0
                    ? team.members
                    : [
                        {
                          student_name: '—',
                          registration_number: '—',
                          gender: '—',
                          section: '—',
                          academic_year: team.academic_year,
                        },
                      ]
                const teamRowSpan = members.length
                return members.map((m, mIdx) => {
                  const isFirst = mIdx === 0
                  const bottomBorder =
                    mIdx === members.length - 1
                      ? 'border-b-2 border-b-slate-400'
                      : 'border-b border-b-slate-200'
                  return (
                    <tr key={`u-${team.team_id}-${mIdx}`} className={`${bgClass} break-inside-avoid`}>
                      {isFirst && (
                        <td
                          rowSpan={teamRowSpan}
                          className="border border-slate-300 border-b-2 border-b-slate-400 px-3 py-2 text-center align-middle font-mono font-bold text-[#010D47] whitespace-nowrap"
                        >
                          {team.team_number}
                        </td>
                      )}
                      <td className={`border-x border-slate-200 px-3 py-1.5 font-medium text-slate-800 ${bottomBorder}`}>
                        {m.student_name}
                      </td>
                      <td className={`border-x border-slate-200 px-3 py-1.5 text-center font-mono text-slate-700 whitespace-nowrap ${bottomBorder}`}>
                        {m.registration_number}
                      </td>
                      <td className={`border-x border-slate-200 px-3 py-1.5 text-center text-slate-700 whitespace-nowrap ${bottomBorder}`}>
                        {m.gender}
                      </td>
                      <td className={`border-x border-slate-200 px-3 py-1.5 text-center text-slate-700 whitespace-nowrap ${bottomBorder}`}>
                        {m.section}
                      </td>
                      <td className={`border-x border-slate-200 px-3 py-1.5 text-center text-slate-700 whitespace-nowrap ${bottomBorder}`}>
                        {m.academic_year}
                      </td>
                      {isFirst && (
                        <td
                          rowSpan={teamRowSpan}
                          className="border border-slate-300 border-b-2 border-b-slate-400 px-3 py-2 text-center align-middle font-bold text-[#010D47] whitespace-nowrap"
                        >
                          {team.team_size}P
                        </td>
                      )}
                    </tr>
                  )
                })
              })
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}

export default function FacultyTeamAllocationReportSection() {
  const [academicYear, setAcademicYear] = useState('ALL')
  const [facultyFilter, setFacultyFilter] = useState('')
  const [searchInput, setSearchInput] = useState('')
  const [debouncedSearch, setDebouncedSearch] = useState('')

  const [report, setReport] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [exporting, setExporting] = useState('')

  useEffect(() => {
    const id = setTimeout(() => setDebouncedSearch(searchInput.trim()), 300)
    return () => clearTimeout(id)
  }, [searchInput])

  const loadReport = useCallback(
    async ({ signal } = {}) => {
      setLoading(true)
      setError('')
      try {
        const res = await api.getFacultyTeamAllocationReport(
          {
            academic_year: academicYear,
            faculty_id: facultyFilter,
            search: debouncedSearch,
          },
          signal ? { signal } : {}
        )
        if (!signal?.aborted) setReport(res)
      } catch (err) {
        if (signal?.aborted) return
        setError(err?.message || 'Unable to load faculty-wise team allocation report.')
      } finally {
        if (!signal?.aborted) setLoading(false)
      }
    },
    [academicYear, facultyFilter, debouncedSearch]
  )

  useEffect(() => {
    const controller = new AbortController()
    loadReport({ signal: controller.signal })
    return () => controller.abort()
  }, [loadReport])

  const handleExport = async (fmt, yearOverride = null) => {
    const key = `${fmt}:${yearOverride || academicYear}`
    setExporting(key)
    setError('')
    try {
      await api.downloadFacultyTeamAllocationReport(fmt, {
        academic_year: yearOverride || academicYear,
        faculty_id: facultyFilter,
        search: debouncedSearch,
      })
    } catch (err) {
      setError(err?.message || `Unable to export ${fmt.toUpperCase()} report.`)
    } finally {
      setExporting('')
    }
  }

  const facultyOptions = report?.faculty_options || []
  const showIi = academicYear === 'ALL' || academicYear === 'II-II'
  const showIii = academicYear === 'ALL' || academicYear === 'III-II'

  return (
    <div className="space-y-5">
      {/* Header & Actions */}
      <div className="portal-card p-5 flex flex-wrap items-center justify-between gap-3 print:border-0 print:shadow-none print:p-0">
        <div>
          <h2 className="text-base sm:text-lg font-extrabold text-[#010D47]">
            Faculty-Wise Approval Report
          </h2>
          <p className="text-xs text-slate-500">
            Live database allocations, team approval/rejection statuses, rejection reasons, and faculty remarks with merged Excel &amp; PDF exports.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 print:hidden">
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
            onClick={() => window.print()}
            className="btn-secondary py-2 px-3 text-xs inline-flex items-center gap-1.5"
          >
            <Printer className="h-3.5 w-3.5" />
            Print
          </button>
          <button
            type="button"
            disabled={Boolean(exporting) || loading}
            onClick={() => handleExport('xlsx', 'II-II')}
            className="btn-secondary py-2 px-3 text-xs inline-flex items-center gap-1.5"
          >
            <Download className="h-3.5 w-3.5 text-[#00FFFF]" />
            {exporting === 'xlsx:II-II' ? 'Exporting...' : 'Excel: II-II'}
          </button>
          <button
            type="button"
            disabled={Boolean(exporting) || loading}
            onClick={() => handleExport('xlsx', 'III-II')}
            className="btn-secondary py-2 px-3 text-xs inline-flex items-center gap-1.5"
          >
            <Download className="h-3.5 w-3.5 text-[#00FFFF]" />
            {exporting === 'xlsx:III-II' ? 'Exporting...' : 'Excel: III-II'}
          </button>
          <button
            type="button"
            disabled={Boolean(exporting) || loading}
            onClick={() => handleExport('xlsx', 'ALL')}
            className="btn-primary py-2 px-3 text-xs inline-flex items-center gap-1.5"
          >
            <Download className="h-3.5 w-3.5" />
            {exporting === 'xlsx:ALL' ? 'Exporting...' : 'Excel: All Years'}
          </button>
          <button
            type="button"
            disabled={Boolean(exporting) || loading}
            onClick={() => handleExport('pdf')}
            className="btn-secondary py-2 px-3 text-xs inline-flex items-center gap-1.5"
          >
            <FileText className="h-3.5 w-3.5" />
            {exporting.startsWith('pdf:') ? 'Exporting...' : 'PDF'}
          </button>
        </div>
      </div>

      {error && <AlertBanner type="error">{error}</AlertBanner>}

      {/* Filters */}
      <div className="portal-card p-4 grid grid-cols-1 gap-3 sm:grid-cols-3 print:hidden">
        <div className="flex gap-1.5 rounded-xl bg-slate-100 p-1">
          {[
            { key: 'ALL', label: 'Both Years' },
            { key: 'II-II', label: 'II-II (25CSE)' },
            { key: 'III-II', label: 'III-II (24CSE)' },
          ].map((opt) => (
            <button
              key={opt.key}
              type="button"
              onClick={() => setAcademicYear(opt.key)}
              className={`flex-1 rounded-lg px-2.5 py-1.5 text-xs font-bold transition cursor-pointer ${
                academicYear === opt.key
                  ? 'bg-[#010D47] text-[#00FFFF] shadow-xs'
                  : 'text-slate-600 hover:text-[#010D47]'
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>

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

        <div className="relative">
          <Search className="absolute left-3 top-2.5 h-3.5 w-3.5 text-slate-400" />
          <input
            type="text"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder="Search faculty, team number, or reg no"
            className="w-full rounded-xl border border-slate-300 bg-white pl-8 pr-3 py-2 text-xs text-[#010D47]"
          />
        </div>
      </div>

      {loading && !report ? (
        <div className="portal-card p-8 text-center text-xs text-slate-500">
          Loading faculty-wise team allocation report...
        </div>
      ) : report ? (
        <div className="space-y-6">
          {showIi && (
            <AllocatedMergedTable
              title="II-II (Second Year · 25CSE) — Faculty-Wise Allocated Teams"
              summary={report.ii_ii.summary}
              groups={report.ii_ii.faculty_groups}
            />
          )}

          {showIii && (
            <AllocatedMergedTable
              title="III-II (Third Year · 24CSE) — Faculty-Wise Allocated Teams"
              summary={report.iii_ii.summary}
              groups={report.iii_ii.faculty_groups}
            />
          )}

          {!facultyFilter && showIi && (
            <UnallocatedMergedTable
              title="Unallocated Teams — II-II (Second Year · 25CSE)"
              teams={report.ii_ii.unallocated_teams}
            />
          )}

          {!facultyFilter && showIii && (
            <UnallocatedMergedTable
              title="Unallocated Teams — III-II (Third Year · 24CSE)"
              teams={report.iii_ii.unallocated_teams}
            />
          )}
        </div>
      ) : null}
    </div>
  )
}
