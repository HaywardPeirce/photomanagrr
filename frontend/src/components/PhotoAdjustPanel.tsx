import { useEffect, useRef, useState } from 'react'
import { applyPixelOps, type Channel, type EditOp } from '../lib/editOps'

interface PhotoAdjustPanelProps {
  imageUrl: string
  onOpsChange: (ops: EditOp[]) => void
}

const WORKING_DIM = 800
const CHANNELS: Channel[] = ['rgb', 'r', 'g', 'b']
const DEFAULT_LEVELS = { black: 0, white: 1, gamma: 1 }

export function PhotoAdjustPanel({ imageUrl, onOpsChange }: PhotoAdjustPanelProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const sourceDataRef = useRef<ImageData | null>(null)

  const [invert, setInvert] = useState(false)
  const [activeChannel, setActiveChannel] = useState<Channel>('rgb')
  const [levels, setLevels] = useState<Record<Channel, typeof DEFAULT_LEVELS>>({
    rgb: { ...DEFAULT_LEVELS },
    r: { ...DEFAULT_LEVELS },
    g: { ...DEFAULT_LEVELS },
    b: { ...DEFAULT_LEVELS },
  })
  const [exposure, setExposure] = useState(0)
  const [contrast, setContrast] = useState(0)
  const [brightness, setBrightness] = useState(0)
  const [showBefore, setShowBefore] = useState(false)
  const [loaded, setLoaded] = useState(false)

  useEffect(() => {
    setLoaded(false)
    const img = new Image()
    img.onload = () => {
      const scale = Math.min(1, WORKING_DIM / Math.max(img.width, img.height))
      const w = Math.max(1, Math.round(img.width * scale))
      const h = Math.max(1, Math.round(img.height * scale))
      const canvas = canvasRef.current
      if (!canvas) return
      canvas.width = w
      canvas.height = h
      const ctx = canvas.getContext('2d')
      if (!ctx) return
      ctx.drawImage(img, 0, 0, w, h)
      sourceDataRef.current = ctx.getImageData(0, 0, w, h)
      setLoaded(true)
    }
    img.src = imageUrl
  }, [imageUrl])

  function buildOps(): EditOp[] {
    const ops: EditOp[] = []
    if (invert) ops.push({ op: 'invert' })
    for (const channel of CHANNELS) {
      const l = levels[channel]
      if (l.black !== 0 || l.white !== 1 || l.gamma !== 1) {
        ops.push({ op: 'levels', channel, black: l.black, white: l.white, gamma: l.gamma })
      }
    }
    if (exposure !== 0) ops.push({ op: 'exposure', stops: exposure })
    if (contrast !== 0) ops.push({ op: 'contrast', amount: contrast })
    if (brightness !== 0) ops.push({ op: 'brightness', amount: brightness })
    return ops
  }

  useEffect(() => {
    if (!loaded) return
    const canvas = canvasRef.current
    const source = sourceDataRef.current
    if (!canvas || !source) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    const ops = buildOps()
    onOpsChange(ops)

    if (showBefore || ops.length === 0) {
      ctx.putImageData(source, 0, 0)
      return
    }
    ctx.putImageData(applyPixelOps(source, ops), 0, 0)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loaded, invert, levels, exposure, contrast, brightness, showBefore])

  function updateLevel(field: keyof typeof DEFAULT_LEVELS, value: number) {
    setLevels((prev) => ({ ...prev, [activeChannel]: { ...prev[activeChannel], [field]: value } }))
  }

  const currentLevels = levels[activeChannel]

  return (
    <div className="space-y-5 text-sm">
      {/* Same fixed-height frame as Rotate and Crop: tall photos shrink to
          fit rather than pushing the controls below out of view. */}
      <div className="flex h-64 w-full items-center justify-center overflow-hidden rounded-xl border border-gray-200 bg-black dark:border-gray-800">
        <canvas ref={canvasRef} className="max-h-full max-w-full" />
      </div>

      <div className="flex items-center justify-between">
        <button
          type="button"
          onClick={() => setInvert((v) => !v)}
          className={`rounded-lg px-3.5 py-2 text-xs font-medium ${
            invert
              ? 'bg-blue-600 text-white'
              : 'border border-gray-300 hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800'
          }`}
        >
          Invert (negative)
        </button>
        <button
          type="button"
          onMouseDown={() => setShowBefore(true)}
          onMouseUp={() => setShowBefore(false)}
          onMouseLeave={() => setShowBefore(false)}
          onTouchStart={() => setShowBefore(true)}
          onTouchEnd={() => setShowBefore(false)}
          className="rounded-lg border border-gray-300 px-3.5 py-2 text-xs font-medium hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800"
        >
          Hold for before
        </button>
      </div>

      <div>
        <p className="mb-2 text-xs font-medium uppercase tracking-wide text-gray-500">
          Levels (color-cast / fade correction)
        </p>
        <div className="mb-3 flex gap-1.5">
          {CHANNELS.map((channel) => (
            <button
              key={channel}
              type="button"
              onClick={() => setActiveChannel(channel)}
              className={`rounded-md px-2.5 py-1 text-xs font-medium uppercase ${
                activeChannel === channel
                  ? 'bg-gray-900 text-white dark:bg-gray-100 dark:text-gray-900'
                  : 'border border-gray-300 hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800'
              }`}
            >
              {channel}
            </button>
          ))}
        </div>
        <label className="mb-2 block">
          <span className="flex justify-between text-xs text-gray-500">
            <span>Black point</span>
            <span>{currentLevels.black.toFixed(2)}</span>
          </span>
          <input
            type="range"
            min={0}
            max={0.9}
            step={0.01}
            value={currentLevels.black}
            onChange={(e) => updateLevel('black', Number(e.target.value))}
            className="w-full"
          />
        </label>
        <label className="mb-2 block">
          <span className="flex justify-between text-xs text-gray-500">
            <span>White point</span>
            <span>{currentLevels.white.toFixed(2)}</span>
          </span>
          <input
            type="range"
            min={0.1}
            max={1}
            step={0.01}
            value={currentLevels.white}
            onChange={(e) => updateLevel('white', Number(e.target.value))}
            className="w-full"
          />
        </label>
        <label className="block">
          <span className="flex justify-between text-xs text-gray-500">
            <span>Gamma</span>
            <span>{currentLevels.gamma.toFixed(2)}</span>
          </span>
          <input
            type="range"
            min={0.3}
            max={3}
            step={0.05}
            value={currentLevels.gamma}
            onChange={(e) => updateLevel('gamma', Number(e.target.value))}
            className="w-full"
          />
        </label>
      </div>

      <div>
        <p className="mb-2 text-xs font-medium uppercase tracking-wide text-gray-500">Exposure / contrast</p>
        <label className="mb-2 block">
          <span className="flex justify-between text-xs text-gray-500">
            <span>Exposure (stops)</span>
            <span>{exposure.toFixed(1)}</span>
          </span>
          <input
            type="range"
            min={-2}
            max={2}
            step={0.1}
            value={exposure}
            onChange={(e) => setExposure(Number(e.target.value))}
            className="w-full"
          />
        </label>
        <label className="mb-2 block">
          <span className="flex justify-between text-xs text-gray-500">
            <span>Contrast</span>
            <span>{contrast.toFixed(2)}</span>
          </span>
          <input
            type="range"
            min={-1}
            max={1}
            step={0.05}
            value={contrast}
            onChange={(e) => setContrast(Number(e.target.value))}
            className="w-full"
          />
        </label>
        <label className="block">
          <span className="flex justify-between text-xs text-gray-500">
            <span>Brightness</span>
            <span>{brightness.toFixed(2)}</span>
          </span>
          <input
            type="range"
            min={-0.5}
            max={0.5}
            step={0.02}
            value={brightness}
            onChange={(e) => setBrightness(Number(e.target.value))}
            className="w-full"
          />
        </label>
      </div>
    </div>
  )
}
