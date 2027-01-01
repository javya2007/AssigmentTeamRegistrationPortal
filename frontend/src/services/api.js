import {
  API_REQUEST_TIMEOUT_MS,
  buildApiUrl,
} from '../config/api'

const TOKEN_KEYS = {
  student: 'portal_student_token',
  admin: 'portal_admin_token',
  faculty: 'portal_faculty_token',
}
const VALID_ROLES = ['student', 'admin', 'faculty']
const ACTIVE_ROLE_KEY = 'portal_active_role'
const inflightGetRequests = new Map()

export class ApiError extends Error {
  constructor(message, status, data = null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.data = data
  }
}

function parseJwtPayload(token) {
  try {
    if (!token || typeof token !== 'string') return null
    const parts = token.split('.')
    if (parts.length !== 3) return null
    const base64 = parts[1].replace(/-/g, '+').replace(/_/g, '/')
    const jsonStr = decodeURIComponent(
      atob(base64)
        .split('')
        .map((c) => '%' + ('00' + c.charCodeAt(0).toString(16)).slice(-2))
        .join('')
    )
    return JSON.parse(jsonStr)
  } catch {
    return null
  }
}

export function isTokenStructurallyValid(token, expectedRole = null) {
  const payload = parseJwtPayload(token)
  if (!payload || !payload.sub) return false
  if (!VALID_ROLES.includes(payload.role)) return false
  if (expectedRole && payload.role !== expectedRole) return false
  if (typeof payload.exp === 'number' && payload.exp * 1000 <= Date.now()) {
    return false
  }
  return true
}

export function setAuthSession(token, role) {
  if (!token || !VALID_ROLES.includes(role)) return
  try {
    for (const r of VALID_ROLES) {
      if (r !== role) {
        localStorage.removeItem(TOKEN_KEYS[r])
      }
    }
    localStorage.setItem(TOKEN_KEYS[role], token)
    localStorage.setItem(ACTIVE_ROLE_KEY, role)
  } catch {
    // ignore storage errors
  }
}

export function clearAuthSession() {
  try {
    localStorage.removeItem(TOKEN_KEYS.student)
    localStorage.removeItem(TOKEN_KEYS.admin)
    localStorage.removeItem(TOKEN_KEYS.faculty)
    localStorage.removeItem(ACTIVE_ROLE_KEY)
  } catch {
    // ignore storage errors
  }
}

export function getAuthToken(expectedRole = null) {
  try {
    const role = expectedRole || localStorage.getItem(ACTIVE_ROLE_KEY)
    if (!VALID_ROLES.includes(role)) return null
    const token = localStorage.getItem(TOKEN_KEYS[role])
    if (!isTokenStructurallyValid(token, role)) {
      localStorage.removeItem(TOKEN_KEYS[role])
      if (!expectedRole && localStorage.getItem(ACTIVE_ROLE_KEY) === role) {
        localStorage.removeItem(ACTIVE_ROLE_KEY)
      }
      return null
    }
    return token
  } catch {
    return null
  }
}

function resolveExpectedRoleForPath(path) {
  if (path.startsWith('/api/admin')) return 'admin'
  if (path.startsWith('/api/faculty')) return 'faculty'
  if (path.startsWith('/api/student') || path.startsWith('/api/teams')) return 'student'
  return null
}

function isPublicAuthPath(path) {
  return (
    path === '/api/auth/student/login' ||
    path === '/api/auth/admin/login' ||
    path === '/api/auth/faculty/login' ||
    path === '/api/auth/logout'
  )
}

function handleUnauthorizedResponse(path) {
  if (isPublicAuthPath(path)) return
  clearAuthSession()
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new Event('portal:unauthorized'))
  }
}

async function fetchWithTimeout(url, fetchOptions, timeoutMs = API_REQUEST_TIMEOUT_MS) {
  const controller = new AbortController()
  const timeoutId = setTimeout(() => controller.abort(), timeoutMs)
  const callerSignal = fetchOptions.signal
  const onCallerAbort = () => controller.abort()
  if (callerSignal) {
    if (callerSignal.aborted) controller.abort()
    else callerSignal.addEventListener('abort', onCallerAbort, { once: true })
  }
  try {
    return await fetch(url, {
      ...fetchOptions,
      signal: controller.signal,
    })
  } catch (err) {
    if (err?.name === 'AbortError') {
      throw new ApiError(
        'The server took too long to respond. Please try again.',
        408
      )
    }
    throw new ApiError(
      'Unable to reach the server. Please check your connection and backend URL.',
      0
    )
  } finally {
    clearTimeout(timeoutId)
    if (callerSignal) callerSignal.removeEventListener('abort', onCallerAbort)
  }
}

