import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { derivativeFileUrl, editPhoto, type Photo } from '../api/client'
import { useJobTrigger } from '../lib/useJobs'
import { isPhotoProcessing } from '../lib/photoProcessing'
import { PhotoAdjustPanel } from './PhotoAdjustPanel'
import { PhotoCropRotatePanel } from './PhotoCropRotatePanel'
import type { EditOp } from '../lib/editOps'

interface PhotoEditTabProps {
  photo: Photo
}

async function fetchPreviewSource(photoId: number) {
  const res = await fetch(`/api/photos/${photoId}/preview-source`)
  if (!res.ok) throw new Error('Failed to load preview')
  return res.json() as Promise<{ id: number }>
}

type SubMode = 'adjust' | 'crop'

export function PhotoEditTab({ photo }: PhotoEditTabProps) {
  const queryClient = useQueryClient()
  const [subMode, setSubMode] = useState<SubMode>('adjust')
  const [adjustOps, setAdjustOps] = useState<EditOp[]>([])
  const [cropOps, setCropOps] = useState<EditOp[]>([])

  const { data: preview } = useQuery({
    queryKey: ['preview-source', photo.id],
    queryFn: () => fetchPreviewSource(photo.id),
  })

  // Shares the edit_render scope with History's Restore, so either one
  // disables the other while it runs.
  const apply = useJobTrigger({
    scope: { type: 'edit_render', targetType: 'photo', targetId: photo.id },
    start: () => {
      // Geometry ops (crop/rotate) apply before color ops -- a crop expressed
      // in normalized coords should act on the un-color-adjusted frame either
      // way, but keeping a fixed order matches what the backend replays.
      const ops = [...cropOps, ...adjustOps]
      return editPhoto(photo.id, photo.current_derivative_id, ops)
    },
    onFinished: () => {
      queryClient.invalidateQueries({ queryKey: ['photo', photo.id] })
      queryClient.invalidateQueries({ queryKey: ['photos'] })
      queryClient.invalidateQueries({ queryKey: ['derivatives', photo.id] })
      setAdjustOps([])
      setCropOps([])
    },
    trackLastResult: false,
  })

  if (!preview) {
    return <p className="text-sm text-gray-400">Loading editor…</p>
  }

  const previewUrl = derivativeFileUrl(preview.id)
  const isApplying = apply.isActive
  const hasChanges = adjustOps.length > 0 || cropOps.length > 0

  return (
    <div className="space-y-5">
      <div className="flex gap-1.5">
        <button
          type="button"
          onClick={() => setSubMode('adjust')}
          className={`flex-1 rounded-lg px-3.5 py-2 text-xs font-medium ${
            subMode === 'adjust'
              ? 'bg-gray-900 text-white dark:bg-gray-100 dark:text-gray-900'
              : 'border border-gray-300 hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800'
          }`}
        >
          Adjust
        </button>
        <button
          type="button"
          onClick={() => setSubMode('crop')}
          className={`flex-1 rounded-lg px-3.5 py-2 text-xs font-medium ${
            subMode === 'crop'
              ? 'bg-gray-900 text-white dark:bg-gray-100 dark:text-gray-900'
              : 'border border-gray-300 hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800'
          }`}
        >
          Crop &amp; Rotate
        </button>
      </div>

      {/* Conditionally rendered (not just CSS-hidden): react-easy-crop measures
          its container on mount and reports NaN geometry when hidden via
          display:none, which would otherwise leak a garbage crop op into the
          payload even when the user never opened this panel. */}
      {subMode === 'adjust' && <PhotoAdjustPanel imageUrl={previewUrl} onOpsChange={setAdjustOps} />}
      {subMode === 'crop' && <PhotoCropRotatePanel imageUrl={previewUrl} onOpsChange={setCropOps} />}

      <button
        type="button"
        disabled={!hasChanges || isApplying || isPhotoProcessing(photo)}
        onClick={apply.start}
        className="w-full rounded-lg bg-blue-600 py-2.5 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50"
      >
        {isApplying ? 'Rendering full-resolution result…' : 'Apply'}
      </button>
    </div>
  )
}
