import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { getJob, listJobs, type Job } from '../api/client'

const ACTIVE_JOBS_KEY = ['jobs', 'active'] as const
const ACTIVE_POLL_MS = 2000
// Slow poll while idle so a job started elsewhere (another tab, or one job
// queuing another, like scan -> import_convert) still shows up.
const IDLE_POLL_MS = 15000

export interface JobScope {
  type: string
  targetType?: string | null
  targetId?: number | null
}

export function isJobActive(job: Job): boolean {
  return job.status === 'queued' || job.status === 'running'
}

function matchesScope(job: Job, scope: JobScope): boolean {
  return (
    job.type === scope.type &&
    job.target_type === (scope.targetType ?? null) &&
    job.target_id === (scope.targetId ?? null)
  )
}

/** Every queued/running job, as one shared query: the nav indicator and all
 *  job-aware buttons read from it, so they agree with each other and only
 *  one request polls no matter how many are on screen. */
export function useActiveJobs() {
  return useQuery({
    queryKey: ACTIVE_JOBS_KEY,
    queryFn: () => listJobs({ status: 'queued,running', limit: 500 }),
    refetchInterval: (query) => (query.state.data?.length ? ACTIVE_POLL_MS : IDLE_POLL_MS),
  })
}

interface UseJobTriggerOptions {
  scope: JobScope
  /** Starts (or, for deduped job types, attaches to) the job. */
  start: () => Promise<Job>
  /** Called once when a job in this scope that was seen running finishes. */
  onFinished?: (job: Job) => void
  /** Also fetch the scope's most recent job, for "last run" results and
   *  Retry after a failure. Off for per-photo actions that don't show it. */
  trackLastResult?: boolean
}

export interface JobTrigger {
  /** The running job for this scope, else the most recent one (if tracked). */
  job: Job | null
  /** True from the click until the server reports the job finished. */
  isActive: boolean
  start: () => void
  startError: Error | null
}

/** State for a button that starts a server-side job. Derived from the
 *  server's job list rather than the click's request, so it survives
 *  navigating away, reloads, and runs started from another tab. */
export function useJobTrigger({
  scope,
  start,
  onFinished,
  trackLastResult = true,
}: UseJobTriggerOptions): JobTrigger {
  const queryClient = useQueryClient()
  const { data: activeJobs } = useActiveJobs()
  const activeJob = activeJobs?.find((job) => matchesScope(job, scope)) ?? null

  const latestKey = ['jobs', 'latest', scope.type, scope.targetType ?? null, scope.targetId ?? null]
  const { data: latestJob } = useQuery({
    queryKey: latestKey,
    queryFn: async () => {
      const jobs = await listJobs({
        job_type: scope.type,
        target_type: scope.targetType ?? undefined,
        target_id: scope.targetId ?? undefined,
        limit: 1,
      })
      return jobs[0] ?? null
    },
    enabled: trackLastResult,
  })

  const onFinishedRef = useRef(onFinished)
  onFinishedRef.current = onFinished
  const [watchedJobId, setWatchedJobId] = useState<number | null>(null)

  const mutation = useMutation({
    mutationFn: start,
    onSuccess: (job) => {
      if (isJobActive(job)) {
        // Show it as running straight away rather than after the next poll.
        queryClient.setQueryData<Job[]>(ACTIVE_JOBS_KEY, (prev = []) =>
          prev.some((j) => j.id === job.id) ? prev : [job, ...prev],
        )
        setWatchedJobId(job.id)
      }
      queryClient.setQueryData(latestKey, job)
      queryClient.invalidateQueries({ queryKey: ['jobs'] })
    },
  })

  // A component reused for a different target (e.g. the photo overlay
  // stepping to the next photo) must not report the old target's job.
  useEffect(() => {
    setWatchedJobId(null)
  }, [scope.type, scope.targetType, scope.targetId])

  // Watch whichever job is running in this scope (whether started here or
  // elsewhere) so its completion can be reported exactly once.
  useEffect(() => {
    if (activeJob && activeJob.id !== watchedJobId) setWatchedJobId(activeJob.id)
  }, [activeJob, watchedJobId])

  useEffect(() => {
    if (watchedJobId === null || activeJobs === undefined) return
    if (activeJobs.some((job) => job.id === watchedJobId)) return
    let cancelled = false
    getJob(watchedJobId).then((job) => {
      if (cancelled) return
      if (isJobActive(job)) {
        // A poll that started before this job existed can land after it was
        // added -- put it back rather than treating it as finished.
        queryClient.setQueryData<Job[]>(ACTIVE_JOBS_KEY, (prev = []) =>
          prev.some((j) => j.id === job.id) ? prev : [job, ...prev],
        )
        return
      }
      setWatchedJobId(null)
      queryClient.setQueryData(latestKey, job)
      queryClient.invalidateQueries({ queryKey: ['jobs'] })
      onFinishedRef.current?.(job)
    })
    return () => {
      cancelled = true
    }
    // latestKey is rebuilt every render; its parts are covered by scope.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [watchedJobId, activeJobs, queryClient, scope.type, scope.targetType, scope.targetId])

  return {
    job: activeJob ?? latestJob ?? null,
    isActive: mutation.isPending || activeJob !== null,
    start: () => mutation.mutate(),
    startError: mutation.error,
  }
}
