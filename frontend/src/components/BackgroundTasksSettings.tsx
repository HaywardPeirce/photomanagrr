import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, Loader2, Play } from 'lucide-react'
import {
  getBackgroundSettings,
  listScheduledTasks,
  runScheduledTask,
  updateBackgroundSettings,
  type BackgroundSettings,
  type ScheduledTask,
} from '../api/client'
import { formatRelative, parseServerDate } from '../lib/serverDate'

const STATUS_STYLES: Record<string, string> = {
  done: 'bg-green-100 text-green-700 dark:bg-green-950 dark:text-green-300',
  partial: 'bg-amber-100 text-amber-700 dark:bg-amber-950 dark:text-amber-300',
  failed: 'bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300',
  running: 'bg-blue-100 text-blue-700 dark:bg-blue-950 dark:text-blue-300',
}

function when(iso: string | null): string {
  if (!iso) return '—'
  const date = parseServerDate(iso)
  return `${formatRelative(date)} (${date.toLocaleString()})`
}

export function BackgroundTasksSettings() {
  return (
    <div className="max-w-3xl space-y-8">
      <ScheduledTasks />
      <TaskSettings />
      <p className="text-sm text-gray-500 dark:text-gray-400">
        Every run, scheduled or manual, also shows up in{' '}
        <Link to="/jobs" className="font-medium text-blue-600 hover:underline dark:text-blue-400">
          Jobs
        </Link>{' '}
        and the{' '}
        <Link to="/logs" className="font-medium text-blue-600 hover:underline dark:text-blue-400">
          activity log
        </Link>
        .
      </p>
    </div>
  )
}

function ScheduledTasks() {
  const queryClient = useQueryClient()
  const { data: tasks, isLoading } = useQuery({
    queryKey: ['scheduled-tasks'],
    queryFn: listScheduledTasks,
    refetchInterval: (query) =>
      query.state.data?.some((t: ScheduledTask) => t.running) ? 2000 : 15000,
  })
  const run = useMutation({
    mutationFn: runScheduledTask,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['scheduled-tasks'] })
      queryClient.invalidateQueries({ queryKey: ['jobs'] })
    },
  })

  return (
    <section>
      <h2 className="mb-1 text-lg font-semibold text-gray-900 dark:text-gray-100">
        Scheduled tasks
      </h2>
      <p className="mb-4 text-sm text-gray-500 dark:text-gray-400">
        Times are the server's local time (set with TZ in .env).
      </p>
      {isLoading && <p className="text-sm text-gray-400">Loading…</p>}
      <div className="space-y-3">
        {tasks?.map((task) => {
          const isRunning = task.running || (run.isPending && run.variables === task.key)
          return (
            <div
              key={task.key}
              className="rounded-xl border border-gray-200 p-4 dark:border-gray-800"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="font-medium text-gray-900 dark:text-gray-100">{task.label}</p>
                  <p className="text-sm text-gray-500 dark:text-gray-400">{task.description}</p>
                </div>
                <button
                  type="button"
                  disabled={isRunning}
                  onClick={() => run.mutate(task.key)}
                  className="inline-flex shrink-0 items-center gap-2 rounded-lg border border-gray-300 px-3.5 py-2 text-sm font-medium hover:bg-gray-50 disabled:opacity-60 dark:border-gray-700 dark:hover:bg-gray-800"
                >
                  {isRunning ? (
                    <Loader2 className="h-4 w-4 animate-spin" strokeWidth={2} />
                  ) : (
                    <Play className="h-4 w-4" strokeWidth={2} />
                  )}
                  {isRunning ? 'Running…' : 'Run now'}
                </button>
              </div>
              <dl className="mt-3 grid grid-cols-1 gap-x-6 gap-y-1.5 text-sm sm:grid-cols-2">
                <div>
                  <dt className="inline text-gray-500">Schedule: </dt>
                  <dd className="inline text-gray-800 dark:text-gray-200">
                    {task.enabled ? task.schedule : `${task.schedule} (turned off)`}
                  </dd>
                </div>
                <div>
                  <dt className="inline text-gray-500">Next run: </dt>
                  <dd className="inline text-gray-800 dark:text-gray-200">
                    {task.enabled ? (task.next_run_local ?? '—') : '—'}
                  </dd>
                </div>
                <div>
                  <dt className="inline text-gray-500">Last run: </dt>
                  <dd className="inline text-gray-800 dark:text-gray-200">
                    {when(task.last_run_at)}
                  </dd>
                </div>
                <div className="flex items-center gap-2">
                  <dt className="text-gray-500">Result:</dt>
                  <dd className="flex items-center gap-2">
                    {task.last_status ? (
                      <span
                        className={`rounded-full px-2 py-0.5 text-xs font-medium ${STATUS_STYLES[task.last_status] ?? ''}`}
                      >
                        {task.last_status}
                      </span>
                    ) : (
                      <span className="text-gray-400">never run</span>
                    )}
                    {task.last_duration_ms !== null && task.last_status !== 'running' && (
                      <span className="text-xs text-gray-500">
                        {(task.last_duration_ms / 1000).toFixed(1)} s
                      </span>
                    )}
                  </dd>
                </div>
              </dl>
              {task.last_error && (
                <p className="mt-2 text-sm text-red-600 dark:text-red-400">{task.last_error}</p>
              )}
              {task.last_job_ids.length > 0 && (
                <Link
                  to={`/logs?runId=${task.last_job_ids[0]}`}
                  className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-blue-600 hover:underline dark:text-blue-400"
                >
                  Activity from the last run
                  <ArrowRight className="h-3 w-3" strokeWidth={2.5} />
                </Link>
              )}
            </div>
          )
        })}
      </div>
      {run.error && (
        <p className="mt-2 text-sm text-red-600 dark:text-red-400">
          Couldn't start: {run.error.message}
        </p>
      )}
    </section>
  )
}

