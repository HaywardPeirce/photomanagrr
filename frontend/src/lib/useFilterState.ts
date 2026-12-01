import { useCallback, useMemo } from 'react'
import { useSearchParams } from 'react-router-dom'

export interface LibraryFilters {
  q: string
  from: string
  to: string
  format: string
  person: string
  /** '1': only photos with all of `person`, not any of them. */
  together: string
  tag: string
  location: string
  sort: string
}

const FIELD_KEYS: (keyof LibraryFilters)[] = [
  'q',
  'from',
  'to',
  'format',
  'person',
  'together',
  'tag',
  'location',
  'sort',
]

export function useFilterState() {
  const [searchParams, setSearchParams] = useSearchParams()

  const filters = useMemo<LibraryFilters>(
    () => ({
      q: searchParams.get('q') ?? '',
      from: searchParams.get('from') ?? '',
      to: searchParams.get('to') ?? '',
      format: searchParams.get('format') ?? '',
      person: searchParams.get('person') ?? '',
      together: searchParams.get('together') ?? '',
      tag: searchParams.get('tag') ?? '',
      location: searchParams.get('location') ?? '',
      sort: searchParams.get('sort') ?? '',
    }),
    [searchParams],
  )

  const setFilter = useCallback(
    (key: keyof LibraryFilters, value: string) => {
      setSearchParams(
        (prev) => {
          const next = new URLSearchParams(prev)
          if (value) next.set(key, value)
          else next.delete(key)
          // "Together" only means something with two or more people picked;
          // dropping it then keeps it from coming back on by itself later.
          if (key === 'person' && value.split(',').filter(Boolean).length < 2) {
            next.delete('together')
          }
          return next
        },
        { replace: true },
      )
    },
    [setSearchParams],
  )

  const clearFilter = useCallback((key: keyof LibraryFilters) => setFilter(key, ''), [setFilter])

  const clearAll = useCallback(() => {
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev)
        for (const key of FIELD_KEYS) next.delete(key)
        return next
      },
      { replace: true },
    )
  }, [setSearchParams])

  return { filters, setFilter, clearFilter, clearAll }
}
