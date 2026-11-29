import { useMemo } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { listRecentLogs, type LogEntry } from '../api/client'

const LEVELS = ['debug', 'info', 'warning', 'error'] as const
const POLL_MS = 5000

const LEVEL_STYLES: Record<string, string> = {
  fatal: 'text-red-700 dark:text-red-300',
  error: 'text-red-600 dark:text-red-400',
  warning: 'text-amber-600 dark:text-amber-400',
  info: 'text-gray-600 dark:text-gray-300',
  debug: 'text-gray-400',
}

// Shown in their own columns, or as the collapsible traceback.
const BASE_FIELDS = new Set(['seq', 'timestamp', 'level', 'module', 'event', 'exception'])

const selectClass =
  'rounded-lg border border-gray-300 px-3 py-2 text-sm dark:border-gray-700 dark:bg-gray-900'

/** Raw view of the backend's in-memory buffer of recent stdout log lines.
 *  Filters live in the URL so a filtered view can be refreshed or linked. */
export function AppLogsView() {
  const [searchParams, setSearchParams] = useSearchParams()
  const level = searchParams.get('level') ?? 'info'
  const module = searchParams.get('module') ?? ''

  const { data: logs, isLoading } = useQuery({
    queryKey: ['recent-logs', level],
    queryFn: () => listRecentLogs({ level, limit: 2000 }),
    refetchInterval: POLL_MS,
  })

  // Filtered client-side so the module list always covers every module in
  // the buffer, not just the selected one.
  const modules = useMemo(
    () => [...new Set((logs ?? []).map((e) => e.module).filter(Boolean))].sort(),
    [logs],
  )
  const visible = module ? (logs ?? []).filter((e) => e.module === module) : (logs ?? [])

  function setFilter(key: string, value: string, defaultValue: string) {
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev)
        if (value === defaultValue) next.delete(key)
        else next.set(key, value)
        return next
      },
      { replace: true },
    )
  }

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-gray-900 dark:text-gray-100">App logs</h2>
          <p className="text-sm text-gray-500 dark:text-gray-400">
            The last 2,000 lines the server wrote to its log, newest first. Cleared on restart.
          </p>
        </div>
        <div className="flex gap-2">
          <select
            aria-label="Minimum level"
            value={level}
            onChange={(e) => setFilter('level', e.target.value, 'info')}
            className={selectClass}
          >
            {LEVELS.map((l) => (
              <option key={l} value={l}>
                {l === 'debug' ? 'debug and up' : `${l} and up`}
              </option>
            ))}
          </select>
          <select
            aria-label="Module"
            value={module}
            onChange={(e) => setFilter('module', e.target.value, '')}
            className={selectClass}
          >
            <option value="">all modules</option>
            {module && !modules.includes(module) && <option value={module}>{module}</option>}
            {modules.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </select>
        </div>
      </div>

      {isLoading && <p className="text-sm text-gray-400">Loading…</p>}
      {!isLoading && visible.length === 0 && (
        <p className="text-sm text-gray-400">
          No log lines match. Debug lines only appear here when the server runs with
          LOG_LEVEL=debug.
        </p>
      )}

      <div className="space-y-1.5 font-mono text-xs">
        {visible.map((entry) => (
          <LogLine key={entry.seq} entry={entry} />
        ))}
      </div>
    </div>
  )
}

function LogLine({ entry }: { entry: LogEntry }) {
  const fields = Object.entries(entry)
    .filter(([key]) => !BASE_FIELDS.has(key))
    .map(([key, value]) => `${key}=${typeof value === 'object' ? JSON.stringify(value) : value}`)
    .join(' ')
  const time = new Date(entry.timestamp)

  return (
    <div className="rounded-lg border border-gray-200 p-2.5 break-words dark:border-gray-800">
      <span className="mr-2 text-gray-400" title={time.toISOString()}>
        {time.toLocaleString()}
      </span>
      <span className={`mr-2 font-semibold uppercase ${LEVEL_STYLES[entry.level] ?? ''}`}>
        {entry.level}
      </span>
      {entry.module && <span className="mr-2 text-gray-400">[{entry.module}]</span>}
      <span className="text-gray-800 dark:text-gray-200">{entry.event}</span>
      {fields && <span className="ml-2 text-gray-500 dark:text-gray-400">{fields}</span>}
      {entry.exception && (
        <details className="mt-1.5">
          <summary className="cursor-pointer text-gray-400 hover:text-gray-600 dark:hover:text-gray-300">
            Traceback
          </summary>
          <pre className="mt-1.5 overflow-x-auto whitespace-pre-wrap text-gray-500">
            {entry.exception}
          </pre>
        </details>
      )}
    </div>
  )
}
