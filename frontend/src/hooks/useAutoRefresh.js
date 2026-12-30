import { useEffect, useRef } from 'react'

const NON_RETRYABLE_STATUSES = new Set([400, 401, 403, 404, 409, 422])

/**
 * Reusable background auto-refresh hook.
 * - Pauses when browser tab is hidden and refreshes on return (unless stopped permanently).
 * - Prevents duplicate overlapping requests if a previous refresh is still in flight.
 * - Cancels in-flight requests via AbortController when the component unmounts.
 * - Applies controlled exponential backoff and stops after maxRetries or non-retryable 4xx errors.
 * - Preserves component state, filters, pagination, and unsaved form drafts.
 */
export function useAutoRefresh(
  refreshFn,
  { intervalMs = 30000, enabled = true, maxRetries = 3 } = {}
) {
  const fnRef = useRef(refreshFn)
  const inFlightRef = useRef(false)
  const abortRef = useRef(null)
  const errorStreakRef = useRef(0)
  const haltedRef = useRef(false)

  useEffect(() => {
    fnRef.current = refreshFn
  }, [refreshFn])

  useEffect(() => {
    if (!enabled) return undefined

    let unmounted = false
    let timerId = null
    haltedRef.current = false
    errorStreakRef.current = 0

    const scheduleNext = () => {
      if (unmounted || haltedRef.current) return
      const backoffFactor = Math.min(4, 2 ** errorStreakRef.current)
      const baseDelay = Math.min(
        120000,
        intervalMs * (errorStreakRef.current > 0 ? backoffFactor : 1)
      )
      // Add +/- 15% jitter to prevent synchronized thundering-herd polling spikes
      const jitteredDelay = Math.round(baseDelay * (0.85 + Math.random() * 0.3))
      timerId = setTimeout(run, jitteredDelay)
    }

    const run = async () => {
      if (unmounted || haltedRef.current) return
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
      } catch (err) {
        if (controller.signal.aborted || unmounted) return
        const status = err?.status
        if (
          err?.nonRetryable === true ||
          (typeof status === 'number' && NON_RETRYABLE_STATUSES.has(status))
        ) {
          haltedRef.current = true
          return
        }
        errorStreakRef.current += 1
        if (maxRetries > 0 && errorStreakRef.current >= maxRetries) {
          haltedRef.current = true
          return
        }
      } finally {
        if (abortRef.current === controller) {
          abortRef.current = null
        }
        inFlightRef.current = false
        if (!haltedRef.current) {
          scheduleNext()
        }
      }
    }

    scheduleNext()

    const handleVisibilityChange = () => {
      if (
        typeof document !== 'undefined' &&
        !document.hidden &&
        !haltedRef.current &&
        !inFlightRef.current
      ) {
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
  }, [intervalMs, enabled, maxRetries])
}
