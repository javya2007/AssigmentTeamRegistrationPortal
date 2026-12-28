import { useEffect, useRef } from 'react'

/**
 * Reusable 60-second background auto-refresh hook.
 * - Pauses when browser tab is hidden and refreshes immediately on return.
 * - Prevents duplicate overlapping requests if a previous refresh is still in flight.
 * - Preserves component state, filters, pagination, and unsaved form drafts.
 */
export function useAutoRefresh(refreshFn, { intervalMs = 60000, enabled = true } = {}) {
  const fnRef = useRef(refreshFn)
  const inFlightRef = useRef(false)

  useEffect(() => {
    fnRef.current = refreshFn
  }, [refreshFn])

  useEffect(() => {
    if (!enabled) return undefined

    const run = async () => {
      if (typeof document !== 'undefined' && document.hidden) return
      if (inFlightRef.current) return
      inFlightRef.current = true
      try {
        await fnRef.current?.()
      } catch {
        // Silent background refresh; foreground errors remain handled by callers.
      } finally {
        inFlightRef.current = false
      }
    }

    const timer = setInterval(run, intervalMs)

    const handleVisibilityChange = () => {
      if (typeof document !== 'undefined' && !document.hidden) {
        run()
      }
    }

    if (typeof document !== 'undefined') {
      document.addEventListener('visibilitychange', handleVisibilityChange)
    }

    return () => {
      clearInterval(timer)
      if (typeof document !== 'undefined') {
        document.removeEventListener('visibilitychange', handleVisibilityChange)
      }
    }
  }, [intervalMs, enabled])
}
