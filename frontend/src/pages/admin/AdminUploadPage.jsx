import { useCallback, useEffect, useState } from 'react'
import {
  Download,
  FileSpreadsheet,
  History,
  ShieldCheck,
  Upload,
} from 'lucide-react'
import { api } from '../../services/api'
import AlertBanner from '../../components/AlertBanner'

function SummaryStatCard({ label, value, tone = 'slate' }) {
  const styles = {
    slate: 'bg-slate-50 border-slate-200 text-slate-900',
    emerald: 'bg-emerald-50 border-emerald-200 text-emerald-900',
    blue: 'bg-blue-50 border-blue-200 text-blue-900',
    amber: 'bg-amber-50 border-amber-200 text-amber-900',
    purple: 'bg-violet-50 border-violet-200 text-violet-900',
    red: 'bg-red-50 border-red-200 text-red-900',
  }
  const labelStyles = {
    slate: 'text-slate-500',
    emerald: 'text-emerald-700',
    blue: 'text-blue-700',
    amber: 'text-amber-700',
    purple: 'text-violet-700',
    red: 'text-red-700',
  }
  return (
    <div className={`rounded-xl border p-3 ${styles[tone] || styles.slate}`}>
      <p className={`text-xs font-semibold ${labelStyles[tone] || labelStyles.slate}`}>
        {label}
      </p>
      <p className="mt-0.5 text-xl font-extrabold">{value}</p>
    </div>
  )
}