async function request(path, options = {}) {
  const method = (options.method || 'GET').toUpperCase()
  const url = buildApiUrl(path)
  const expectedRole = options.authRole || resolveExpectedRoleForPath(path)
  const token = isPublicAuthPath(path) ? null : getAuthToken(expectedRole)

  // Deduplicate identical concurrent GET requests when no caller-specific AbortSignal is supplied.
  const dedupeKey =
    method === 'GET' && !options.signal ? `${url}::${token || ''}` : null
  if (dedupeKey && inflightGetRequests.has(dedupeKey)) {
    return inflightGetRequests.get(dedupeKey)
  }

  const execute = async () => {
    const isFormData = options.body instanceof FormData
    const { timeoutMs, authRole: _authRole, retries: _retries, ...fetchOverrides } = options

    const isBodyMethod = method !== 'GET' && method !== 'HEAD'
    const headers = {
      ...(!isFormData && isBodyMethod ? { 'Content-Type': 'application/json' } : {}),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(options.headers || {}),
    }

    const maxAttempts = method === 'GET' ? (options.retries ?? 1) + 1 : 1
    let res
    for (let attempt = 1; attempt <= maxAttempts; attempt += 1) {
      try {
        res = await fetchWithTimeout(
          url,
          {
            credentials: 'include',
            ...fetchOverrides,
            headers,
          },
          timeoutMs || API_REQUEST_TIMEOUT_MS
        )
      } catch (err) {
        const retryable = attempt < maxAttempts && (err?.status === 0 || err?.status === 408)
        if (retryable) {
          await new Promise((resolve) => setTimeout(resolve, 300 * attempt))
          continue
        }
        throw err
      }

      if (
        attempt < maxAttempts &&
        (res.status === 502 || res.status === 504)
      ) {
        await new Promise((resolve) => setTimeout(resolve, 300 * attempt))
        continue
      }
      break
    }

    if (!res.ok) {
      let message = ''
      let data = null
      try {
        data = await res.json()
        if (typeof data?.detail === 'string') {
          message = data.detail
        } else if (Array.isArray(data?.detail)) {
          message = data.detail
            .map((item) => {
              const loc = Array.isArray(item.loc)
                ? item.loc.filter((x) => x !== 'body').join('.')
                : ''
              return loc ? `${loc}: ${item.msg}` : item.msg
            })
            .join(' | ')
        } else if (typeof data?.message === 'string' && data.message.trim()) {
          message = data.message.trim()
        }
      } catch {
        // non-JSON response body
      }

      const emailProviderErrorCodes = new Set([
        'EMAIL_PROVIDER_UNCONFIGURED',
        'GMAIL_AUTH_FAILED',
        'GMAIL_REFRESH_TOKEN_EXPIRED',
        'GMAIL_PERMISSION_DENIED',
        'GMAIL_QUOTA_EXCEEDED',
        'EMAIL_PROVIDER_TIMEOUT',
        'EMAIL_SEND_FAILED',
      ])
      const isEmailProviderError =
        typeof data?.error_code === 'string' &&
        emailProviderErrorCodes.has(data.error_code)

      if (res.status === 401 && !isEmailProviderError) {
        handleUnauthorizedResponse(path)
      }

      if (res.status === 429) {
        const retryAfter = res.headers.get('Retry-After')
        message =
          message ||
          (retryAfter
            ? `Too many requests. Please wait ${retryAfter} seconds and try again.`
            : 'Too many requests. Please wait a moment and try again.')
      } else if (
        res.status === 502 ||
        res.status === 503 ||
        res.status === 504 ||
        (res.status === 404 && /application not found/i.test(message))
      ) {
        message =
          data?.detail ||
          'Backend server is currently unavailable or offline. Please check that the Railway backend service is running and try again.'
        if (
          res.status === 503 &&
          typeof data?.detail === 'string' &&
          data.detail.includes('Student Portal is currently unavailable') &&
          typeof window !== 'undefined'
        ) {
          window.dispatchEvent(
            new CustomEvent('portal:maintenance', { detail: data.detail })
          )
        }
      } else if (!message) {
        const defaults = {
          400: 'Invalid request. Please check your input and try again.',
          401: 'Authentication required or session expired. Please log in again.',
          403: 'You do not have permission to perform this action.',
          404: 'Requested resource was not found.',
          422: 'Validation failed. Please check the submitted fields.',
          500: 'Internal server error occurred while processing the request.',
        }
        message = defaults[res.status] || `Request failed (${res.status}). Please try again.`
      }

      throw new ApiError(message, res.status, data)
    }

    const contentType = res.headers.get('content-type') || ''
    if (contentType.includes('application/json')) {
      return res.json()
    }
    return res
  }

  if (!dedupeKey) {
    return execute()
  }

  const promise = execute().finally(() => {
    inflightGetRequests.delete(dedupeKey)
  })
  inflightGetRequests.set(dedupeKey, promise)
  return promise
}

