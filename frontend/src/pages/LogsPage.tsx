import { useEffect, useState } from 'react'
import { Navigate, NavLink, useParams, useSearchParams } from 'react-router-dom'
import { useInfiniteQuery } from '@tanstack/react-query'
import { X } from 'lucide-react'
import { listActivity, type ActivityFilters } from '../api/client'
import { ActivityList } from '../components/ActivityList'
import { useActivityRegistry } from '../lib/useActivityRegistry'
import { AppLogsView } from '../components/AppLogsView'

const POLL_MS = 5000
const PAGE_SIZE = 100

const selectClass =
  'min-w-0 rounded-lg border border-gray-300 px-3 py-2 text-sm dark:border-gray-700 dark:bg-gray-900'

/** /logs is the activity log; /logs/app is the raw recent server log. */
export function LogsPage() {
  const { view } = useParams()
  if (view !== undefined && view !== 'app') return <Navigate to="/logs" replace />

  return (
    <div className="flex h-full flex-col">
      <div className="flex shrink-0 items-center gap-1 border-b border-gray-200 px-4 py-3 dark:border-gray-800">
        <h1 className="mr-3 text-lg font-semibold text-gray-900 dark:text-gray-100">Logs</h1>
        {[
          { to: '/logs', label: 'Activity', end: true },
          { to: '/logs/app', label: 'App logs', end: false },
        ].map((tab) => (
          <NavLink
            key={tab.to}
            to={tab.to}
            end={tab.end}
            className={({ isActive }) =>
              `rounded-lg px-3 py-1.5 text-sm font-medium ${
                isActive
                  ? 'bg-blue-50 text-blue-700 dark:bg-blue-950 dark:text-blue-300'
                  : 'text-gray-600 hover:bg-gray-100 dark:text-gray-300 dark:hover:bg-gray-800'
              }`
            }
          >
            {tab.label}
          </NavLink>
        ))}
      </div>
      <div className="min-h-0 flex-1 overflow-auto p-4 md:p-5">
        {view === 'app' ? <AppLogsView /> : <ActivityView />}
      </div>
    </div>
  )
}

// URL param -> API param. The URL is the source of truth for every filter.
const FILTER_PARAMS = {
  level: 'level',
  category: 'category',
  action: 'action',
  stage: 'stage',
  outcome: 'outcome',
  q: 'q',
  runId: 'run_id',
  entityType: 'entity_type',
  entityId: 'entity_id',
} as const

