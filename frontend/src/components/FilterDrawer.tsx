import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Search, SlidersHorizontal, X } from 'lucide-react'
import { listPeople } from '../api/client'
import type { LibraryFilters } from '../lib/useFilterState'

interface FilterDrawerProps {
  filters: LibraryFilters
  onChange: (key: keyof LibraryFilters, value: string) => void
  onClear: (key: keyof LibraryFilters) => void
  onClearAll: () => void
}

const FIELD_LABELS: Record<keyof LibraryFilters, string> = {
  q: 'Search',
  from: 'From',
  to: 'To',
  format: 'Format',
  person: 'People',
  together: 'Together',
  tag: 'Tag',
  location: 'Location',
  sort: 'Sort',
}

export function FilterDrawer({ filters, onChange, onClear, onClearAll }: FilterDrawerProps) {
  const [open, setOpen] = useState(false)
  const { data: people } = useQuery({ queryKey: ['people'], queryFn: listPeople })

  const selectedPersonIds = filters.person ? filters.person.split(',').filter(Boolean) : []

  function togglePerson(id: string) {
    const next = selectedPersonIds.includes(id)
      ? selectedPersonIds.filter((p) => p !== id)
      : [...selectedPersonIds, id]
    onChange('person', next.join(','))
  }

  // 'sort' is a display preference, not a filter that excludes photos -- it
  // doesn't belong in the removable active-filter chip row alongside q.
  // 'together' is shown as part of the People chip.
  const activeEntries = (Object.entries(filters) as [keyof LibraryFilters, string][]).filter(
    ([key, value]) => key !== 'q' && key !== 'sort' && key !== 'together' && value,
  )
  const together = filters.together === '1' && selectedPersonIds.length > 1

  function chipLabel(key: keyof LibraryFilters, value: string): string {
    if (key === 'person') {
      const names = value
        .split(',')
        .filter(Boolean)
        .map((id) => people?.find((p) => String(p.id) === id)?.name ?? id)
      return together ? `${names.join(' & ')} together` : names.join(', ')
    }
    return value
  }

  return (
    <div className="shrink-0 border-b border-gray-200 px-4 py-3 dark:border-gray-800">
      <div className="flex items-center gap-2">
        <div className="relative min-w-0 flex-1">
          <Search
            className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-gray-400"
            strokeWidth={2}
          />
          <input
            type="search"
            placeholder="Search photos…"
            value={filters.q}
            onChange={(e) => onChange('q', e.target.value)}
            className="w-full rounded-lg border border-gray-300 py-2 pl-9 pr-3 text-sm dark:border-gray-700 dark:bg-gray-900"
          />
        </div>
        <select
          value={filters.sort}
          onChange={(e) => onChange('sort', e.target.value)}
          className="shrink-0 rounded-lg border border-gray-300 px-2.5 py-2 text-sm dark:border-gray-700 dark:bg-gray-900"
          aria-label="Sort"
        >
          <option value="">Newest first</option>
          <option value="date_asc">Oldest first</option>
        </select>
        <button
          type="button"
          onClick={() => setOpen((o) => !o)}
          className="flex shrink-0 items-center gap-1.5 rounded-lg border border-gray-300 px-3.5 py-2 text-sm font-medium hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800"
        >
          <SlidersHorizontal className="h-4 w-4" strokeWidth={2} />
          Filters
        </button>
      </div>

      {open && (
        <div className="mt-3 grid grid-cols-2 gap-4 rounded-xl border border-gray-200 p-4 sm:grid-cols-3 dark:border-gray-800">
          <label className="text-xs">
            <span className="mb-1.5 block font-medium uppercase tracking-wide text-gray-500">From</span>
            <input
              type="date"
              value={filters.from}
              onChange={(e) => onChange('from', e.target.value)}
              className="w-full rounded-lg border border-gray-300 px-2.5 py-1.5 text-sm dark:border-gray-700 dark:bg-gray-900"
            />
          </label>
          <label className="text-xs">
            <span className="mb-1.5 block font-medium uppercase tracking-wide text-gray-500">To</span>
            <input
              type="date"
              value={filters.to}
              onChange={(e) => onChange('to', e.target.value)}
              className="w-full rounded-lg border border-gray-300 px-2.5 py-1.5 text-sm dark:border-gray-700 dark:bg-gray-900"
            />
          </label>
          <label className="text-xs">
            <span className="mb-1.5 block font-medium uppercase tracking-wide text-gray-500">
              Format
            </span>
            <input
              type="text"
              placeholder="JPG, TIFF…"
              value={filters.format}
              onChange={(e) => onChange('format', e.target.value)}
              className="w-full rounded-lg border border-gray-300 px-2.5 py-1.5 text-sm dark:border-gray-700 dark:bg-gray-900"
            />
          </label>
          <label className="text-xs">
            <span className="mb-1.5 block font-medium uppercase tracking-wide text-gray-500">
              Location
            </span>
            <input
              type="text"
              placeholder="City or country…"
              value={filters.location}
              onChange={(e) => onChange('location', e.target.value)}
              className="w-full rounded-lg border border-gray-300 px-2.5 py-1.5 text-sm dark:border-gray-700 dark:bg-gray-900"
            />
          </label>
          <label className="text-xs">
            <span className="mb-1.5 block font-medium uppercase tracking-wide text-gray-500">Tag</span>
            <input
              type="text"
              value={filters.tag}
              onChange={(e) => onChange('tag', e.target.value)}
              className="w-full rounded-lg border border-gray-300 px-2.5 py-1.5 text-sm dark:border-gray-700 dark:bg-gray-900"
            />
          </label>
          <div className="text-xs">
            <span className="mb-1.5 block font-medium uppercase tracking-wide text-gray-500">
              People
            </span>
            <div className="max-h-28 space-y-0.5 overflow-auto rounded-lg border border-gray-300 p-2 dark:border-gray-700">
              {(people ?? []).length === 0 && <p className="px-1 py-0.5 text-gray-400">None yet.</p>}
              {(people ?? []).map((person) => (
                <label key={person.id} className="flex items-center gap-1.5 px-1 py-0.5">
                  <input
                    type="checkbox"
                    checked={selectedPersonIds.includes(String(person.id))}
                    onChange={() => togglePerson(String(person.id))}
                  />
                  {person.name}
                </label>
              ))}
            </div>
            {selectedPersonIds.length > 1 && (
              <label className="mt-1.5 flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={together}
                  onChange={(e) => onChange('together', e.target.checked ? '1' : '')}
                />
                Only photos with all of them
              </label>
            )}
          </div>
        </div>
      )}

      {(activeEntries.length > 0 || filters.q) && (
        <div className="mt-3 flex flex-wrap gap-1.5">
          {filters.q && (
            <button
              type="button"
              onClick={() => onClear('q')}
              className="flex items-center gap-1 rounded-full bg-blue-50 py-1 pl-2.5 pr-1.5 text-xs font-medium text-blue-700 hover:bg-blue-100 dark:bg-blue-950 dark:text-blue-300"
            >
              {FIELD_LABELS.q}: {filters.q}
              <X className="h-3 w-3" strokeWidth={2.5} />
            </button>
          )}
          {activeEntries.map(([key, value]) => (
            <button
              key={key}
              type="button"
              onClick={() => onClear(key)}
              className="flex items-center gap-1 rounded-full bg-blue-50 py-1 pl-2.5 pr-1.5 text-xs font-medium text-blue-700 hover:bg-blue-100 dark:bg-blue-950 dark:text-blue-300"
            >
              {FIELD_LABELS[key]}: {chipLabel(key, value)}
              <X className="h-3 w-3" strokeWidth={2.5} />
            </button>
          ))}
          <button
            type="button"
            onClick={onClearAll}
            className="rounded-full px-2.5 py-1 text-xs font-medium text-gray-500 hover:bg-gray-100 dark:hover:bg-gray-800"
          >
            Clear all
          </button>
        </div>
      )}
    </div>
  )
}
