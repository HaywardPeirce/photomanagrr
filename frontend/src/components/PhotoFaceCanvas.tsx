import { useRef, useState } from 'react'
import { derivativeFileUrl, type Photo } from '../api/client'
import { clientRectToNormalized, normalizedToPercentStyle, type NormalizedRegion } from '../lib/faceRegion'

interface PhotoFaceCanvasProps {
  photo: Photo
  /** Show this version instead of the current one. Face boxes are hidden
   *  then: they were drawn on the current version. */
  versionId?: number | null
  drawingEnabled: boolean
  onRegionDrawn: (region: NormalizedRegion) => void
}

interface DragPoint {
  x: number
  y: number
}

/** Replaces the plain <img> in the main photo view with the same image plus
 * a labeled-box overlay for each tagged person who has a region, and (when
 * drawingEnabled) a click-drag-to-draw interaction for placing a new one.
 * The wrapping div is `relative` with no explicit size, so it hugs the
 * <img>'s own rendered box exactly (the max sizes, in container units of
 * the photo pane, size the <img> element itself to the content, no
 * letterboxing gap) -- that's what makes percent-based overlay positioning
 * line up. Percent max sizes wouldn't work: the wrapper's height is auto. */
export function PhotoFaceCanvas({
  photo,
  versionId,
  drawingEnabled: drawingAllowed,
  onRegionDrawn,
}: PhotoFaceCanvasProps) {
  const drawingEnabled = drawingAllowed && !versionId
  const imgRef = useRef<HTMLImageElement>(null)
  const [dragStart, setDragStart] = useState<DragPoint | null>(null)
  const [dragCurrent, setDragCurrent] = useState<DragPoint | null>(null)

  if (!photo.current_derivative_id) return null

  function handlePointerDown(e: React.PointerEvent<HTMLDivElement>) {
    if (!drawingEnabled) return
    e.currentTarget.setPointerCapture(e.pointerId)
    setDragStart({ x: e.clientX, y: e.clientY })
    setDragCurrent({ x: e.clientX, y: e.clientY })
  }

  function handlePointerMove(e: React.PointerEvent<HTMLDivElement>) {
    if (!dragStart) return
    setDragCurrent({ x: e.clientX, y: e.clientY })
  }

  function handlePointerUp(e: React.PointerEvent<HTMLDivElement>) {
    if (!dragStart || !imgRef.current) {
      setDragStart(null)
      setDragCurrent(null)
      return
    }
    const rect = imgRef.current.getBoundingClientRect()
    const region = clientRectToNormalized(dragStart.x, dragStart.y, e.clientX, e.clientY, rect)
    setDragStart(null)
    setDragCurrent(null)
    // Ignore accidental clicks / near-zero drags.
    if (region.w > 0.01 && region.h > 0.01) onRegionDrawn(region)
  }

  const liveRegion =
    dragStart && dragCurrent && imgRef.current
      ? clientRectToNormalized(
          dragStart.x,
          dragStart.y,
          dragCurrent.x,
          dragCurrent.y,
          imgRef.current.getBoundingClientRect(),
        )
      : null

  const taggedWithRegion = versionId ? [] : (photo.people ?? []).filter((p) => p.region_x != null)

  return (
    <div
      className="relative"
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
      style={{ cursor: drawingEnabled ? 'crosshair' : 'default', touchAction: drawingEnabled ? 'none' : 'auto' }}
    >
      <img
        ref={imgRef}
        src={derivativeFileUrl(versionId ?? photo.current_derivative_id)}
        alt={photo.relative_path}
        className="max-h-[100cqh] max-w-[100cqw] object-contain"
        draggable={false}
      />
      {taggedWithRegion.map((person) => (
        <div
          key={person.id}
          className="pointer-events-none absolute border-2 border-purple-400"
          style={normalizedToPercentStyle({
            x: person.region_x!,
            y: person.region_y!,
            w: person.region_w!,
            h: person.region_h!,
          })}
        >
          <span className="absolute -top-5 left-0 whitespace-nowrap rounded bg-purple-400 px-1.5 py-0.5 text-[10px] font-medium text-black">
            {person.name}
          </span>
        </div>
      ))}
      {liveRegion && (
        <div
          className="pointer-events-none absolute border-2 border-dashed border-white"
          style={normalizedToPercentStyle(liveRegion)}
        />
      )}
    </div>
  )
}
