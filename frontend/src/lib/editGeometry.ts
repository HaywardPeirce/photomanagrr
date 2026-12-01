import type { Area } from 'react-easy-crop'
import type { EditOp } from './editOps'

export type CropShape = 'original' | 'square' | '4:3' | '3:2' | '16:9'

/** Rotate and crop settings, held by the Edit tab so switching between its
 *  panels doesn't lose them. The crop applies to the rotated photo. */
export interface EditGeometry {
  /** Quarter turns clockwise. */
  rotationSteps: number
  shape: CropShape
  position: { x: number; y: number }
  zoom: number
  /** react-easy-crop's cropped area, in percent of the rotated photo. */
  area: Area | null
}

export const NO_GEOMETRY: EditGeometry = {
  rotationSteps: 0,
  shape: 'original',
  position: { x: 0, y: 0 },
  zoom: 1,
  area: null,
}

export function quarterTurns(steps: number): number {
  return ((steps % 4) + 4) % 4
}

// react-easy-crop reports a full-frame area with floating-point noise
// (e.g. width=99.99999999), so "uncropped" allows a small tolerance.
const TOLERANCE_PERCENT = 0.01

export function isCropped(area: Area | null): area is Area {
  if (!area || ![area.x, area.y, area.width, area.height].every(Number.isFinite)) return false
  return (
    Math.abs(area.x) > TOLERANCE_PERCENT ||
    Math.abs(area.y) > TOLERANCE_PERCENT ||
    Math.abs(area.width - 100) > TOLERANCE_PERCENT ||
    Math.abs(area.height - 100) > TOLERANCE_PERCENT
  )
}

/** Rotate first, then crop, matching the order the backend replays. */
export function geometryOps(geometry: EditGeometry): EditOp[] {
  const ops: EditOp[] = []
  const turns = quarterTurns(geometry.rotationSteps)
  if (turns !== 0) ops.push({ op: 'rotate', degrees: turns * 90 })
  if (isCropped(geometry.area)) {
    const { x, y, width, height } = geometry.area
    ops.push({ op: 'crop', x: x / 100, y: y / 100, w: width / 100, h: height / 100 })
  }
  return ops
}
