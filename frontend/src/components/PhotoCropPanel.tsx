import Cropper from 'react-easy-crop'
import { isCropped, quarterTurns, type CropShape, type EditGeometry } from '../lib/editGeometry'
import { useRotatedImage } from '../lib/useRotatedImage'

interface PhotoCropPanelProps {
  imageUrl: string
  geometry: EditGeometry
  onChange: (update: Partial<EditGeometry>) => void
}

const SHAPES: { key: CropShape; label: string; ratio?: number }[] = [
  { key: 'original', label: 'Original' },
  { key: 'square', label: 'Square', ratio: 1 },
  { key: '4:3', label: '4:3', ratio: 4 / 3 },
  { key: '3:2', label: '3:2', ratio: 3 / 2 },
  { key: '16:9', label: '16:9', ratio: 16 / 9 },
]

/** Crops the (already rotated) photo. The frame starts at the photo's own
 *  shape, so it isn't cropped until you zoom in or pick another shape. */
export function PhotoCropPanel({ imageUrl, geometry, onChange }: PhotoCropPanelProps) {
  // The cropper gets the photo already rotated (its own rotation support
  // sizes the photo before turning it), and the size is needed before it
  // mounts: it reports a cropped area as soon as it renders, which must be
  // full frame by default.
  const rotated = useRotatedImage(imageUrl, quarterTurns(geometry.rotationSteps))
  if (!rotated) return <p className="text-sm text-gray-400">Loading…</p>

  const { width, height } = rotated
  const ratio = SHAPES.find((s) => s.key === geometry.shape)?.ratio
  // Shapes follow the photo's orientation: 4:3 on a portrait photo is 3:4.
  const aspect = ratio === undefined ? width / height : width >= height ? ratio : 1 / ratio

  return (
    <div className="space-y-5 text-sm">
      <div className="relative h-64 w-full overflow-hidden rounded-xl border border-gray-200 bg-black dark:border-gray-800">
        <Cropper
          image={rotated.url}
          crop={geometry.position}
          zoom={geometry.zoom}
          aspect={aspect}
          onCropChange={(position) => onChange({ position })}
          onZoomChange={(zoom) => onChange({ zoom })}
          onCropComplete={(area) => onChange({ area })}
        />
      </div>

      <div className="flex flex-wrap gap-1.5">
        {SHAPES.map((shape) => (
          <button
            key={shape.key}
            type="button"
            onClick={() => onChange({ shape: shape.key })}
            className={`rounded-lg px-3 py-1.5 text-xs font-medium ${
              geometry.shape === shape.key
                ? 'bg-gray-900 text-white dark:bg-gray-100 dark:text-gray-900'
                : 'border border-gray-300 hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800'
            }`}
          >
            {shape.label}
          </button>
        ))}
      </div>

      <div className="flex items-center justify-between gap-2">
        <label className="flex items-center gap-2 text-xs text-gray-500">
          Zoom
          <input
            type="range"
            min={1}
            max={3}
            step={0.05}
            value={geometry.zoom}
            onChange={(e) => onChange({ zoom: Number(e.target.value) })}
          />
        </label>
        <button
          type="button"
          disabled={!isCropped(geometry.area) && geometry.shape === 'original'}
          onClick={() => onChange({ shape: 'original', position: { x: 0, y: 0 }, zoom: 1 })}
          className="rounded-lg border border-gray-300 px-3 py-1.5 text-xs font-medium hover:bg-gray-50 disabled:opacity-50 dark:border-gray-700 dark:hover:bg-gray-800"
        >
          Reset crop
        </button>
      </div>
      <p className="text-xs text-gray-400">
        Zoom in or pick a shape, then drag the photo to choose what stays in the frame.
      </p>
    </div>
  )
}