function ActivityView() {
  const [searchParams, setSearchParams] = useSearchParams()
  const { data: registry } = useActivityRegistry()

  const filters: ActivityFilters = {}
  for (const [param, apiName] of Object.entries(FILTER_PARAMS)) {
    const value = searchParams.get(param)
    if (value) filters[apiName] = value
  }

  function setParam(key: string, value: string) {
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev)
        if (value) next.set(key, value)
        else next.delete(key)
        // An action belongs to one category; drop it if it no longer fits.
        if (key === 'category' && registry) {
          const action = next.get('action')
          if (action && registry.actions[action]?.category !== value && value) next.delete('action')
        }
        return next
      },
      { replace: true },
    )
  }

  // The search box is debounced into the URL so Back doesn't replay keystrokes.
  const urlQuery = searchParams.get('q') ?? ''
  const [queryDraft, setQueryDraft] = useState(urlQuery)
  useEffect(() => setQueryDraft(urlQuery), [urlQuery])
  useEffect(() => {
    if (queryDraft === urlQuery) return
    const id = setTimeout(() => setParam('q', queryDraft.trim()), 300)
    return () => clearTimeout(id)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [queryDraft])

  const { data, isLoading, fetchNextPage, hasNextPage, isFetchingNextPage } = useInfiniteQuery({
    queryKey: ['activity', 'list', filters],
    queryFn: ({ pageParam }) => listActivity({ ...filters, before_id: pageParam, limit: PAGE_SIZE }),
    initialPageParam: undefined as number | undefined,
    getNextPageParam: (last) => last.next_before_id ?? undefined,
    refetchInterval: POLL_MS,
  })
  const entries = data?.pages.flatMap((page) => page.items) ?? []

  const category = searchParams.get('category') ?? ''
  const actions = Object.entries(registry?.actions ?? {}).filter(
    ([, info]) => !category || info.category === category,
  )
  const chips = [
    searchParams.get('runId') && { key: 'runId', label: `Run #${searchParams.get('runId')}` },
    searchParams.get('entityType') &&
      searchParams.get('entityId') && {
        key: 'entity',
        label: `${searchParams.get('entityType')} #${searchParams.get('entityId')}`,
      },
  ].filter(Boolean) as { key: string; label: string }[]

  return (
    <div className="mx-auto max-w-4xl">
      <div className="mb-3 grid grid-cols-2 gap-2 sm:flex sm:flex-wrap">
        <input
          type="search"
          value={queryDraft}
          onChange={(e) => setQueryDraft(e.target.value)}
          placeholder="Search messages"
          aria-label="Search messages"
          className={`${selectClass} col-span-2 sm:w-56`}
        />
        <select
          aria-label="Minimum level"
          value={searchParams.get('level') ?? ''}
          onChange={(e) => setParam('level', e.target.value)}
          className={selectClass}
        >
          <option value="">all levels</option>
          <option value="warn">warnings and errors</option>
          <option value="error">errors only</option>
        </select>
        <select
          aria-label="Category"
          value={category}
          onChange={(e) => setParam('category', e.target.value)}
          className={selectClass}
        >
          <option value="">all categories</option>
          {registry?.categories.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>
        <select
          aria-label="Action"
          value={searchParams.get('action') ?? ''}
          onChange={(e) => setParam('action', e.target.value)}
          className={selectClass}
        >
          <option value="">all actions</option>
          {actions.map(([key, info]) => (
            <option key={key} value={key}>
              {info.label}
            </option>
          ))}
        </select>
        <select
          aria-label="Import stage"
          value={searchParams.get('stage') ?? ''}
          onChange={(e) => setParam('stage', e.target.value)}
          className={selectClass}
        >
          <option value="">all import stages</option>
          {registry?.stages.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
        <select
          aria-label="Import outcome"
          value={searchParams.get('outcome') ?? ''}
          onChange={(e) => setParam('outcome', e.target.value)}
          className={selectClass}
        >
          <option value="">all outcomes</option>
          {registry?.outcomes.map((o) => (
            <option key={o} value={o}>
              {o}
            </option>
          ))}
        </select>
      </div>

      {chips.length > 0 && (
        <div className="mb-3 flex flex-wrap gap-2">
          {chips.map((chip) => (
            <button
              key={chip.key}
              type="button"
              onClick={() =>
                setSearchParams(
                  (prev) => {
                    const next = new URLSearchParams(prev)
                    if (chip.key === 'entity') {
                      next.delete('entityType')
                      next.delete('entityId')
                    } else next.delete(chip.key)
                    return next
                  },
                  { replace: true },
                )
              }
              className="flex items-center gap-1.5 rounded-full bg-blue-50 px-3 py-1 text-xs font-medium text-blue-700 hover:bg-blue-100 dark:bg-blue-950 dark:text-blue-300"
            >
              {chip.label}
              <X className="h-3 w-3" strokeWidth={2.5} />
            </button>
          ))}
        </div>
      )}

      {isLoading && <p className="text-sm text-gray-400">Loading…</p>}
      {!isLoading && entries.length === 0 && (
        <p className="text-sm text-gray-400">No activity matches these filters.</p>
      )}
      {entries.length > 0 && <ActivityList entries={entries} />}
      {hasNextPage && (
        <button
          type="button"
          onClick={() => fetchNextPage()}
          disabled={isFetchingNextPage}
          className="mt-3 w-full rounded-lg border border-gray-300 px-3.5 py-2 text-sm font-medium hover:bg-gray-50 disabled:opacity-50 dark:border-gray-700 dark:hover:bg-gray-800"
        >
          {isFetchingNextPage ? 'Loading…' : 'Show older'}
        </button>
      )}
    </div>
  )
}