function ImportSummaryBlock({ title, result }) {
  if (!result) return null
  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-lg font-bold text-[#010D47]">{title}</h2>
          {result.filename && (
            <p className="text-xs text-slate-500 mt-0.5">
              Source file: <span className="font-mono font-semibold">{result.filename}</span>
            </p>
          )}
        </div>
        {result.dry_run && (
          <span className="rounded-full bg-amber-100 px-3 py-1 text-xs font-bold text-amber-900">
            Preview Only — Not Yet Applied
          </span>
        )}
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-7">
        <SummaryStatCard label="Total Excel Rows" value={result.total_rows} tone="slate" />
        <SummaryStatCard label="Newly Added" value={result.imported_count} tone="emerald" />
        <SummaryStatCard label="Updated" value={result.updated_count} tone="blue" />
        <SummaryStatCard
          label="Unchanged"
          value={result.unchanged_count ?? result.skipped_count}
          tone="amber"
        />
        <SummaryStatCard
          label="Duplicates"
          value={result.duplicate_count ?? 0}
          tone="slate"
        />
        <SummaryStatCard
          label="Invalid"
          value={result.invalid_count ?? result.failed_count}
          tone="red"
        />
        <SummaryStatCard
          label="Manual Verify"
          value={result.manual_verification_count ?? 0}
          tone="purple"
        />
      </div>

      {result.preview_changes && result.preview_changes.length > 0 && (
        <div className="space-y-2">
          <h3 className="text-sm font-bold text-[#010D47]">
            Records to Add / Update ({result.preview_changes.length})
          </h3>
          <div className="max-h-72 overflow-auto rounded-xl border border-slate-200">
            <table className="min-w-full divide-y divide-slate-200 text-xs">
              <thead className="bg-[#010D47] text-white sticky top-0">
                <tr>
                  <th className="px-3 py-2 text-left">Action</th>
                  <th className="px-3 py-2 text-left">Reg. No</th>
                  <th className="px-3 py-2 text-left">Student Name</th>
                  <th className="px-3 py-2 text-left">Section</th>
                  <th className="px-3 py-2 text-left">CGPA Change</th>
                  <th className="px-3 py-2 text-left">Changed Fields</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 bg-white">
                {result.preview_changes.slice(0, 150).map((item, idx) => (
                  <tr key={`${item.registration_number}-${idx}`}>
                    <td className="px-3 py-2">
                      <span
                        className={`inline-flex rounded-full px-2 py-0.5 text-[10px] font-bold ${
                          item.action === 'INSERT'
                            ? 'bg-emerald-100 text-emerald-800'
                            : item.action === 'DELETE'
                            ? 'bg-red-100 text-red-800'
                            : 'bg-blue-100 text-blue-800'
                        }`}
                      >
                        {item.action}
                      </span>
                    </td>
                    <td className="px-3 py-2 font-mono font-bold text-[#010D47]">
                      {item.registration_number}
                    </td>
                    <td className="px-3 py-2 font-semibold text-slate-800">{item.name}</td>
                    <td className="px-3 py-2">{item.section || '—'}</td>
                    <td className="px-3 py-2 font-semibold">
                      {item.action === 'INSERT'
                        ? item.new_cgpa_display || 'Not Available'
                        : `${item.previous_cgpa_display || 'Not Available'} → ${item.new_cgpa_display || 'Not Available'}`}
                    </td>
                    <td className="px-3 py-2 text-slate-600">
                      {(item.changed_fields || []).join(', ')}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {result.preview_changes.length > 150 && (
            <p className="text-xs text-slate-500">
              Showing first 150 of {result.preview_changes.length} changed records.
            </p>
          )}
        </div>
      )}

      {result.manual_verification_rows && result.manual_verification_rows.length > 0 && (
        <div className="space-y-2">
          <h3 className="text-sm font-bold text-violet-900">
            Records Requiring Manual Verification ({result.manual_verification_rows.length})
          </h3>
          <div className="max-h-56 overflow-auto rounded-xl border border-violet-200">
            <table className="min-w-full divide-y divide-violet-200 text-xs">
              <thead className="bg-violet-50 text-violet-900 sticky top-0">
                <tr>
                  <th className="px-3 py-2 text-left">Row</th>
                  <th className="px-3 py-2 text-left">Registration No</th>
                  <th className="px-3 py-2 text-left">Notice</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-violet-100 bg-white">
                {result.manual_verification_rows.map((mv, i) => (
                  <tr key={i}>
                    <td className="px-3 py-2 font-bold">{mv.row_number || '—'}</td>
                    <td className="px-3 py-2 font-mono font-semibold">
                      {mv.registration_number || '—'}
                    </td>
                    <td className="px-3 py-2 text-violet-900">{mv.error}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {result.errors && result.errors.length > 0 && (
        <div className="space-y-2">
          <h3 className="text-sm font-bold text-red-800">
            Invalid Records ({result.errors.length})
          </h3>
          <div className="max-h-56 overflow-auto rounded-xl border border-red-200">
            <table className="min-w-full divide-y divide-red-200 text-xs">
              <thead className="bg-red-50 text-red-800 sticky top-0">
                <tr>
                  <th className="px-3 py-2 text-left">Row</th>
                  <th className="px-3 py-2 text-left">Registration No</th>
                  <th className="px-3 py-2 text-left">Error</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-red-100 bg-white">
                {result.errors.map((err, i) => (
                  <tr key={i}>
                    <td className="px-3 py-2 font-bold">{err.row_number}</td>
                    <td className="px-3 py-2 font-mono">{err.registration_number || '—'}</td>
                    <td className="px-3 py-2 text-red-700">{err.error}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}

export default function AdminUploadPage() {
  const [file, setFile] = useState(null)
  const [uploading, setUploading] = useState(false)
  const [uploadError, setUploadError] = useState('')
  const [result, setResult] = useState(null)

  // Multi-Year Two-File Batch Import state
  const [batch, setBatch] = useState('III-II CSE')
  const [nominalFile, setNominalFile] = useState(null)
  const [dobFile, setDobFile] = useState(null)
  const [batchLoading, setBatchLoading] = useState(false)
  const [batchError, setBatchError] = useState('')
  const [batchNotice, setBatchNotice] = useState('')
  const [batchResult, setBatchResult] = useState(null)

  // Complete Team Data Import state
  const [teamFile, setTeamFile] = useState(null)
  const [teamLoading, setTeamLoading] = useState(false)
  const [teamError, setTeamError] = useState('')
  const [teamNotice, setTeamNotice] = useState('')
  const [teamResult, setTeamResult] = useState(null)

  // Import History state
  const [importHistory, setImportHistory] = useState([])
  const [historyLoading, setHistoryLoading] = useState(false)

  const loadImportHistory = useCallback(async () => {
    setHistoryLoading(true)
    try {
      const logs = await api.getImportHistory(25)
      setImportHistory(Array.isArray(logs) ? logs : [])
    } catch {
      // keep silent if logs fail
    } finally {
      setHistoryLoading(false)
    }
  }, [])

  useEffect(() => {
    loadImportHistory()
  }, [loadImportHistory])

  const handleTeamImport = async (dryRun) => {
    setTeamError('')
    setTeamNotice('')
    if (!teamFile) {
      setTeamError('Please select a Complete Team Details (.xlsx or .csv) file.')
      return
    }
    setTeamLoading(true)
    try {
      const res = await api.importCompleteTeams(teamFile, dryRun)
      setTeamResult(res)
      if (!dryRun) {
        setTeamNotice(
          `Team import committed: ${res.imported_teams_count} team(s) and ${res.imported_members_count} member(s) imported.`
        )
        setTeamFile(null)
        await loadImportHistory()
      }
    } catch (err) {
      setTeamError(err.message || 'Team import failed.')
    } finally {
      setTeamLoading(false)
    }
  }

  const handleDownloadTeamErrorsCsv = () => {
    if (!teamResult?.errors?.length) return
    const header = ['Row', 'Team Number', 'Registration Number', 'Student Name', 'Error Type', 'Reason']
    const escapeCsv = (val) => `"${String(val ?? '').replace(/"/g, '""')}"`
    const lines = [
      header.map(escapeCsv).join(','),
      ...teamResult.errors.map((err) =>
        [
          err.row_number ?? '',
          err.team_number ?? '',
          err.registration_number ?? '',
          err.student_name ?? '',
          err.error_type ?? '',
          err.reason ?? '',
        ]
          .map(escapeCsv)
          .join(',')
      ),
    ]
    const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = 'team_import_errors.csv'
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
  }

  const handleBatchImport = async (dryRun) => {
    setBatchError('')
    setBatchNotice('')
    if (!nominalFile || !dobFile) {
      setBatchError('Please select both the Student Nominal List and Student DOB List files.')
      return
    }
    setBatchLoading(true)
    try {
      const res = await api.batchImportStudents({
        batch,
        nominalFile,
        dobFile,
        dryRun,
      })
      setBatchResult(res)
      if (!dryRun) {
        setBatchNotice(
          `${batch} import committed: ${res.inserted_count} added, ${res.updated_count} updated, ${res.unchanged_count} unchanged.`
        )
        setNominalFile(null)
        setDobFile(null)
        await loadImportHistory()
      }
    } catch (err) {
      setBatchError(err.message || 'Batch import failed.')
    } finally {
      setBatchLoading(false)
    }
  }

  const handleUpload = async (e) => {
    e.preventDefault()
    setUploadError('')
    setResult(null)
    if (!file) {
      setUploadError('Please select a .csv or .xlsx file to upload.')
      return
    }
    setUploading(true)
    try {
      const res = await api.uploadStudentsFile(file)
      setResult(res)
      setFile(null)
    } catch (err) {
      setUploadError(err.message || 'Upload failed.')
    } finally {
      setUploading(false)
    }
  }

  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6 space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-extrabold text-[#010D47]">
            Student Data Management
          </h1>
          <p className="text-sm text-slate-500">
            Upload a student roster Excel (.xlsx) or CSV (.csv) file to add or update student master records.
          </p>
        </div>

        <button
          type="button"
          onClick={() => api.downloadStudentsTemplate()}
          className="btn-secondary py-2 px-4 text-xs sm:text-sm"
        >
          <Download className="h-4 w-4 text-[#00FFFF]" />
          Download Sample Excel Template
        </button>
      </div>

      {result && <ImportSummaryBlock title="Latest Import Summary" result={result} />}

      {/* Multi-Year Two-File Batch Import Card (Nominal List + DOB List JOIN) */}
      <div className="portal-card p-6 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-bold text-[#010D47]">
              Multi-Year Two-File Batch Import (Nominal List + DOB List)
            </h2>
            <p className="text-xs text-slate-500 mt-0.5">
              Upload the Nominal List and DOB List for <strong>III-II CSE</strong> or{' '}
              <strong>II-II CSE</strong>. Records are joined by HTNO / Registration Number and
              validated before committing.
            </p>
          </div>
          <select
            value={batch}
            onChange={(e) => {
              setBatch(e.target.value)
              setBatchResult(null)
              setBatchNotice('')
              setBatchError('')
            }}
            className="rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-sm font-bold text-[#010D47]"
          >
            <option value="III-II CSE">III-II CSE</option>
            <option value="II-II CSE">II-II CSE</option>
          </select>
        </div>

        {batchError && <AlertBanner type="error">{batchError}</AlertBanner>}
        {batchNotice && <AlertBanner type="success">{batchNotice}</AlertBanner>}

        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <label className="flex flex-col items-center justify-center rounded-2xl border-2 border-dashed border-slate-300 bg-[#F5F7FC] p-5 cursor-pointer hover:border-[#010D47] hover:bg-white transition">
            <FileSpreadsheet className="h-8 w-8 text-[#010D47] mb-1.5" />
            <span className="text-xs font-bold uppercase text-slate-500">
              A. {batch} Nominal List
            </span>
            <span className="text-sm font-bold text-[#010D47] mt-1 text-center">
              {nominalFile ? nominalFile.name : 'Choose Nominal List (.xlsx / .csv)'}
            </span>
            <input
              type="file"
              accept=".csv,.xlsx,.xlsm"
              onChange={(e) => {
                setNominalFile(e.target.files?.[0] || null)
                setBatchResult(null)
              }}
              className="hidden"
            />
          </label>

          <label className="flex flex-col items-center justify-center rounded-2xl border-2 border-dashed border-slate-300 bg-[#F5F7FC] p-5 cursor-pointer hover:border-[#010D47] hover:bg-white transition">
            <FileSpreadsheet className="h-8 w-8 text-[#FF6600] mb-1.5" />
            <span className="text-xs font-bold uppercase text-slate-500">
              B. {batch} DOB List
            </span>
            <span className="text-sm font-bold text-[#010D47] mt-1 text-center">
              {dobFile ? dobFile.name : 'Choose DOB List (.xlsx / .csv)'}
            </span>
            <input
              type="file"
              accept=".csv,.xlsx,.xlsm"
              onChange={(e) => {
                setDobFile(e.target.files?.[0] || null)
                setBatchResult(null)
              }}
              className="hidden"
            />
          </label>
        </div>

        <div className="flex flex-wrap justify-end gap-3">
          <button
            type="button"
            disabled={batchLoading || !nominalFile || !dobFile}
            onClick={() => handleBatchImport(true)}
            className="btn-secondary py-2.5 px-5 text-xs sm:text-sm"
          >
            {batchLoading ? 'Validating...' : 'Preview & Validate JOIN'}
          </button>
          {batchResult && batchResult.dry_run && (
            <button
              type="button"
              disabled={batchLoading || batchResult.matched_count === 0}
              onClick={() => handleBatchImport(false)}
              className="btn-primary py-2.5 px-5 text-xs sm:text-sm"
            >
              <Upload className="h-4 w-4" />
              {batchLoading
                ? 'Committing...'
                : `Confirm & Import ${batchResult.matched_count} Matched Record(s)`}
            </button>
          )}
        </div>

        {batchResult && (
          <div className="space-y-4 border-t border-slate-200 pt-4">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-8">
              <SummaryStatCard label="Nominal Rows" value={batchResult.total_nominal_rows} tone="slate" />
              <SummaryStatCard label="DOB Rows" value={batchResult.total_dob_rows} tone="slate" />
              <SummaryStatCard label="Matched" value={batchResult.matched_count} tone="emerald" />
              <SummaryStatCard label="New" value={batchResult.inserted_count} tone="emerald" />
              <SummaryStatCard label="Updates" value={batchResult.updated_count} tone="blue" />
              <SummaryStatCard label="Unmatched Nom" value={batchResult.unmatched_nominal_count} tone="amber" />
              <SummaryStatCard label="Unmatched DOB" value={batchResult.unmatched_dob_count} tone="amber" />
              <SummaryStatCard label="Rejected" value={batchResult.rejected_count} tone="red" />
            </div>

            {batchResult.rejected_rows?.length > 0 && (
              <div className="space-y-2">
                <h3 className="text-sm font-bold text-red-700">
                  Rejected / Unmatched Records ({batchResult.rejected_rows.length})
                </h3>
                <div className="max-h-56 overflow-auto rounded-xl border border-red-200">
                  <table className="min-w-full divide-y divide-red-100 text-xs">
                    <thead className="bg-red-50 text-red-900 sticky top-0">
                      <tr>
                        <th className="px-3 py-2 text-left">Source</th>
                        <th className="px-3 py-2 text-left">Row</th>
                        <th className="px-3 py-2 text-left">Reg. No</th>
                        <th className="px-3 py-2 text-left">Name</th>
                        <th className="px-3 py-2 text-left">Reason</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-red-100 bg-white">
                      {batchResult.rejected_rows.slice(0, 150).map((r, idx) => (
                        <tr key={`${r.source}-${r.row_number}-${idx}`}>
                          <td className="px-3 py-1.5 font-bold">{r.source}</td>
                          <td className="px-3 py-1.5">{r.row_number || '—'}</td>
                          <td className="px-3 py-1.5 font-mono">{r.registration_number || '—'}</td>
                          <td className="px-3 py-1.5">{r.student_name || '—'}</td>
                          <td className="px-3 py-1.5 text-red-700">{r.reason}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Manual Upload Card */}
      <div className="portal-card p-6 space-y-5">
        <div>
          <h2 className="text-base font-bold text-[#010D47]">
            Manual Roster Upload (.xlsx / .csv)
          </h2>
          <p className="text-xs text-slate-500 mt-0.5">
            Alternatively, upload an Excel or CSV file directly from your computer.
          </p>
        </div>

        {uploadError && <AlertBanner type="error">{uploadError}</AlertBanner>}

        <form onSubmit={handleUpload} className="space-y-4">
          <label className="flex flex-col items-center justify-center rounded-2xl border-2 border-dashed border-slate-300 bg-[#F5F7FC] p-8 cursor-pointer hover:border-[#010D47] hover:bg-white transition">
            <FileSpreadsheet className="h-10 w-10 text-[#010D47] mb-2" />
            <span className="text-sm font-bold text-[#010D47]">
              {file ? file.name : 'Choose a .csv or .xlsx student roster file'}
            </span>
            <span className="text-xs text-slate-500 mt-1">
              Initial login credentials are verified from each student’s DOB
            </span>
            <input
              type="file"
              accept=".csv,.xlsx,.xlsm"
              onChange={(e) => setFile(e.target.files?.[0] || null)}
              className="hidden"
            />
          </label>

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={uploading || !file}
              className="btn-primary py-2.5 px-6"
            >
              <Upload className="h-4 w-4" />
              {uploading ? 'Uploading & Importing...' : 'Upload Student Roster'}
            </button>
          </div>
        </form>
      </div>

      {/* Complete Team Data Import Card */}
      <div className="portal-card p-6 space-y-5">
        <div>
          <h2 className="text-base font-bold text-[#010D47] flex items-center gap-2">
            <ShieldCheck className="h-5 w-5 text-[#FF6600]" />
            Complete Team Data Import (.xlsx / .csv)
          </h2>
          <p className="text-xs text-slate-500 mt-0.5">
            Import complete team details (supports merged Team Number cells, <code>(Leader)</code> tags,
            GitHub/LinkedIn links, and optional Faculty allocation). Matches members against existing student
            master records and previews conflicts before committing.
          </p>
        </div>

        {teamError && <AlertBanner type="error">{teamError}</AlertBanner>}
        {teamNotice && <AlertBanner type="success">{teamNotice}</AlertBanner>}

        <label className="flex flex-col items-center justify-center rounded-2xl border-2 border-dashed border-slate-300 bg-[#F5F7FC] p-7 cursor-pointer hover:border-[#010D47] hover:bg-white transition">
          <FileSpreadsheet className="h-9 w-9 text-[#010D47] mb-2" />
          <span className="text-sm font-bold text-[#010D47]">
            {teamFile ? teamFile.name : 'Choose Complete_Team_Details (.xlsx / .csv)'}
          </span>
          <span className="text-xs text-slate-500 mt-1">
            Existing teams and student allocations are never overwritten on conflict
          </span>
          <input
            type="file"
            accept=".csv,.xlsx,.xlsm"
            onChange={(e) => {
              setTeamFile(e.target.files?.[0] || null)
              setTeamResult(null)
              setTeamNotice('')
              setTeamError('')
            }}
            className="hidden"
          />
        </label>

        <div className="flex flex-wrap justify-end gap-3">
          <button
            type="button"
            disabled={teamLoading || !teamFile}
            onClick={() => handleTeamImport(true)}
            className="btn-secondary py-2.5 px-5 text-xs sm:text-sm"
          >
            {teamLoading ? 'Validating...' : 'Preview & Validate Teams'}
          </button>
          {teamResult && teamResult.dry_run && (
            <button
              type="button"
              disabled={teamLoading || teamResult.valid_teams_count === 0}
              onClick={() => handleTeamImport(false)}
              className="btn-primary py-2.5 px-5 text-xs sm:text-sm"
            >
              <Upload className="h-4 w-4" />
              {teamLoading
                ? 'Importing...'
                : `Confirm & Import ${teamResult.valid_teams_count} Valid Team(s)`}
            </button>
          )}
        </div>

        {teamResult && (
          <div className="space-y-4 border-t border-slate-200 pt-4">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-7">
              <SummaryStatCard label="Total Rows" value={teamResult.total_rows} tone="slate" />
              <SummaryStatCard label="Teams Detected" value={teamResult.total_teams_detected} tone="slate" />
              <SummaryStatCard label="Valid Teams" value={teamResult.valid_teams_count} tone="emerald" />
              <SummaryStatCard label="Imported Teams" value={teamResult.imported_teams_count} tone="blue" />
              <SummaryStatCard label="Skipped" value={teamResult.skipped_count} tone="amber" />
              <SummaryStatCard label="Duplicates/Conflicts" value={teamResult.duplicate_count + teamResult.conflict_count} tone="purple" />
              <SummaryStatCard label="Errors" value={teamResult.failed_count} tone="red" />
            </div>

            {Object.keys(teamResult.detected_columns || {}).length > 0 && (
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700">
                <strong className="text-[#010D47]">Detected Column Mapping: </strong>
                {Object.entries(teamResult.detected_columns)
                  .map(([field, col]) => `${col} → ${field}`)
                  .join(' • ')}
              </div>
            )}

            {teamResult.preview_teams?.length > 0 && (
              <div className="space-y-2">
                <h3 className="text-sm font-bold text-[#010D47]">
                  Valid Teams Preview ({teamResult.preview_teams.length})
                </h3>
                <div className="max-h-64 overflow-auto rounded-xl border border-slate-200">
                  <table className="min-w-full divide-y divide-slate-200 text-xs">
                    <thead className="bg-[#010D47] text-white sticky top-0">
                      <tr>
                        <th className="px-3 py-2 text-left">Team No</th>
                        <th className="px-3 py-2 text-left">Group</th>
                        <th className="px-3 py-2 text-left">Size</th>
                        <th className="px-3 py-2 text-left">Leader</th>
                        <th className="px-3 py-2 text-left">Members</th>
                        <th className="px-3 py-2 text-left">Faculty</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 bg-white">
                      {teamResult.preview_teams.slice(0, 150).map((t) => (
                        <tr key={t.team_number}>
                          <td className="px-3 py-2 font-mono font-bold text-[#010D47]">{t.team_number}</td>
                          <td className="px-3 py-2">{t.group_name}</td>
                          <td className="px-3 py-2">{t.team_size}P</td>
                          <td className="px-3 py-2 font-semibold">
                            {t.leader_name} ({t.leader_registration_number})
                          </td>
                          <td className="px-3 py-2 font-mono text-[11px] text-slate-600">
                            {t.member_registrations.join(', ')}
                          </td>
                          <td className="px-3 py-2">{t.faculty_name || '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {teamResult.errors?.length > 0 && (
              <div className="space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-sm font-bold text-red-700">
                    Validation Errors &amp; Conflicts ({teamResult.errors.length})
                  </h3>
                  <button
                    type="button"
                    onClick={handleDownloadTeamErrorsCsv}
                    className="btn-outline py-1.5 px-3 text-xs"
                  >
                    <Download className="h-3.5 w-3.5" />
                    Download Error Report (.csv)
                  </button>
                </div>
                <div className="max-h-56 overflow-auto rounded-xl border border-red-200">
                  <table className="min-w-full divide-y divide-red-100 text-xs">
                    <thead className="bg-red-50 text-red-900 sticky top-0">
                      <tr>
                        <th className="px-3 py-2 text-left">Row</th>
                        <th className="px-3 py-2 text-left">Team</th>
                        <th className="px-3 py-2 text-left">Reg. No</th>
                        <th className="px-3 py-2 text-left">Type</th>
                        <th className="px-3 py-2 text-left">Reason</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-red-100 bg-white">
                      {teamResult.errors.slice(0, 150).map((err, idx) => (
                        <tr key={`${err.row_number}-${idx}`}>
                          <td className="px-3 py-1.5">{err.row_number ?? '—'}</td>
                          <td className="px-3 py-1.5 font-mono">{err.team_number || '—'}</td>
                          <td className="px-3 py-1.5 font-mono">{err.registration_number || '—'}</td>
                          <td className="px-3 py-1.5 font-bold">{err.error_type}</td>
                          <td className="px-3 py-1.5 text-red-700">{err.reason}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Import History Card */}
      <div className="portal-card p-6 space-y-4">
        <div className="flex items-center justify-between gap-3">
          <h2 className="text-base font-bold text-[#010D47] flex items-center gap-2">
            <History className="h-5 w-5 text-[#FF6600]" />
            Import History
          </h2>
          <button
            type="button"
            onClick={loadImportHistory}
            className="btn-outline py-1.5 px-3 text-xs"
          >
            Refresh
          </button>
        </div>

        {historyLoading && importHistory.length === 0 ? (
          <p className="text-xs text-slate-500">Loading import history...</p>
        ) : importHistory.length === 0 ? (
          <p className="text-xs text-slate-500">No imports recorded yet.</p>
        ) : (
          <div className="overflow-x-auto rounded-xl border border-slate-200">
            <table className="min-w-full divide-y divide-slate-200 text-xs">
              <thead className="bg-slate-50 font-bold uppercase text-slate-600">
                <tr>
                  <th className="px-3 py-2 text-left">Timestamp</th>
                  <th className="px-3 py-2 text-left">Admin</th>
                  <th className="px-3 py-2 text-left">Source / File</th>
                  <th className="px-3 py-2 text-left">Inserted</th>
                  <th className="px-3 py-2 text-left">Updated</th>
                  <th className="px-3 py-2 text-left">Invalid</th>
                  <th className="px-3 py-2 text-left">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 bg-white">
                {importHistory.map((log) => (
                  <tr key={log.id}>
                    <td className="px-3 py-2 text-slate-500">
                      {new Date(log.created_at).toLocaleString()}
                    </td>
                    <td className="px-3 py-2 font-semibold text-[#010D47]">
                      {log.admin_username}
                    </td>
                    <td className="px-3 py-2 font-mono">{log.filename}</td>
                    <td className="px-3 py-2 text-emerald-700 font-bold">{log.inserted_count}</td>
                    <td className="px-3 py-2 text-blue-700 font-bold">{log.updated_count}</td>
                    <td className="px-3 py-2 text-red-700 font-bold">{log.invalid_count}</td>
                    <td className="px-3 py-2">
                      <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-bold text-slate-700">
                        {log.status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}
