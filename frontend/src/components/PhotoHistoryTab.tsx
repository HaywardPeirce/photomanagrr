import { useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Eye, RotateCcw } from 'lucide-react'
import {
  convertPhoto,
  derivativeFileUrl,
  editPhoto,
  listPhotoDerivatives,
  type Photo,
} from '../api/client'
import { useJobTrigger } from '../lib/useJobs'
import { isPhotoProcessing } from '../lib/photoProcessing'
import { photoVersions, versionLabel } from '../lib/photoVersions'
import { parseServerDate } from '../lib/serverDate'
import { EntityActivity } from './ActivityList'
import { JobButton } from './JobButton'

interface PhotoHistoryTabProps {
  photo: Photo
}

export function PhotoHistoryTab({ photo }: PhotoHistoryTabProps) {
  const photoId = photo.id
  const queryClient = useQueryClient()
  const [searchParams, setSearchParams] = useSearchParams()
  const viewingId = Number(searchParams.get('version')) || null
  // Which row's Restore was clicked: state for the row's label, plus a ref
  // so start() can read it in the same click handler.
  const [restoringId, setRestoringId] = useState<number | null>(null)
  const restoreTargetRef = useRef<number | null>(null)
  const [convertFormat, setConvertFormat] = useState<'JPEG' | 'AVIF'>('JPEG')

  const { data: allDerivatives, isLoading } = useQuery({
    queryKey: ['derivatives', photoId],
    queryFn: () => listPhotoDerivatives(photoId),
  })

  function invalidateVersions() {
    queryClient.invalidateQueries({ queryKey: ['photo', photoId] })
    queryClient.invalidateQueries({ queryKey: ['photos'] })
    queryClient.invalidateQueries({ queryKey: ['derivatives', photoId] })
    // Album covers use the photo's thumbnail, which follows the new version.
    queryClient.invalidateQueries({ queryKey: ['albums'] })
    queryClient.invalidateQueries({ queryKey: ['album'] })
    queryClient.invalidateQueries({ queryKey: ['album-photos'] })
  }

  /** Shows a version in the main view (null: back to the current one). Kept
   *  in the URL, so Back returns to the current version. */
  function view(versionId: number | null) {
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev)
      if (versionId === null) next.delete('version')
      else next.set('version', String(versionId))
      return next
    })
  }

  // Restoring is an edit render from an older derivative, so it shares the
  // edit_render scope with the Edit tab's Apply.
  const restore = useJobTrigger({
    scope: { type: 'edit_render', targetType: 'photo', targetId: photoId },
    start: () => editPhoto(photoId, restoreTargetRef.current, []),
    onFinished: () => {
      setRestoringId(null)
      invalidateVersions()
      // The restored version is the current one now.
      view(null)
    },
    trackLastResult: false,
  })

  const convert = useJobTrigger({
    scope: { type: 'convert', targetType: 'photo', targetId: photoId },
    start: () => convertPhoto(photoId, { format: convertFormat }),
    onFinished: invalidateVersions,
    trackLastResult: false,
  })

  useEffect(() => {
    if (restore.startError) setRestoringId(null)
  }, [restore.startError])

  function startRestore(derivativeId: number) {
    restoreTargetRef.current = derivativeId
    setRestoringId(derivativeId)
    restore.start()
  }

  if (isLoading) return <p className="text-sm text-gray-400">Loading…</p>

  // Newest first: the version you'd most likely want back is near the top.
  const versions = [...photoVersions(allDerivatives)].reverse()
  const isRestoring = restore.isActive
  const hasVersion = photo.current_derivative_id !== null

  return (
    <div className="space-y-6">
      <div>
        <span className="mb-2.5 block text-xs font-medium uppercase tracking-wide text-gray-500">
          Versions
        </span>
        {versions.length === 0 ? (
          <p className="text-sm text-gray-400">
            No versions yet. Convert the original below to make one.
          </p>
        ) : (
          <div className="space-y-2.5">
            {versions.map((d) => {
              const isViewing = viewingId === d.id
              return (
                <div
                  key={d.id}
                  className={`flex items-center gap-3 rounded-xl border p-2.5 ${
                    isViewing
                      ? 'border-amber-400 bg-amber-50 dark:bg-amber-950/40'
                      : d.is_current_viewable
                        ? 'border-blue-400'
                        : 'border-gray-200 dark:border-gray-800'
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => view(d.is_current_viewable ? null : d.id)}
                    aria-label={`View ${versionLabel(d)}`}
                    className="shrink-0"
                  >
                    <img
                      src={derivativeFileUrl(d.id)}
                      alt=""
                      className="h-12 w-12 rounded-lg object-cover"
                    />
                  </button>
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-xs font-medium text-gray-900 dark:text-gray-100">
                      {versionLabel(d)}
                    </p>
                    <p className="text-xs text-gray-400">
                      {parseServerDate(d.created_at).toLocaleString()}
                    </p>
                    {d.is_current_viewable && (
                      <p className="text-xs font-medium text-blue-600 dark:text-blue-400">Current</p>
                    )}
                  </div>
                  {!d.is_current_viewable && (
                    <div className="flex shrink-0 flex-col gap-1.5">
                      <button
                        type="button"
                        onClick={() => view(isViewing ? null : d.id)}
                        className={`flex items-center justify-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium ${
                          isViewing
                            ? 'border-amber-400 text-amber-800 hover:bg-amber-100 dark:text-amber-300 dark:hover:bg-amber-900'
                            : 'border-gray-300 hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800'
                        }`}
                      >
                        <Eye className="h-3 w-3" strokeWidth={2} />
                        {isViewing ? 'Viewing' : 'View'}
                      </button>
                      <button
                        type="button"
                        disabled={isRestoring}
                        onClick={() => startRestore(d.id)}
                        className="flex items-center justify-center gap-1.5 rounded-lg border border-gray-300 px-2.5 py-1.5 text-xs font-medium hover:bg-gray-50 disabled:opacity-50 dark:border-gray-700 dark:hover:bg-gray-800"
                      >
                        <RotateCcw className="h-3 w-3" strokeWidth={2} />
                        {restoringId === d.id ? 'Restoring…' : 'Restore'}
                      </button>
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        )}
      </div>

      <div className="border-t border-gray-200 pt-5 dark:border-gray-800">
        <span className="mb-1.5 block text-xs font-medium uppercase tracking-wide text-gray-500">
          Convert from the original
        </span>
        <p className="mb-2.5 text-xs text-gray-400">
          {hasVersion
            ? 'Makes a new version straight from the original file and makes it current. Earlier versions, edits included, stay in the list above.'
            : 'Makes a viewable version of the original file, for browsing and Plex.'}
        </p>
        {photo.processing_status === 'failed' && (
          <p className="mb-2.5 text-xs text-red-600 dark:text-red-400">
            Last conversion failed: {photo.processing_error ?? 'unknown error'}
          </p>
        )}
        {photo.is_missing && (
          <p className="mb-2.5 text-xs text-amber-700 dark:text-amber-400">
            The original file is missing, so it can't be converted again.
          </p>
        )}
        <div className="flex items-center gap-2">
          <select
            value={convertFormat}
            onChange={(e) => setConvertFormat(e.target.value as 'JPEG' | 'AVIF')}
            aria-label="Format"
            className="rounded-lg border border-gray-300 px-2.5 py-2 text-sm dark:border-gray-700 dark:bg-gray-900"
          >
            <option value="JPEG">JPEG</option>
            <option value="AVIF">AVIF</option>
          </select>
          <JobButton
            trigger={convert}
            idleLabel={
              photo.processing_status === 'failed'
                ? 'Retry convert'
                : hasVersion
                  ? 'Convert again'
                  : 'Convert'
            }
            activeLabel="Converting"
            // Already being converted by the import job, or nothing to convert from.
            disabled={isPhotoProcessing(photo) || photo.is_missing}
            className="rounded-lg bg-blue-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-blue-700"
          />
        </div>
      </div>

      <EntityActivity entityType="photo" entityId={photoId} />
    </div>
  )
}
