import { useState } from 'react'
import Cropper, { type Area } from 'react-easy-crop'
import { RotateCcw, RotateCw } from 'lucide-react'
import type { EditOp } from '../lib/editOps'

interface PhotoCropRotatePanelProps {
  imageUrl: string
  onOpsChange: (ops: EditOp[]) => void
}

export function PhotoCropRotatePanel({ imageUrl, onOpsChange }: PhotoCropRotatePanelProps) {
  const [crop, setCrop] = useState({ x: 0, y: 0 })
  const [zoom, setZoom] = useState(1)
  const [rotationSteps, setRotationSteps] = useState(0)
  const [cropAreaPercent, setCropAreaPercent] = useState<Area | null>(null)

  function emitOps(area: Area | null, steps: number) {
    const ops: EditOp[] = []
    const normalizedSteps = ((steps % 4) + 4) % 4
    if (normalizedSteps !== 0) {
      ops.push({ op: 'rotate', degrees: normalizedSteps * 90 })
    }
    const isFiniteArea =
      area &&
      Number.isFinite(area.x) &&
      Number.isFinite(area.y) &&
      Number.isFinite(area.width) &&
      Number.isFinite(area.height)
    // react-easy-crop's initial onCropComplete fires even when the user never
    // touched the tool, with a "full frame" area that's off by floating-point
    // noise (e.g. width=0.9999999999999999) rather than exactly 100 -- an
    // epsilon avoids treating that as an intentional crop.
    const EPSILON = 1e-6
    const isMeaningfulCrop =
      isFiniteArea &&
      area &&
      (Math.abs(area.x) > EPSILON ||
        Math.abs(area.y) > EPSILON ||
        Math.abs(area.width - 100) > EPSILON ||
        Math.abs(area.height - 100) > EPSILON)
    if (isMeaningfulCrop && area) {
      ops.push({
        op: 'crop',
        x: area.x / 100,
        y: area.y / 100,
        w: area.width / 100,
        h: area.height / 100,
      })
    }
    onOpsChange(ops)
  }

  function rotate(delta: number) {
    const next = rotationSteps + delta
    setRotationSteps(next)
    emitOps(cropAreaPercent, next)
  }

  return (
    <div className="space-y-5 text-sm">
      <div className="relative h-64 w-full overflow-hidden rounded-xl border border-gray-200 bg-black dark:border-gray-800">
        <Cropper
          image={imageUrl}
          crop={crop}
          zoom={zoom}
          rotation={rotationSteps * 90}
          onCropChange={setCrop}
          onZoomChange={setZoom}
          onCropComplete={(croppedAreaPercent) => {
            setCropAreaPercent(croppedAreaPercent)
            emitOps(croppedAreaPercent, rotationSteps)
          }}
        />
      </div>

      <div className="flex items-center justify-between gap-2">
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => rotate(-1)}
            className="flex items-center gap-1.5 rounded-lg border border-gray-300 px-3.5 py-2 text-xs font-medium hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800"
          >
            <RotateCcw className="h-3.5 w-3.5" strokeWidth={2} />
            Rotate left
          </button>
          <button
            type="button"
            onClick={() => rotate(1)}
            className="flex items-center gap-1.5 rounded-lg border border-gray-300 px-3.5 py-2 text-xs font-medium hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800"
          >
            <RotateCw className="h-3.5 w-3.5" strokeWidth={2} />
            Rotate right
          </button>
        </div>
        <label className="flex items-center gap-2 text-xs text-gray-500">
          Zoom
          <input
            type="range"
            min={1}
            max={3}
            step={0.05}
            value={zoom}
            onChange={(e) => setZoom(Number(e.target.value))}
          />
        </label>
      </div>
      <p className="text-xs text-gray-400">
        Drag to reposition, pinch/scroll to zoom, drag corners to crop.
      </p>
    </div>
  )
}
