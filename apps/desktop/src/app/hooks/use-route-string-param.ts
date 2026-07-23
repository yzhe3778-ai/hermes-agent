import { useCallback, useMemo } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'

// Read/write an optional free-form URL search param (e.g. ?job=abc).
export function useRouteStringParam(key: string): [string | null, (next: string | null) => void] {
  const { hash, pathname, search } = useLocation()
  const navigate = useNavigate()

  const value = useMemo(() => {
    const raw = new URLSearchParams(search).get(key)
    const trimmed = raw?.trim()
    return trimmed ? trimmed : null
  }, [key, search])

  const setValue = useCallback(
    (next: string | null) => {
      const params = new URLSearchParams(search)
      const trimmed = next?.trim() || ''

      if (!trimmed) {
        params.delete(key)
      } else {
        params.set(key, trimmed)
      }

      const qs = params.toString()
      navigate({ hash, pathname, search: qs ? `?${qs}` : '' }, { replace: true })
    },
    [hash, key, navigate, pathname, search]
  )

  return [value, setValue]
}
