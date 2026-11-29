import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { listAppLogs } from '../api/client'
import { parseServerDate } from '../lib/serverDate'

const LEVELS = ['all', 'ERROR', 'WARNING', 'INFO', 'DEBUG'] as const

const LEVEL_STYLES: Record<string, string> = {
  ERROR: 'text-red-600 dark:text-red-400',
  WARNING: 'text-amber-600 dark:text-amber-400',
  INFO: 'text-gray-600 dark:text-gray-300',
  DEBUG: 'text-gray-400',
}

export function AppLogsSettings() {
  const [level, setLevel] = useState<(typeof LEVELS)[number]>('all')
  const { data: logs, isLoading } = useQuery({
    queryKey: ['app-logs', level],
    queryFn: () => listAppLogs(level === 'all' ? {} : { level }),
  })

  return (
    <div>
      <div className="mb-4 flex items-center justify-between">
        <h2 className="text-lg font-semibold text-gray-900 dark:text-gray-100">App logs</h2>
        <select
          value={level}
          onChange={(e) => setLevel(e.target.value as (typeof LEVELS)[number])}
          className="rounded-lg border border-gray-300 px-3 py-2 text-sm dark:border-gray-700 dark:bg-gray-900"
        >
          {LEVELS.map((l) => (
            <option key={l} value={l}>
              {l}
            </option>
          ))}
        </select>
      </div>

      {isLoading && <p className="text-sm text-gray-400">Loading…</p>}
      {!isLoading && (!logs || logs.length === 0) && (
        <p className="text-sm text-gray-400">
          No log entries. This view shows application warnings/errors -- not per-job progress
          (that's in Jobs).
        </p>
      )}

      <div className="space-y-1.5 font-mono text-xs">
        {(logs ?? []).map((entry) => (
          <div
            key={entry.id}
            className="rounded-lg border border-gray-200 p-2.5 dark:border-gray-800"
          >
            <span className={`mr-2 font-semibold ${LEVEL_STYLES[entry.level] ?? ''}`}>
              {entry.level}
            </span>
            <span className="mr-2 text-gray-400">
              {parseServerDate(entry.created_at).toLocaleString()}
            </span>
            {entry.logger && <span className="mr-2 text-gray-400">[{entry.logger}]</span>}
            <LogMessage message={entry.message} />
          </div>
        ))}
      </div>
    </div>
  )
}

/** First line inline; anything after a blank line (a traceback) collapsed. */
function LogMessage({ message }: { message: string }) {
  const [summary, ...rest] = message.split('\n\n')
  const detail = rest.join('\n\n')
  return (
    <>
      <span className="text-gray-700 dark:text-gray-300">{summary}</span>
      {detail && (
        <details className="mt-1.5">
          <summary className="cursor-pointer text-gray-400 hover:text-gray-600 dark:hover:text-gray-300">
            Traceback
          </summary>
          <pre className="mt-1.5 overflow-x-auto whitespace-pre-wrap text-gray-500">{detail}</pre>
        </details>
      )}
    </>
  )
}
