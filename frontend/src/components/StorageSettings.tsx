import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  getStorageSummary,
  purgeUnusedDerivatives,
  regenerateThumbnails,
  writeMetadataToCopies,
} from '../api/client'
import { useJobTrigger } from '../lib/useJobs'
import { JobButton, JobStatusLine } from './JobButton'

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  const units = ['KB', 'MB', 'GB', 'TB']
  let value = bytes
  let unitIndex = -1
  do {
    value /= 1024
    unitIndex++
  } while (value >= 1024 && unitIndex < units.length - 1)
  return `${value.toFixed(1)} ${units[unitIndex]}`
}

const STORAGE_BUTTON_CLASS =
  'rounded-lg border border-gray-300 px-3.5 py-2 text-sm font-medium hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800'

export function StorageSettings() {
  const queryClient = useQueryClient()
  const { data, isLoading } = useQuery({ queryKey: ['storage-summary'], queryFn: getStorageSummary })

  function invalidate() {
    queryClient.invalidateQueries({ queryKey: ['storage-summary'] })
  }

  const purge = useJobTrigger({
    scope: { type: 'purge_derivatives' },
    start: purgeUnusedDerivatives,
    onFinished: invalidate,
  })
  const writeMetadata = useJobTrigger({
    scope: { type: 'metadata_sync', targetType: 'library' },
    start: writeMetadataToCopies,
  })
  const regen = useJobTrigger({
    scope: { type: 'thumbnail_regen' },
    start: regenerateThumbnails,
    onFinished: () => {
      invalidate()
      queryClient.invalidateQueries({ queryKey: ['photos'] })
    },
  })

  if (isLoading || !data) return <p className="text-sm text-gray-400">Loading…</p>

  return (
    <div className="max-w-lg space-y-5">
      <h2 className="text-lg font-semibold text-gray-900 dark:text-gray-100">Storage</h2>

      <div className="grid grid-cols-3 gap-4">
        <div className="rounded-xl border border-gray-200 p-4 dark:border-gray-800">
          <p className="text-xs text-gray-500">Original archive</p>
          <p className="text-lg font-semibold text-gray-900 dark:text-gray-100">
            {formatBytes(data.library_bytes)}
          </p>
        </div>
        <div className="rounded-xl border border-gray-200 p-4 dark:border-gray-800">
          <p className="text-xs text-gray-500">Derivatives</p>
          <p className="text-lg font-semibold text-gray-900 dark:text-gray-100">
            {formatBytes(data.derivatives_bytes)}
          </p>
        </div>
        <div className="rounded-xl border border-gray-200 p-4 dark:border-gray-800">
          <p className="text-xs text-gray-500">Plex export (symlinks)</p>
          <p className="text-lg font-semibold text-gray-900 dark:text-gray-100">
            {formatBytes(data.plex_export_bytes)}
          </p>
        </div>
      </div>
      <p className="text-xs text-gray-400">
        Plex export should typically stay near 0 B — this folder holds only symlinks (not counted
        here), which point back into Derivatives rather than storing their own copies. Only{' '}
        <span className="font-medium">Viewable Conversion</span> and{' '}
        <span className="font-medium">Edit Render</span> derivatives are ever linked into a
        Plex-visible album — Thumbnail and Preview derivatives are never exported.
      </p>

      <div className="rounded-xl border border-gray-200 p-4 text-sm dark:border-gray-800">
        <p className="mb-1.5 font-medium text-gray-900 dark:text-gray-100">Derivatives by kind</p>
        {Object.entries(data.derivative_counts).map(([kind, count]) => (
          <div key={kind} className="flex justify-between text-gray-500">
            <span className="capitalize">{kind.replace('_', ' ')}</span>
            <span>{count}</span>
          </div>
        ))}
      </div>

      <div className="space-y-4">
        <div className="space-y-1">
          <JobButton
            trigger={writeMetadata}
            idleLabel="Write details into converted copies"
            activeLabel="Writing"
            retryLabel="Retry writing details"
            className={STORAGE_BUTTON_CLASS}
          />
          <p className="text-xs text-gray-400">
            Copies the originals' metadata plus each photo's date, location, notes, tags and people
            into its converted copies, which Plex reads. New copies get this automatically, and
            copies are updated when you change a photo's details. Originals are never changed.
          </p>
          <JobStatusLine trigger={writeMetadata} />
        </div>
        <div className="space-y-1">
          <JobButton
            trigger={regen}
            idleLabel="Regenerate thumbnails"
            activeLabel="Regenerating"
            retryLabel="Retry regenerating thumbnails"
            className={STORAGE_BUTTON_CLASS}
          />
          <JobStatusLine trigger={regen} />
        </div>
        <div className="space-y-1">
          <JobButton
            trigger={purge}
            idleLabel={`Delete unused files (${data.orphaned_file_count})`}
            activeLabel="Deleting"
            retryLabel="Retry deleting unused files"
            className={STORAGE_BUTTON_CLASS}
          />
          <p className="text-xs text-gray-400">
            Files in the derivatives folder that no photo uses. Copies of photos whose original is
            missing are kept.
          </p>
          <JobStatusLine trigger={purge} />
        </div>
      </div>
    </div>
  )
}