function TaskSettings() {
  const queryClient = useQueryClient()
  const { data: settings } = useQuery({
    queryKey: ['background-settings'],
    queryFn: getBackgroundSettings,
  })
  const [retentionDraft, setRetentionDraft] = useState('')
  useEffect(() => {
    if (settings) setRetentionDraft(String(settings.activity_retention_days))
  }, [settings])

  const save = useMutation({
    mutationFn: (update: Partial<BackgroundSettings>) => updateBackgroundSettings(update),
    onSuccess: (updated) => {
      queryClient.setQueryData(['background-settings'], updated)
      queryClient.invalidateQueries({ queryKey: ['scheduled-tasks'] })
    },
  })

  if (!settings) return null
  const retention = Number(retentionDraft)
  const retentionValid = Number.isInteger(retention) && retention >= 1 && retention <= 3650

  return (
    <section className="space-y-5">
      <h2 className="text-lg font-semibold text-gray-900 dark:text-gray-100">Settings</h2>
      <label className="flex items-start gap-3">
        <input
          type="checkbox"
          checked={settings.nightly_rescan_enabled}
          disabled={save.isPending}
          onChange={(e) => save.mutate({ nightly_rescan_enabled: e.target.checked })}
          className="mt-0.5 h-4 w-4 rounded border-gray-300"
        />
        <span>
          <span className="block text-sm font-medium text-gray-900 dark:text-gray-100">
            Rescan the library every night
          </span>
          <span className="block text-sm text-gray-500 dark:text-gray-400">
            Picks up new scans copied into the library folders. Unchanged files are skipped
            without being re-read.
          </span>
        </span>
      </label>
      <div>
        <label
          htmlFor="activity-retention"
          className="mb-1.5 block text-xs font-medium uppercase tracking-wide text-gray-500"
        >
          Keep activity for (days)
        </label>
        <div className="flex items-center gap-2">
          <input
            id="activity-retention"
            type="number"
            min={1}
            max={3650}
            value={retentionDraft}
            onChange={(e) => setRetentionDraft(e.target.value)}
            className="w-28 rounded-lg border border-gray-300 px-3 py-2 text-sm dark:border-gray-700 dark:bg-gray-900"
          />
          <button
            type="button"
            disabled={
              !retentionValid || retention === settings.activity_retention_days || save.isPending
            }
            onClick={() => save.mutate({ activity_retention_days: retention })}
            className="rounded-lg bg-blue-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50"
          >
            Save
          </button>
        </div>
        {!retentionValid && (
          <p className="mt-1.5 text-xs text-red-600 dark:text-red-400">
            Enter a whole number of days from 1 to 3650.
          </p>
        )}
      </div>
      {save.error && (
        <p className="text-sm text-red-600 dark:text-red-400">Couldn't save: {save.error.message}</p>
      )}
    </section>
  )
}
