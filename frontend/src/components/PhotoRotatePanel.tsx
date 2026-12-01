import { RotateCcw, RotateCw } from 'lucide-react'
import { isCropped, quarterTurns, type EditGeometry } from '../lib/editGeometry'
import { useRotatedImage } from '../lib/useRotatedImage'

interface PhotoRotatePanelProps {
  imageUrl: string
  geometry: EditGeometry
  onRotate: (steps: number) => void
}

/** Turns the whole photo in quarter turns. Nothing is cut off. */
export function PhotoRotatePanel({ imageUrl, geometry, onRotate }: PhotoRotatePanelProps) {
  const rotated = useRotatedImage(imageUrl, quarterTurns(geometry.rotationSteps))

  const button =
    'flex items-center gap-1.5 rounded-lg border border-gray-300 px-3.5 py-2 text-xs font-medium hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800'

  return (
    <div className="space-y-5 text-sm">
      <div className="flex h-64 w-full items-center justify-center overflow-hidden rounded-xl border border-gray-200 bg-black dark:border-gray-800">
        {rotated && <img src={rotated.url} alt="" className="max-h-full max-w-full" />}
      </div>
      <div className="flex gap-2">
        <button type="button" onClick={() => onRotate(geometry.rotationSteps - 1)} className={button}>
          <RotateCcw className="h-3.5 w-3.5" strokeWidth={2} />
          Rotate left
        </button>
        <button type="button" onClick={() => onRotate(geometry.rotationSteps + 1)} className={button}>
          <RotateCw className="h-3.5 w-3.5" strokeWidth={2} />
          Rotate right
        </button>
      </div>
      {isCropped(geometry.area) && (
        <p className="text-xs text-gray-400">Rotating clears the crop you set.</p>
      )}
    </div>
  )
}
