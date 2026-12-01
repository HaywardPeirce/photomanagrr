import { Fragment, useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { listJobs, type Job, type JobStatus } from '../api/client'
import { parseServerDate } from '../lib/serverDate'

const STATUS_OPTIONS: (JobStatus | 'all')[] = [
  'all',
  'queued',
  'running',
  'done',
  'partial',
  'failed',
  'interrupted',
]

const STATUS_STYLES: Record<JobStatus, string> = {
  done: 'bg-green-100 text-green-700 dark:bg-green-950 dark:text-green-300',
  partial: 'bg-amber-100 text-amber-700 dark:bg-amber-950 dark:text-amber-300',
  failed: 'bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300',
  running: 'bg-blue-100 text-blue-700 dark:bg-blue-950 dark:text-blue-300',
  queued: 'bg-gray-100 text-gray-600 dark:bg-gray-800 dark:text-gray-300',
  interrupted: 'bg-amber-100 text-amber-700 dark:bg-amber-950 dark:text-amber-300',
}

/** Jobs table + status filter + expandable error/log detail, on Settings > Jobs. */
export function JobsTable() {
  const [statusFilter, setStatusFilter] = useState<(typeof STATUS_OPTIONS)[number]>('all')
  const [expandedId, setExpandedId] = useState<number | null>(null)

  const { data: jobs, isLoading } = useQuery({
    queryKey: ['jobs', statusFilter],
    queryFn: () => listJobs(statusFilter === 'all' ? {} : { status: statusFilter }),
    refetchInterval: (query) => {
      const hasActive = query.state.data?.some(
        (j: Job) => j.status === 'queued' || j.status === 'running',
      )
      return hasActive ? 2000 : false
    },
  })

  return (
    <div>
      <div className="mb-3 flex items-center justify-end">
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value as (typeof STATUS_OPTIONS)[number])}
          className="rounded-lg border border-gray-300 px-3 py-2 text-sm dark:border-gray-700 dark:bg-gray-900"
        >
          {STATUS_OPTIONS.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
      </div>

      {isLoading && <p className="text-sm text-gray-400">Loading…</p>}
      {!isLoading && (!jobs || jobs.length === 0) && (
        <p className="text-sm text-gray-400">No jobs yet.</p>
      )}

      {jobs && jobs.length > 0 && (
        <div className="overflow-hidden rounded-lg border border-gray-200 dark:border-gray-800">
          <table className="w-full text-left text-sm">
            <thead className="bg-gray-50 text-xs uppercase tracking-wide text-gray-500 dark:bg-gray-900">
              <tr>
                <th className="px-3 py-2">Type</th>
                <th className="px-3 py-2">Target</th>
                <th className="px-3 py-2">Status</th>
                <th className="px-3 py-2">Created</th>
              </tr>
            </thead>
            <tbody>
              {jobs.map((job) => (
                <Fragment key={job.id}>
                  <tr
                    onClick={() => setExpandedId(expandedId === job.id ? null : job.id)}
                    className="cursor-pointer border-t border-gray-100 hover:bg-gray-50 dark:border-gray-800 dark:hover:bg-gray-900"
                  >
                    <td className="px-3 py-2">
                      {job.type}
                      {job.trigger === 'auto' && (
                        <span className="ml-2 rounded-full bg-gray-100 px-2 py-0.5 text-xs text-gray-500 dark:bg-gray-800">
                          auto
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2 text-gray-500">
                      {job.target_type ? `${job.target_type} #${job.target_id}` : '—'}
                    </td>
                    <td className="px-3 py-2">
                      <span
                        className={`rounded-full px-2 py-0.5 text-xs font-medium ${STATUS_STYLES[job.status]}`}
                      >
                        {job.status}
                      </span>
                      {job.status === 'running' && job.progress_total > 0 && (
                        <span className="ml-2 text-xs tabular-nums text-gray-500">
                          {job.progress_current} / {job.progress_total}
                        </span>
                      )}
                      {(job.status === 'done' || job.status === 'partial') && job.summary && (
                        <span className="ml-2 text-xs text-gray-500">{job.summary}</span>
                      )}
                    </td>
                    <td className="px-3 py-2 text-gray-500">
                      {parseServerDate(job.created_at).toLocaleString()}
                    </td>
                  </tr>
                  {expandedId === job.id && (
                    <tr className="border-t border-gray-100 bg-gray-50 dark:border-gray-800 dark:bg-gray-900">
                      <td colSpan={4} className="px-3 py-3">
                        {job.error_text && (
                          <pre className="mb-2 whitespace-pre-wrap text-xs text-red-600 dark:text-red-400">
                            {job.error_text}
                          </pre>
                        )}
                        <pre className="whitespace-pre-wrap text-xs text-gray-500">
                          {job.log_text || 'No log output.'}
                        </pre>
                        <Link
                          to={`/settings/logs?runId=${job.id}`}
                          className="mt-2 inline-block text-xs font-medium text-blue-600 hover:underline dark:text-blue-400"
                        >
                          Activity from this run
                        </Link>
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
