import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react'
import {
  api,
  clearAuthSession,
  getAuthToken,
  setAuthSession,
} from '../services/api'

const AuthContext = createContext(null)

const CACHED_USER_KEY = 'portal_cached_user'

const DEFAULT_PORTAL_STATUS = {
  portal_status: 'RUNNING',
  available: true,
  message: null,
}

function readCachedUserForToken(token) {
  if (!token) return null
  try {
    const raw = window.sessionStorage?.getItem(CACHED_USER_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw)
    if (!parsed || !parsed.role || !parsed.identifier) return null
    const parts = token.split('.')
    if (parts.length !== 3) return null
    const payload = JSON.parse(
      atob(parts[1].replace(/-/g, '+').replace(/_/g, '/'))
    )
    if (
      payload?.role === parsed.role &&
      payload?.sub &&
      String(payload.sub).toLowerCase() === String(parsed.identifier).toLowerCase()
    ) {
      return parsed
    }
    return null
  } catch {
    return null
  }
}

function writeCachedUser(userObj) {
  try {
    if (!userObj) {
      window.sessionStorage?.removeItem(CACHED_USER_KEY)
      return
    }
    window.sessionStorage?.setItem(
      CACHED_USER_KEY,
      JSON.stringify({
        role: userObj.role,
        user_id: userObj.user_id,
        identifier: userObj.identifier,
        name: userObj.name,
        has_submitted_team: Boolean(userObj.has_submitted_team),
        is_team_leader: Boolean(userObj.is_team_leader),
        must_change_password: Boolean(userObj.must_change_password),
      })
    )
  } catch {
    // ignore storage errors
  }
}

function clearAllTeamDrafts() {
  try {
    for (const store of [window.sessionStorage, window.localStorage]) {
      if (!store) continue
      const keysToRemove = []
      for (let i = 0; i < store.length; i += 1) {
        const k = store.key(i)
        if (k && k.startsWith('college_team_draft_')) {
          keysToRemove.push(k)
        }
      }
      keysToRemove.forEach((k) => store.removeItem(k))
    }
  } catch {
    // ignore storage errors
  }
}

export function AuthProvider({ children }) {
  const initialUser = useMemo(() => readCachedUserForToken(getAuthToken()), [])
  const [user, setUser] = useState(initialUser)
  const [loading, setLoading] = useState(() => Boolean(getAuthToken()) && !initialUser)
  const [authError, setAuthError] = useState('')
  const [portalStatus, setPortalStatus] = useState(DEFAULT_PORTAL_STATUS)
  const lastStatusCheckRef = useRef(0)

  const checkPortalStatus = useCallback(async (force = false) => {
    const now = Date.now()
    if (!force && lastStatusCheckRef.current > 0 && now - lastStatusCheckRef.current < 5000) {
      return null
    }
    try {
      const statusRes = await api.getPortalStatus()
      lastStatusCheckRef.current = Date.now()
      setPortalStatus(statusRes)
      return statusRes
    } catch {
      return null
    }
  }, [])

  const refreshSession = useCallback(async () => {
    const token = getAuthToken()
    if (!token) {
      writeCachedUser(null)
      setUser(null)
      setAuthError('')
      setLoading(false)
      void checkPortalStatus()
      return null
    }
    try {
      const [me] = await Promise.all([
        api.getMe(),
        checkPortalStatus(),
      ])
      writeCachedUser(me)
      setUser(me)
      setAuthError('')
      return me
    } catch (err) {
      if (err?.status === 401 || err?.status === 403) {
        clearAuthSession()
        writeCachedUser(null)
        setUser(null)
        setAuthError('')
      } else if (
        err?.status === 503 &&
        err?.message?.includes('Student Portal is currently unavailable')
      ) {
        setPortalStatus({
          portal_status: 'STOPPED',
          available: false,
          message: err.message,
        })
        setAuthError('')
      } else {
        setAuthError(err?.message || 'Unable to verify session with server.')
      }
      return null
    } finally {
      setLoading(false)
    }
  }, [checkPortalStatus])

  useEffect(() => {
    refreshSession()
  }, [refreshSession])

  useEffect(() => {
    const handleUnauthorized = () => {
      clearAuthSession()
      writeCachedUser(null)
      setUser(null)
    }
    const handleMaintenance = (evt) => {
      setPortalStatus({
        portal_status: 'STOPPED',
        available: false,
        message:
          evt?.detail ||
          'The Student Portal is currently unavailable. Please contact the administrator or try again later.',
      })
    }
    window.addEventListener('portal:unauthorized', handleUnauthorized)
    window.addEventListener('portal:maintenance', handleMaintenance)
    return () => {
      window.removeEventListener('portal:unauthorized', handleUnauthorized)
      window.removeEventListener('portal:maintenance', handleMaintenance)
    }
  }, [])

  const loginStudent = useCallback(async (registrationNumber, password) => {
    clearAuthSession()
    clearAllTeamDrafts()
    const res = await api.studentLogin(registrationNumber, password)
    if (res.access_token) {
      setAuthSession(res.access_token, 'student')
    }
    writeCachedUser(res.user)
    setUser(res.user)
    setPortalStatus(DEFAULT_PORTAL_STATUS)
    return res.user
  }, [])

  const loginAdmin = useCallback(async (username, password) => {
    clearAuthSession()
    const res = await api.adminLogin(username, password)
    if (res.access_token) {
      setAuthSession(res.access_token, 'admin')
    }
    writeCachedUser(res.user)
    setUser(res.user)
    return res.user
  }, [])

  const loginFaculty = useCallback(async (username, password) => {
    clearAuthSession()
    const res = await api.facultyLogin(username, password)
    if (res.access_token) {
      setAuthSession(res.access_token, 'faculty')
    }
    writeCachedUser(res.user)
    setUser(res.user)
    return res.user
  }, [])

  const changeFacultyPassword = useCallback(
    async (currentPassword, newPassword, confirmPassword) => {
      const updatedUser = await api.facultyChangePassword(
        currentPassword,
        newPassword,
        confirmPassword
      )
      writeCachedUser(updatedUser)
      setUser(updatedUser)
      return updatedUser
    },
    []
  )

  const logout = useCallback(async () => {
    try {
      await api.logout()
    } finally {
      clearAuthSession()
      writeCachedUser(null)
      clearAllTeamDrafts()
      setUser(null)
    }
  }, [])

  const value = useMemo(
    () => ({
      user,
      loading,
      authError,
      portalStatus,
      checkPortalStatus,
      refreshSession,
      loginStudent,
      loginAdmin,
      loginFaculty,
      changeFacultyPassword,
      logout,
    }),
    [
      user,
      loading,
      authError,
      portalStatus,
      checkPortalStatus,
      refreshSession,
      loginStudent,
      loginAdmin,
      loginFaculty,
      changeFacultyPassword,
      logout,
    ]
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) {
    throw new Error('useAuth must be used inside AuthProvider')
  }
  return ctx
}
