import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { derivativeFileUrl, editPhoto, type Photo } from '../api/client'
import { useJobTrigger } from '../lib/useJobs'
import { isPhotoProcessing } from '../lib/photoProcessing'
import { PhotoAdjustPanel } from './PhotoAdjustPanel'
import { PhotoRotatePanel } from './PhotoRotatePanel'
import { PhotoCropPanel } from './PhotoCropPanel'
import type { EditOp } from '../lib/editOps'
import { NO_GEOMETRY, geometryOps, type EditGeometry } from '../lib/editGeometry'

interface PhotoEditTabProps {
  photo: Photo
}

async function fetchPreviewSource(photoId: number) {
  const res = await fetch(`/api/photos/${photoId}/preview-source`)
  if (!res.ok) throw new Error('Failed to load preview')
  return res.json() as Promise<{ id: number }>
}

type SubMode = 'adjust' | 'rotate' | 'crop'

const SUB_MODES: { key: SubMode; label: string }[] = [
  { key: 'adjust', label: 'Adjust' },
  { key: 'rotate', label: 'Rotate' },
  { key: 'crop', label: 'Crop' },
]

export function PhotoEditTab({ photo }: PhotoEditTabProps) {
  const queryClient = useQueryClient()
  const [subMode, setSubMode] = useState<SubMode>('adjust')
  const [adjustOps, setAdjustOps] = useState<EditOp[]>([])
  const [geometry, setGeometry] = useState<EditGeometry>(NO_GEOMETRY)

  // Keyed on the current version: after Apply or a History restore the
  // editor previews the version the next edit will be applied to.
  const { data: preview } = useQuery({
    queryKey: ['preview-source', photo.id, photo.current_derivative_id],
    queryFn: () => fetchPreviewSource(photo.id),
  })

  // Shares the edit_render scope with History's Restore, so either one
  // disables the other while it runs.
  const apply = useJobTrigger({
    scope: { type: 'edit_render', targetType: 'photo', targetId: photo.id },
    start: () => {
      // Geometry ops (rotate, then crop) apply before color ops -- a crop
      // expressed in normalized coords should act on the un-color-adjusted
      // frame either way, but keeping a fixed order matches what the backend
      // replays.
      const ops = [...geometryOps(geometry), ...adjustOps]
      return editPhoto(photo.id, photo.current_derivative_id, ops)
    },
    onFinished: () => {
      queryClient.invalidateQueries({ queryKey: ['photo', photo.id] })
      queryClient.invalidateQueries({ queryKey: ['photos'] })
      queryClient.invalidateQueries({ queryKey: ['derivatives', photo.id] })
      // Album covers use the photo's thumbnail, which follows the edit.
      queryClient.invalidateQueries({ queryKey: ['albums'] })
      queryClient.invalidateQueries({ queryKey: ['album'] })
      queryClient.invalidateQueries({ queryKey: ['album-photos'] })
      setAdjustOps([])
      setGeometry(NO_GEOMETRY)
    },
    trackLastResult: false,
  })

  if (!preview) {
    return <p className="text-sm text-gray-400">Loading editor…</p>
  }

  const previewUrl = derivativeFileUrl(preview.id)
  const isApplying = apply.isActive
  const hasChanges = adjustOps.length > 0 || geometryOps(geometry).length > 0

  return (
    <div className="space-y-5">
      <div className="flex gap-1.5">
        {SUB_MODES.map((mode) => (
          <button
            key={mode.key}
            type="button"
            onClick={() => setSubMode(mode.key)}
            className={`flex-1 rounded-lg px-3.5 py-2 text-xs font-medium ${
              subMode === mode.key
                ? 'bg-gray-900 text-white dark:bg-gray-100 dark:text-gray-900'
                : 'border border-gray-300 hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800'
            }`}
          >
            {mode.label}
          </button>
        ))}
      </div>

      {/* Adjust stays mounted (just hidden) so its sliders keep their values
          while another panel is open. The crop panel is conditionally
          rendered instead: react-easy-crop measures its container on mount
          and reports NaN geometry when hidden via display:none. */}
      <div className={subMode === 'adjust' ? '' : 'hidden'}>
        <PhotoAdjustPanel imageUrl={previewUrl} onOpsChange={setAdjustOps} />
      </div>
      {subMode === 'rotate' && (
        <PhotoRotatePanel
          imageUrl={previewUrl}
          geometry={geometry}
          onRotate={(steps) =>
            // A crop is drawn on the rotated photo, so it can't carry over.
            setGeometry({ ...NO_GEOMETRY, rotationSteps: steps })
          }
        />
      )}
      {subMode === 'crop' && (
        <PhotoCropPanel
          imageUrl={previewUrl}
          geometry={geometry}
          onChange={(update) => setGeometry((g) => ({ ...g, ...update }))}
        />
      )}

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
