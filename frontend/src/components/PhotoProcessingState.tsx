import { AlertTriangle, Loader2 } from 'lucide-react'
import type { Photo } from '../api/client'
import { isPhotoProcessing } from '../lib/photoProcessing'

function processingLabel(photo: Photo): string {
  if (photo.processing_status === 'pending') return 'Waiting to convert…'
  return photo.processing_stage === 'convert' ? 'Converting…' : 'Processing…'
}

interface PhotoProcessingOverlayProps {
  photo: Photo
  /** Whether an earlier image is showing underneath (old thumbnail/viewable). */
  hasImage: boolean
  /** Grid tiles are small on a light tile; the detail view is larger, on
   *  black, and spells out the hint. */
  size?: 'tile' | 'detail'
}

/** Covers a photo's image area while the server is still processing it, or
 *  marks it failed. Renders nothing for ready photos. Sits over whatever is
 *  underneath (the old thumbnail during a re-convert, or the empty tile). */
export function PhotoProcessingOverlay({
  photo,
  hasImage,
  size = 'tile',
}: PhotoProcessingOverlayProps) {
  const iconClass = size === 'tile' ? 'h-7 w-7' : 'h-12 w-12'
  const scrim =
    size === 'tile'
      ? 'bg-gray-100/80 text-gray-500 dark:bg-gray-900/80 dark:text-gray-400'
      : 'bg-black/60 text-gray-300'

  if (isPhotoProcessing(photo)) {
    return (
      <div
        className={`absolute inset-0 flex flex-col items-center justify-center gap-2 ${scrim}`}
      >
        <Loader2 className={`${iconClass} animate-spin`} strokeWidth={1.75} />
        <span className={size === 'tile' ? 'text-xs font-medium' : 'text-sm font-medium'}>
          {processingLabel(photo)}
        </span>
      </div>
    )
  }

  if (photo.processing_status === 'failed') {
    const hint = photo.processing_error ?? 'Processing failed.'
    // With an earlier image still showing, a corner badge is enough; with
    // nothing to show, fill the space.
    if (hasImage) {
      return (
        <span
          title={hint}
          className="absolute left-2 top-2 rounded-full bg-red-600 p-1 text-white shadow"
        >
          <AlertTriangle className="h-3.5 w-3.5" strokeWidth={2.25} />
        </span>
      )
    }
    return (
      <div
        title={hint}
        className="absolute inset-0 flex flex-col items-center justify-center gap-2 px-3 text-center text-red-600 dark:text-red-400"
      >
        <AlertTriangle className={iconClass} strokeWidth={1.75} />
        <span className={size === 'tile' ? 'text-xs font-medium' : 'text-sm font-medium'}>
          Conversion failed
        </span>
        {size === 'detail' && <span className="max-w-sm text-sm text-red-300">{hint}</span>}
      </div>
    )
  }

  return null
}