async function downloadFile(path, fallbackFilename) {
  const url = buildApiUrl(path)
  const expectedRole = resolveExpectedRoleForPath(path)
  const token = getAuthToken(expectedRole)
  const res = await fetchWithTimeout(
    url,
    {
      method: 'GET',
      credentials: 'include',
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    },
    60000
  )
  if (!res.ok) {
    if (res.status === 401) {
      handleUnauthorizedResponse(path)
    }
    let message = `Download failed (${res.status})`
    try {
      const data = await res.json()
      if (data?.detail) message = data.detail
    } catch {
      // ignore
    }
    throw new ApiError(message, res.status)
  }

  const blob = await res.blob()
  const disposition = res.headers.get('content-disposition') || ''
  const match = disposition.match(/filename="?([^"]+)"?/i)
  const filename = match ? match[1] : fallbackFilename

  const objectUrl = window.URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = objectUrl
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.URL.revokeObjectURL(objectUrl)
}

export const api = {
  healthCheck: () => request('/api/health'),
  getPortalStatus: () => request('/api/portal/status'),

  // Auth
  studentLogin: (registration_number, password) =>
    request('/api/auth/student/login', {
      method: 'POST',
      body: JSON.stringify({ registration_number, password }),
    }),
  adminLogin: (username, password) =>
    request('/api/auth/admin/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    }),
  logout: () =>
    request('/api/auth/logout', {
      method: 'POST',
    }),
  getMe: () => request('/api/auth/me'),

  // Student & Teams
  getStudentProfile: () => request('/api/student/me'),
  getStudentMyTeam: () => request('/api/student/my-team'),
  updateStudentTeamContact: (payload) =>
    request('/api/student/my-team/contact', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  verifyMyTeamMember: (registration_number) =>
    request('/api/student/my-team/verify-member', {
      method: 'POST',
      body: JSON.stringify({ registration_number }),
    }),
  addStudentTeamMember: (payload) =>
    request('/api/student/my-team/members', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  submitStudentProjectTitle: (payload) =>
    request('/api/student/my-team/project-title', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getStudentWeeklyActivities: () => request('/api/student/my-team/weekly-activities'),
  updateStudentWeeklyProgress: (activityId, payload) =>
    request(`/api/student/my-team/weekly-activities/${activityId}/progress`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  submitStudentWeeklyActivity: (activityId, formData) =>
    request(`/api/student/my-team/weekly-activities/${activityId}/submit`, {
      method: 'POST',
      body: formData,
      timeoutMs: 60000,
    }),
  getStudentActivityAttachmentPath: (attachmentId) =>
    `/api/student/my-team/weekly-activities/attachments/${attachmentId}`,
  getStudentTeamVisits: () => request('/api/student/my-team/visits'),
  getStudentTeamReviews: () => request('/api/student/my-team/reviews'),
  getStudentVisitPhotoPath: (visitId) => `/api/student/my-team/visits/${visitId}/photo`,
  verifyTeamMember: (registration_number, student_name = null, expected_group = null) =>
    request('/api/teams/verify-member', {
      method: 'POST',
      body: JSON.stringify({
        registration_number,
        student_name,
        expected_group,
      }),
    }),
  checkTeamContact: ({ registration_number = null, email = null, mobile_number = null }) =>
    request('/api/teams/check-contact', {
      method: 'POST',
      body: JSON.stringify({ registration_number, email, mobile_number }),
    }),
  submitTeam: (payload) =>
    request('/api/teams/submit', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getMyTeam: () => request('/api/teams/my-team'),

  // Admin
  getAdminStats: () => request('/api/admin/stats'),
  getAdminMonitoringOverview: () => request('/api/admin/monitoring-overview'),
  getAdminFacultyMonitoringAnalytics: (filters = {}) => {
    const params = new URLSearchParams()
    Object.entries(filters).forEach(([k, v]) => {
      if (v) params.set(k, v)
    })
    const qs = params.toString()
    return request(`/api/admin/faculty-monitoring-analytics${qs ? `?${qs}` : ''}`)
  },
  getAdminWeeklyActivityMonitoring: (filters = {}) => {
    const params = new URLSearchParams()
    Object.entries(filters).forEach(([k, v]) => {
      if (v !== '' && v !== null && v !== undefined) params.set(k, v)
    })
    const qs = params.toString()
    return request(`/api/admin/weekly-activity-monitoring${qs ? `?${qs}` : ''}`)
  },
  getAdminStudents: ({ search = '', section = '', status = '', page = null, page_size = 25 } = {}) => {
    const params = new URLSearchParams()
    if (search) params.set('search', search)
    if (section) params.set('section', section)
    if (status) params.set('status', status)
    if (page !== null && page !== undefined) {
      params.set('page', String(page))
      params.set('page_size', String(page_size))
    }
    const qs = params.toString()
    return request(`/api/admin/students${qs ? `?${qs}` : ''}`)
  },
  addAdminStudent: (payload) =>
    request('/api/admin/students', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  uploadStudentsFile: (file, { dry_run = false, replace_missing = false } = {}) => {
    const formData = new FormData()
    formData.append('file', file)
    const params = new URLSearchParams()
    if (dry_run) params.set('dry_run', 'true')
    if (replace_missing) params.set('replace_missing', 'true')
    const qs = params.toString()
    return request(`/api/admin/students/upload${qs ? `?${qs}` : ''}`, {
      method: 'POST',
      body: formData,
      timeoutMs: 120000,
    })
  },
  getStudentDataManagement: () => request('/api/admin/students/data-management'),
  previewLatestStudentExcel: ({ replace_missing = false } = {}) =>
    request(
      `/api/admin/students/data-dir/preview${replace_missing ? '?replace_missing=true' : ''}`,
      {
        method: 'POST',
        timeoutMs: 120000,
      }
    ),
  importLatestStudentExcel: ({ replace_missing = false } = {}) =>
    request(
      `/api/admin/students/data-dir/import${replace_missing ? '?replace_missing=true' : ''}`,
      {
        method: 'POST',
        timeoutMs: 120000,
      }
    ),
  downloadStudentsTemplate: () =>
    downloadFile('/api/admin/students/template', 'students_upload_template.xlsx'),
  getAdminTeams: ({ team_size = '', section = '', academic_year = '', search = '', page = null, page_size = 20 } = {}) => {
    const params = new URLSearchParams()
    if (team_size) params.set('team_size', String(team_size))
    if (section) params.set('section', section)
    if (academic_year) params.set('academic_year', academic_year)
    if (search) params.set('search', search)
    if (page !== null && page !== undefined) {
      params.set('page', String(page))
      params.set('page_size', String(page_size))
    }
    const qs = params.toString()
    return request(`/api/admin/teams${qs ? `?${qs}` : ''}`)
  },
  getAdminTeamDetails: (teamId) => request(`/api/admin/teams/${teamId}`),
  clearAdminTeam: (teamId) =>
    request(`/api/admin/teams/${teamId}/clear`, {
      method: 'POST',
    }),
  clearAllAdminTeams: () =>
    request('/api/admin/teams/clear-all', {
      method: 'POST',
      timeoutMs: 60000,
    }),
  testAdminResendEmail: (recipient_email = null) =>
    request('/api/admin/emails/test', {
      method: 'POST',
      body: JSON.stringify(recipient_email ? { recipient_email } : {}),
      timeoutMs: 60000,
    }),
  verifyAdminResendConfig: () =>
    request('/api/admin/emails/verify', {
      method: 'POST',
    }),
  previewBulkEmails: () => request('/api/admin/emails/preview-bulk'),
  pauseEmailQueue: () =>
    request('/api/admin/emails/pause', { method: 'POST' }),
  resumeEmailQueue: () =>
    request('/api/admin/emails/resume', { method: 'POST' }),
  getAdminEmailWebhooks: (limit = 50) =>
    request(`/api/admin/emails/webhooks?limit=${encodeURIComponent(limit)}`),
  getAdminEmailConfig: () => request('/api/admin/emails/config'),
  saveAdminEmailConfig: (payload) =>
    request('/api/admin/emails/config', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  previewEmailTemplate: (templateKey = 'FACULTY_REQUEST_RECEIVED') =>
    request(`/api/admin/emails/template-preview?template_key=${encodeURIComponent(templateKey)}`),
  getAdminEmails: ({
    status = '',
    notification_type = '',
    recipient_role = '',
    academic_year = '',
    team_size = '',
    team_id = '',
    search = '',
    page = 1,
    page_size = 25,
  } = {}) => {
    const params = new URLSearchParams()
    if (status) params.set('status', status)
    if (notification_type) params.set('notification_type', notification_type)
    if (recipient_role) params.set('recipient_role', recipient_role)
    if (academic_year) params.set('academic_year', academic_year)
    if (team_size) params.set('team_size', String(team_size))
    if (team_id) params.set('team_id', String(team_id))
    if (search) params.set('search', search)
    params.set('page', String(page))
    params.set('page_size', String(page_size))
    const qs = params.toString()
    return request(`/api/admin/emails${qs ? `?${qs}` : ''}`)
  },
  getAdminEmailDetail: (logId) => request(`/api/admin/emails/${logId}`),
  resendSingleEmail: (logId) =>
    request(`/api/admin/emails/${logId}/resend`, {
      method: 'POST',
      timeoutMs: 60000,
    }),
  sendTeamEmails: (teamId) =>
    request(`/api/admin/teams/${teamId}/emails/send`, {
      method: 'POST',
      timeoutMs: 120000,
    }),
  sendAllTeamEmails: (limitTeams = null) => {
    const qs = limitTeams ? `?limit_teams=${encodeURIComponent(limitTeams)}` : ''
    return request(`/api/admin/emails/send-all${qs}`, {
      method: 'POST',
      timeoutMs: 120000,
    })
  },
  retryTeamEmails: (teamId) =>
    request(`/api/admin/teams/${teamId}/emails/retry`, {
      method: 'POST',
      timeoutMs: 120000,
    }),
  retryFailedEmails: () =>
    request('/api/admin/emails/retry-failed', {
      method: 'POST',
      timeoutMs: 120000,
    }),
  previewRecoverFinalAcceptanceEmails: () =>
    request('/api/admin/emails/recover-final-acceptance/preview'),
  recoverFinalAcceptanceEmails: () =>
    request('/api/admin/emails/recover-final-acceptance', {
      method: 'POST',
      timeoutMs: 120000,
    }),
  reconcileEmailStatistics: () =>
    request('/api/admin/emails/reconcile', {
      method: 'POST',
    }),
  downloadExcelReport: (filename) =>
    downloadFile(`/api/admin/reports/${filename}`, filename),
  downloadAllReportsZip: () =>
    downloadFile('/api/admin/reports/all/zip', 'College_Team_Reports.zip'),
  getAdminServerStatus: () => request('/api/admin/server/status'),
  startAdminServer: () =>
    request('/api/admin/server/start', {
      method: 'POST',
      timeoutMs: 30000,
    }),
  stopAdminServer: () =>
    request('/api/admin/server/stop', {
      method: 'POST',
      timeoutMs: 30000,
    }),
  startTeamSelectionServer: () =>
    request('/api/admin/server/team-selection/start', {
      method: 'POST',
      timeoutMs: 30000,
    }),
  stopTeamSelectionServer: () =>
    request('/api/admin/server/team-selection/stop', {
      method: 'POST',
      timeoutMs: 30000,
    }),
  startFacultySelectionServer: () =>
    request('/api/admin/server/faculty-selection/start', {
      method: 'POST',
      timeoutMs: 30000,
    }),
  stopFacultySelectionServer: () =>
    request('/api/admin/server/faculty-selection/stop', {
      method: 'POST',
      timeoutMs: 30000,
    }),

  // Student Faculty Guide Selection
  getFacultyGuideStatus: () => request('/api/teams/faculty-guide'),
  selectFacultyGuide: (faculty_id, meeting_confirmed = false) =>
    request('/api/teams/faculty-guide', {
      method: 'POST',
      body: JSON.stringify({ faculty_id, meeting_confirmed }),
      timeoutMs: 30000,
    }),

  // Faculty Management & Team Allocation
  getFacultyOverview: () => request('/api/admin/faculty/overview'),
  getFaculties: ({
    search = '',
    status = '',
    has_teams = '',
    sort_by = 'serial',
    sort_dir = 'asc',
    page = null,
    page_size = 25,
  } = {}) => {
    const params = new URLSearchParams()
    if (search) params.set('search', search)
    if (status) params.set('status', status)
    if (has_teams) params.set('has_teams', has_teams)
    if (sort_by) params.set('sort_by', sort_by)
    if (sort_dir) params.set('sort_dir', sort_dir)
    if (page !== null && page !== undefined) {
      params.set('page', String(page))
      params.set('page_size', String(page_size))
    }
    const qs = params.toString()
    return request(`/api/admin/faculty${qs ? `?${qs}` : ''}`)
  },
  getFacultyDetails: (facultyId, teamSize = null) => {
    const qs = teamSize ? `?team_size=${teamSize}` : ''
    return request(`/api/admin/faculty/${facultyId}${qs}`)
  },
  createFaculty: (payload) =>
    request('/api/admin/faculty', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateFaculty: (facultyId, payload) =>
    request(`/api/admin/faculty/${facultyId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  updateFacultyTeamCounts: (facultyId, payload) =>
    request(`/api/admin/faculty/${facultyId}/team-counts`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  getAdminStudentAllocations: () =>
    request('/api/admin/faculty/student-allocations'),
  updateFacultyStudentAllocations: (facultyId, payload) =>
    request(`/api/admin/faculty/${facultyId}/student-allocations`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  resetFacultyTeamCounts: () =>
    request('/api/admin/faculty/reset-counts', {
      method: 'POST',
    }),
  deactivateFaculty: (facultyId, { safe_deactivate = true } = {}) =>
    request(
      `/api/admin/faculty/${facultyId}${safe_deactivate ? '?safe_deactivate=true' : ''}`,
      {
        method: 'DELETE',
      }
    ),
  importFacultyExcel: (file) => {
    const formData = new FormData()
    formData.append('file', file)
    return request('/api/admin/faculty/import-excel', {
      method: 'POST',
      body: formData,
      timeoutMs: 120000,
    })
  },
  importFacultySlotsExcel: (file) => {
    const formData = new FormData()
    formData.append('file', file)
    return request('/api/admin/faculty/import-slots-excel', {
      method: 'POST',
      body: formData,
      timeoutMs: 120000,
    })
  },
  getTeamAllocations: ({
    allocation_status = '',
    faculty_id = '',
    team_size = '',
    search = '',
    page = 1,
    page_size = 20,
  } = {}) => {
    const params = new URLSearchParams()
    if (allocation_status) params.set('allocation_status', allocation_status)
    if (faculty_id) params.set('faculty_id', String(faculty_id))
    if (team_size) params.set('team_size', String(team_size))
    if (search) params.set('search', search)
    params.set('page', String(page))
    params.set('page_size', String(page_size))
    return request(`/api/admin/faculty/allocations?${params.toString()}`)
  },
  assignTeamToFaculty: (payload) =>
    request('/api/admin/faculty/allocations', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  reassignTeamToFaculty: (teamId, payload) =>
    request(`/api/admin/faculty/allocations/${teamId}/reassign`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  unallocateTeamFromFaculty: (teamId, reason = '') => {
    const qs = reason ? `?reason=${encodeURIComponent(reason)}` : ''
    return request(`/api/admin/faculty/allocations/${teamId}${qs}`, {
      method: 'DELETE',
    })
  },
  getFacultyHistory: ({ team_id = '', limit = 100 } = {}) => {
    const params = new URLSearchParams()
    if (team_id) params.set('team_id', String(team_id))
    params.set('limit', String(limit))
    return request(`/api/admin/faculty/history?${params.toString()}`)
  },
  downloadFacultyReport: (
    reportKey,
    format = 'xlsx',
    {
      search = '',
      status = '',
      has_teams = '',
      sort_by = 'serial',
      sort_dir = 'asc',
      faculty_id = '',
    } = {}
  ) => {
    const params = new URLSearchParams()
    params.set('format', format)
    if (search) params.set('search', search)
    if (status) params.set('status', status)
    if (has_teams) params.set('has_teams', has_teams)
    if (sort_by) params.set('sort_by', sort_by)
    if (sort_dir) params.set('sort_dir', sort_dir)
    if (faculty_id) params.set('faculty_id', String(faculty_id))
    const ext = format === 'pdf' ? 'pdf' : 'xlsx'
    return downloadFile(
      `/api/admin/faculty/reports/${reportKey}?${params.toString()}`,
      `${reportKey}.${ext}`
    )
  },

  // Faculty Portal & Faculty Account Management
  importCompleteTeams: (file, dryRun = true) => {
    const formData = new FormData()
    formData.append('file', file)
    return request(`/api/admin/teams/import?dry_run=${dryRun ? 'true' : 'false'}`, {
      method: 'POST',
      body: formData,
      timeoutMs: 120000,
    })
  },
  getImportHistory: (limit = 25) =>
    request(`/api/admin/import-history?limit=${limit}`),
  batchImportStudents: ({ batch, nominalFile, dobFile, dryRun = true }) => {
    const formData = new FormData()
    formData.append('nominal_file', nominalFile)
    formData.append('dob_file', dobFile)
    const params = new URLSearchParams({
      batch,
      dry_run: dryRun ? 'true' : 'false',
    })
    return request(`/api/admin/students/batch-import?${params.toString()}`, {
      method: 'POST',
      body: formData,
      timeoutMs: 120000,
    })
  },
  facultyLogin: (username, password) =>
    request('/api/auth/faculty/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    }),
  facultyChangePassword: (currentPassword, newPassword, confirmPassword) =>
    request('/api/auth/faculty/change-password', {
      method: 'POST',
      body: JSON.stringify({
        current_password: currentPassword,
        new_password: newPassword,
        confirm_password: confirmPassword,
      }),
    }),
  getFacultyPortalMe: (options = {}) => request('/api/faculty/me', options),
  getFacultyPortalDashboard: (options = {}) => request('/api/faculty/dashboard', options),
  getFacultyMyTeams: (academicYear = '', options = {}) => {
    const q = academicYear ? `?academic_year=${encodeURIComponent(academicYear)}` : ''
    return request(`/api/faculty/my-teams${q}`, options)
  },
  approveFacultyTeam: (teamId) =>
    request(`/api/faculty/my-teams/${teamId}/approve`, {
      method: 'POST',
    }),
  finalAcceptFacultyTeams: (academicYear = '') => {
    const qs = academicYear
      ? `?academic_year=${encodeURIComponent(academicYear)}`
      : ''
    return request(`/api/faculty/my-teams/final-accept${qs}`, {
      method: 'POST',
    })
  },
  rejectFacultyTeam: (teamId, rejection_reason) =>
    request(`/api/faculty/my-teams/${teamId}/reject`, {
      method: 'POST',
      body: JSON.stringify({ rejection_reason }),
    }),
  verifyFacultyTeamMeeting: (teamId, payload) =>
    request(`/api/faculty/my-teams/${teamId}/meeting`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getFacultyTeamReviews: (teamId) => request(`/api/faculty/my-teams/${teamId}/reviews`),
  submitFacultyTeamReview: (teamId, payload) =>
    request(`/api/faculty/my-teams/${teamId}/reviews`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  approveFacultyTeamTitle: (teamId) =>
    request(`/api/faculty/my-teams/${teamId}/title/approve`, {
      method: 'POST',
    }),
  rejectFacultyTeamTitle: (teamId, rejection_reason, faculty_suggestions) =>
    request(`/api/faculty/my-teams/${teamId}/title/reject`, {
      method: 'POST',
      body: JSON.stringify({ rejection_reason, faculty_suggestions }),
    }),
  clearFacultyAssignedTeams: (confirm_text, reason = null) =>
    request('/api/faculty/my-teams/clear-all', {
      method: 'POST',
      body: JSON.stringify({ confirm_text, reason }),
    }),
  getFacultyWeeklyActivities: (academicYear = '', options = {}) => {
    const qs = academicYear ? `?academic_year=${encodeURIComponent(academicYear)}` : ''
    return request(`/api/faculty/weekly-activities${qs}`, options)
  },
  createFacultyWeeklyActivity: (payload) =>
    request('/api/faculty/weekly-activities', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  createFacultyWeeklyActivitiesBulk: (payload) =>
    request('/api/faculty/weekly-activities/bulk', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateFacultyWeeklyActivity: (activityId, payload) =>
    request(`/api/faculty/weekly-activities/${activityId}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  deleteFacultyWeeklyActivity: (activityId) =>
    request(`/api/faculty/weekly-activities/${activityId}`, {
      method: 'DELETE',
    }),
  reviewFacultyWeeklyActivity: (activityId, payload) =>
    request(`/api/faculty/weekly-activities/${activityId}/review`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getFacultyActivityAttachmentPath: (attachmentId) =>
    `/api/faculty/weekly-activities/attachments/${attachmentId}`,
  getFacultyVisits: (academicYear = '', options = {}) => {
    const qs = academicYear ? `?academic_year=${encodeURIComponent(academicYear)}` : ''
    return request(`/api/faculty/visits${qs}`, options)
  },
  uploadFacultyVisit: (formData) =>
    request('/api/faculty/visits', {
      method: 'POST',
      body: formData,
    }),
  getFacultyVisitPhotoPath: (visitId) => `/api/faculty/visits/${visitId}/photo`,
  getFacultyApprovalReport: (filters = {}, options = {}) => {
    const params = new URLSearchParams()
    if (filters.academic_year) params.set('academic_year', filters.academic_year)
    if (filters.faculty_id) params.set('faculty_id', String(filters.faculty_id))
    if (filters.team_size) params.set('team_size', String(filters.team_size))
    if (filters.approval_status) params.set('approval_status', filters.approval_status)
    if (filters.final_acceptance_status) params.set('final_acceptance_status', filters.final_acceptance_status)
    if (filters.search) params.set('search', filters.search)
    const qs = params.toString()
    return request(`/api/admin/reports/faculty-approvals${qs ? `?${qs}` : ''}`, options)
  },
  getFacultyApprovalReportDetail: (facultyId, filters = {}, options = {}) => {
    const params = new URLSearchParams()
    if (filters.academic_year) params.set('academic_year', filters.academic_year)
    if (filters.team_size) params.set('team_size', String(filters.team_size))
    if (filters.approval_status) params.set('approval_status', filters.approval_status)
    if (filters.final_acceptance_status) params.set('final_acceptance_status', filters.final_acceptance_status)
    if (filters.search) params.set('search', filters.search)
    if (filters.page) params.set('page', String(filters.page))
    if (filters.page_size) params.set('page_size', String(filters.page_size))
    const qs = params.toString()
    return request(`/api/admin/reports/faculty-approvals/${facultyId}${qs ? `?${qs}` : ''}`, options)
  },
  downloadFacultyApprovalReportExcel: (filters = {}) => {
    const params = new URLSearchParams()
    if (filters.academic_year) params.set('academic_year', filters.academic_year)
    if (filters.faculty_id) params.set('faculty_id', String(filters.faculty_id))
    if (filters.team_size) params.set('team_size', String(filters.team_size))
    if (filters.approval_status) params.set('approval_status', filters.approval_status)
    if (filters.final_acceptance_status) params.set('final_acceptance_status', filters.final_acceptance_status)
    if (filters.search) params.set('search', filters.search)
    const qs = params.toString()
    return downloadFile(
      `/api/admin/reports/faculty-approvals/export${qs ? `?${qs}` : ''}`,
      'Faculty_Approval_Report.xlsx'
    )
  },
  getFacultyTeamAllocationReport: (filters = {}, options = {}) => {
    const params = new URLSearchParams()
    if (filters.academic_year) params.set('academic_year', filters.academic_year)
    if (filters.faculty_id) params.set('faculty_id', String(filters.faculty_id))
    if (filters.search) params.set('search', filters.search)
    const qs = params.toString()
    return request(`/api/admin/reports/faculty-team-allocations${qs ? `?${qs}` : ''}`, options)
  },
  downloadFacultyTeamAllocationReport: (format = 'xlsx', filters = {}) => {
    const params = new URLSearchParams()
    params.set('format', format === 'pdf' ? 'pdf' : 'xlsx')
    if (filters.academic_year) params.set('academic_year', filters.academic_year)
    if (filters.faculty_id) params.set('faculty_id', String(filters.faculty_id))
    if (filters.search) params.set('search', filters.search)
    const ext = format === 'pdf' ? 'pdf' : 'xlsx'
    return downloadFile(
      `/api/admin/reports/faculty-team-allocations/export?${params.toString()}`,
      `Faculty_Wise_Team_Allocation_Report.${ext}`
    )
  },
  getFacultyApprovalCoverageTeams: (filters = {}, options = {}) => {
    const params = new URLSearchParams()
    if (filters.bucket) params.set('bucket', filters.bucket)
    if (filters.academic_year) params.set('academic_year', filters.academic_year)
    if (filters.search) params.set('search', filters.search)
    if (filters.page) params.set('page', String(filters.page))
    if (filters.page_size) params.set('page_size', String(filters.page_size))
    const qs = params.toString()
    return request(`/api/admin/reports/faculty-approvals/teams${qs ? `?${qs}` : ''}`, options)
  },
  getAdminTeamApprovals: ({
    faculty_id = '',
    academic_year = '',
    approval_status = '',
    team_number = '',
  } = {}) => {
    const params = new URLSearchParams()
    if (faculty_id) params.set('faculty_id', String(faculty_id))
    if (academic_year) params.set('academic_year', academic_year)
    if (approval_status) params.set('approval_status', approval_status)
    if (team_number) params.set('team_number', team_number)
    return request(`/api/admin/team-approvals?${params.toString()}`)
  },
  updateFacultyTeamEvaluation: (teamId, payload) =>
    request(`/api/faculty/teams/${teamId}/evaluation`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  getFacultyAccounts: () => request('/api/admin/faculty/accounts'),
  createFacultyAccount: (payload) =>
    request('/api/admin/faculty/accounts', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  provisionAllFacultyAccounts: () =>
    request('/api/admin/faculty/accounts/provision-all', {
      method: 'POST',
    }),
  resetFacultyAccountPassword: (accountId) =>
    request(`/api/admin/faculty/accounts/${accountId}/reset-password`, {
      method: 'POST',
    }),
  updateFacultyAccountEmail: (accountId, email) =>
    request(`/api/admin/faculty/accounts/${accountId}/email`, {
      method: 'PUT',
      body: JSON.stringify({ email }),
    }),
  updateFacultyAccountPassword: (accountId, newPassword = null) =>
    request(`/api/admin/faculty/accounts/${accountId}/password`, {
      method: 'PUT',
      body: JSON.stringify(newPassword ? { new_password: newPassword } : {}),
    }),
  getFacultyProfile: () => request('/api/faculty/profile'),
  toggleFacultyAccountStatus: (accountId, isActive) =>
    request(
      `/api/admin/faculty/accounts/${accountId}/status?is_active=${isActive ? 'true' : 'false'}`,
      {
        method: 'PATCH',
      }
    ),
  deleteFacultyAccount: (accountId) =>
    request(`/api/admin/faculty/accounts/${accountId}`, {
      method: 'DELETE',
    }),
}
