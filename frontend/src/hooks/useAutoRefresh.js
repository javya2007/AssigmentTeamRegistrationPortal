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
  const errorStreakRef = useRef(0)

  useEffect(() => {
    fnRef.current = refreshFn
  }, [refreshFn])

  useEffect(() => {
    if (!enabled) return undefined

    let unmounted = false
    let timerId = null

    const scheduleNext = () => {
      if (unmounted) return
      const backoffFactor = Math.min(4, 2 ** errorStreakRef.current)
      const baseDelay = Math.min(60000, intervalMs * (errorStreakRef.current > 0 ? backoffFactor : 1))
      // Add +/- 15% jitter to prevent synchronized thundering-herd polling spikes
      const jitteredDelay = Math.round(baseDelay * (0.85 + Math.random() * 0.3))
      timerId = setTimeout(run, jitteredDelay)
    }

    const run = async () => {
      if (unmounted) return
      if (typeof document !== 'undefined' && document.hidden) {
        scheduleNext()
        return
      }
      if (inFlightRef.current) return
      inFlightRef.current = true
      const controller = new AbortController()
      abortRef.current = controller
      try {
        await fnRef.current?.({ signal: controller.signal })
        errorStreakRef.current = 0
      } catch {
        errorStreakRef.current = Math.min(4, errorStreakRef.current + 1)
      } finally {
        if (abortRef.current === controller) {
          abortRef.current = null
        }
        inFlightRef.current = false
        scheduleNext()
      }
    }

    scheduleNext()

    const handleVisibilityChange = () => {
      if (typeof document !== 'undefined' && !document.hidden) {
        errorStreakRef.current = 0
        if (timerId) clearTimeout(timerId)
        run()
      }
    }

    if (typeof document !== 'undefined') {
      document.addEventListener('visibilitychange', handleVisibilityChange)
    }

    return () => {
      unmounted = true
      if (timerId) clearTimeout(timerId)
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
