import { useEffect, useState } from 'react'
import { buildApiUrl } from '../config/api'
import { getAuthToken } from '../services/api'

export default function AuthorizedImage({ path, alt = 'Visit photograph', className = '' }) {
  const [src, setSrc] = useState('')
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    let active = true
    let objectUrl = ''
    setFailed(false)

    const token = getAuthToken()
    const headers = {}
    if (token) {
      headers.Authorization = `Bearer ${token}`
    }

    fetch(buildApiUrl(path), {
      method: 'GET',
      headers,
      credentials: 'include',
    })
      .then((res) => {
        if (!res.ok) throw new Error('Unable to load image')
        return res.blob()
      })
      .then((blob) => {
        if (!active) return
        objectUrl = URL.createObjectURL(blob)
        setSrc(objectUrl)
      })
      .catch(() => {
        if (active) setFailed(true)
      })

    return () => {
      active = false
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [path])

  if (failed) {
    return (
      <div className="rounded-xl border border-slate-200 bg-slate-100 p-4 text-center text-xs text-slate-500">
        Unable to load photograph.
      </div>
    )
  }

  if (!src) {
    return <div className="h-40 w-full animate-pulse rounded-xl bg-slate-200" />
  }

  return <img src={src} alt={alt} loading="lazy" decoding="async" className={className} />
}
