import { useEffect, useRef } from 'react'

/**
 * Reusable 10-second background auto-refresh hook.
 * - Pauses when browser tab is hidden and refreshes immediately on return.
 * - Prevents duplicate overlapping requests if a previous refresh is still in flight.
 * - Cancels in-flight requests via AbortController when the component unmounts.
 * - Preserves component state, filters, pagination, and unsaved form drafts.
 */
export function useAutoRefresh(refreshFn, { intervalMs = 10000, enabled = true } = {}) {
  const fnRef = useRef(refreshFn)
  const inFlightRef = useRef(false)
  const abortRef = useRef(null)

  useEffect(() => {
    fnRef.current = refreshFn
  }, [refreshFn])

  useEffect(() => {
    if (!enabled) return undefined

    let unmounted = false

    const run = async () => {
      if (unmounted) return
      if (typeof document !== 'undefined' && document.hidden) return
      if (inFlightRef.current) return
      inFlightRef.current = true
      const controller = new AbortController()
      abortRef.current = controller
      try {
        await fnRef.current?.({ signal: controller.signal })
      } catch {
        // Silent background refresh; foreground errors remain handled by callers.
      } finally {
        if (abortRef.current === controller) {
          abortRef.current = null
        }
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
      unmounted = true
      clearInterval(timer)
      if (abortRef.current) {
        abortRef.current.abort()
        abortRef.current = null
      }
      if (typeof document !== 'undefined') {
        document.removeEventListener('visibilitychange', handleVisibilityChange)
      }
    }
  }, [intervalMs, enabled])
}
