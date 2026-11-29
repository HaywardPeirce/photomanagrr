import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Loader2, RotateCcw } from 'lucide-react'
import type { Job } from '../api/client'
import { isJobActive, type JobTrigger } from '../lib/useJobs'
import { formatElapsed, parseServerDate } from '../lib/serverDate'

function useNow(enabled: boolean, intervalMs = 1000): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!enabled) return
    setNow(Date.now())
    const id = setInterval(() => setNow(Date.now()), intervalMs)
    return () => clearInterval(id)
  }, [enabled, intervalMs])
  return now
}

function lastRunFailed(job: Job | null): boolean {
  return job?.status === 'failed' || job?.status === 'interrupted'
}

interface JobButtonProps {
  trigger: JobTrigger
  /** "Scan now" */
  idleLabel: string
  /** Verb shown while running, without the ellipsis: "Scanning" */
  activeLabel: string
  /** Shown instead of idleLabel when the last run failed. Omit to keep idleLabel. */
  retryLabel?: string
  disabled?: boolean
  className?: string
}

/** A button that starts a server-side job and then shows that job's state:
 *  spinner + "Scanning… 120 / 450" (or elapsed time when the total isn't
 *  known), and a retry label once the last run failed. */
export function JobButton({
  trigger,
  idleLabel,
  activeLabel,
  retryLabel,
  disabled,
  className,
}: JobButtonProps) {
  const { job, isActive } = trigger
  const runningJob = isActive && job?.status === 'running' ? job : null
  const now = useNow(runningJob !== null && !runningJob.progress_total)

  let label = idleLabel
  if (isActive) {
    if (job?.status === 'queued') {
      label = 'Queued…'
    } else if (runningJob && runningJob.progress_total > 0) {
      label = `${activeLabel}… ${runningJob.progress_current} / ${runningJob.progress_total}`
    } else if (runningJob?.started_at) {
      const elapsed = now - parseServerDate(runningJob.started_at).getTime()
      label = `${activeLabel}… ${formatElapsed(elapsed)}`
    } else {
      label = `${activeLabel}…`
    }
  } else if (retryLabel && lastRunFailed(job)) {
    label = retryLabel
  }

  return (
    <button
      type="button"
      disabled={disabled || isActive}
      onClick={trigger.start}
      className={`inline-flex items-center justify-center gap-2 tabular-nums disabled:opacity-60 ${className ?? ''}`}
    >
      {isActive ? (
        <Loader2 className="h-4 w-4 shrink-0 animate-spin" strokeWidth={2} />
      ) : (
        retryLabel && lastRunFailed(job) && <RotateCcw className="h-4 w-4 shrink-0" strokeWidth={2} />
      )}
      {label}
    </button>
  )
}

/** One line under a JobButton: what the running job is on, the last run's
 *  result, or why it failed. */
export function JobStatusLine({ trigger }: { trigger: JobTrigger }) {
  const { job, isActive, startError } = trigger

  if (startError) {
    return <p className="text-xs text-red-600 dark:text-red-400">Couldn't start: {startError.message}</p>
  }
  if (!job) return null

  if (isActive && isJobActive(job)) {
    const text =
      job.status === 'queued' ? 'Waiting for other jobs to finish' : (job.current_item ?? 'Starting…')
    return <p className="truncate text-xs text-gray-500 dark:text-gray-400">{text}</p>
  }
  if (job.status === 'failed') {
    const firstLine = job.error_text?.split('\n')[0] || 'Unknown error'
    return (
      <p className="text-xs text-red-600 dark:text-red-400">
        Last run failed: {firstLine}{' '}
        <Link to={`/logs?runId=${job.id}`} className="underline underline-offset-2">
          Details
        </Link>
      </p>
    )
  }
  if (job.status === 'interrupted') {
    return (
      <p className="text-xs text-amber-600 dark:text-amber-400">
        Last run was interrupted by a server restart.
      </p>
    )
  }
  if ((job.status === 'done' || job.status === 'partial') && job.summary) {
    const partial = job.status === 'partial'
    return (
      <p
        className={`text-xs ${partial ? 'text-amber-600 dark:text-amber-400' : 'text-gray-500 dark:text-gray-400'}`}
      >
        Last run: {job.summary}{' '}
        <Link to={`/logs?runId=${job.id}`} className="underline underline-offset-2">
          {partial ? 'See what failed' : 'Activity'}
        </Link>
      </p>
    )
  }
  return null
}
