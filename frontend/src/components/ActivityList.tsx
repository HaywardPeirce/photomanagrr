import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { ArrowRight, ChevronRight } from 'lucide-react'
import { listActivity, type ActivityEntry, type ActivityRegistry } from '../api/client'
import { formatRelative, parseServerDate } from '../lib/serverDate'
import { useActivityRegistry } from '../lib/useActivityRegistry'

const LEVEL_STYLES: Record<string, string> = {
  error: 'bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300',
  warn: 'bg-amber-100 text-amber-700 dark:bg-amber-950 dark:text-amber-300',
  info: 'bg-gray-100 text-gray-600 dark:bg-gray-800 dark:text-gray-300',
}

const OUTCOME_STYLES: Record<string, string> = {
  failed: 'text-red-600 dark:text-red-400',
  partial: 'text-amber-600 dark:text-amber-400',
  planned: 'text-amber-600 dark:text-amber-400',
  recovered: 'text-green-600 dark:text-green-400',
}

function entityLink(entry: ActivityEntry): { to: string; label: string } | null {
  const id = entry.entity_id
  if (id === null) return null
  switch (entry.entity_type) {
    case 'photo':
      return { to: `/library/${id}`, label: `Photo #${id}` }
    case 'album':
      return { to: `/albums/${id}`, label: `Album #${id}` }
    case 'person':
      return { to: `/people/${id}`, label: `Person #${id}` }
    case 'job':
      return { to: '/settings/jobs', label: `Job #${id}` }
    default:
      return null
  }
}

function ActivityRow({
  entry,
  registry,
  showEntity,
}: {
  entry: ActivityEntry
  registry: ActivityRegistry | undefined
  showEntity: boolean
}) {
  const [open, setOpen] = useState(false)
  const created = parseServerDate(entry.created_at)
  const label = registry?.actions[entry.action]?.label ?? entry.action
  const stage = entry.data?.stage as string | undefined
  const outcome = entry.data?.outcome as string | undefined
  const runId = entry.data?.runId as number | null | undefined
  const link = showEntity ? entityLink(entry) : null

  return (
    <li className="border-b border-gray-100 last:border-b-0 dark:border-gray-800">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="flex w-full items-start gap-2.5 px-3 py-2.5 text-left hover:bg-gray-50 dark:hover:bg-gray-900"
      >
        <ChevronRight
          className={`mt-0.5 h-4 w-4 shrink-0 text-gray-400 transition-transform ${open ? 'rotate-90' : ''}`}
          strokeWidth={2}
        />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs">
            <span className={`rounded-full px-2 py-0.5 font-medium ${LEVEL_STYLES[entry.level] ?? ''}`}>
              {entry.level}
            </span>
            <span className="font-medium text-gray-700 dark:text-gray-200">{label}</span>
            {stage && (
              <span className="text-gray-500 dark:text-gray-400">
                {stage}
                {outcome && (
                  <>
                    {' · '}
                    <span className={OUTCOME_STYLES[outcome] ?? ''}>{outcome}</span>
                  </>
                )}
              </span>
            )}
            <span className="text-gray-400" title={created.toLocaleString()}>
              {formatRelative(created)} · {created.toLocaleString()}
            </span>
          </div>
          <p className="mt-1 break-words text-sm text-gray-800 dark:text-gray-200">{entry.message}</p>
        </div>
      </button>
      {open && (
        <div className="space-y-2 px-3 pb-3 pl-9 text-xs">
          {(link || runId) && (
            <div className="flex flex-wrap gap-3">
              {link && (
                <Link to={link.to} className="font-medium text-blue-600 hover:underline dark:text-blue-400">
                  {link.label}
                </Link>
              )}
              {runId && (
                <Link
                  to={`/settings/logs?runId=${runId}`}
                  className="font-medium text-blue-600 hover:underline dark:text-blue-400"
                >
                  Everything from run #{runId}
                </Link>
              )}
            </div>
          )}
          {entry.data ? (
            <pre className="overflow-x-auto whitespace-pre-wrap break-words rounded-lg bg-gray-50 p-2.5 font-mono text-gray-600 dark:bg-gray-900 dark:text-gray-400">
              {JSON.stringify(entry.data, null, 2)}
            </pre>
          ) : (
            <p className="text-gray-400">No extra details.</p>
          )}
        </div>
      )}
    </li>
  )
}

/** Activity rows; each expands to show its data and links to the entity and run. */
export function ActivityList({
  entries,
  showEntity = true,
}: {
  entries: ActivityEntry[]
  showEntity?: boolean
}) {
  const { data: registry } = useActivityRegistry()
  return (
    <ul className="overflow-hidden rounded-xl border border-gray-200 dark:border-gray-800">
      {entries.map((entry) => (
        <ActivityRow key={entry.id} entry={entry} registry={registry} showEntity={showEntity} />
      ))}
    </ul>
  )
}

/** An entity's own timeline: its latest entries plus a link to all of them
 *  on the Logs page. */
export function EntityActivity({
  entityType,
  entityId,
  limit = 5,
}: {
  entityType: 'photo' | 'album' | 'person'
  entityId: number
  limit?: number
}) {
  const { data, isLoading } = useQuery({
    queryKey: ['activity', 'entity', entityType, entityId, limit],
    queryFn: () =>
      listActivity({ entity_type: entityType, entity_id: String(entityId), limit }),
    refetchInterval: 10000,
  })

  return (
    <div>
      <div className="mb-2.5 flex items-center justify-between">
        <span className="text-xs font-medium uppercase tracking-wide text-gray-500">Activity</span>
        <Link
          to={`/settings/logs?entityType=${entityType}&entityId=${entityId}`}
          className="flex items-center gap-1 text-xs font-medium text-blue-600 hover:underline dark:text-blue-400"
        >
          View all in Logs
          <ArrowRight className="h-3 w-3" strokeWidth={2.5} />
        </Link>
      </div>
      {isLoading && <p className="text-xs text-gray-400">Loading…</p>}
      {data && data.items.length === 0 && <p className="text-xs text-gray-400">Nothing yet.</p>}
      {data && data.items.length > 0 && <ActivityList entries={data.items} showEntity={false} />}
    </div>
  )
}
