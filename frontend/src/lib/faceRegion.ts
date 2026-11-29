// Normalized 0..1 photo-space coordinates, same convention as the crop edit
// op (see editOps.ts's 'crop' and the backend's image_service._apply_crop).

export interface NormalizedRegion {
  x: number
  y: number
  w: number
  h: number
}

function clamp01(n: number): number {
  return Math.min(1, Math.max(0, n))
}

/** Converts a mouse-drag rectangle (in client pixels) plus the image's
 * current rendered bounding rect into a clamped 0..1 normalized region.
 * Clamping handles a drag that starts/ends outside the image's rendered
 * bounds (e.g. the letterboxed area around an object-contain image). */
export function clientRectToNormalized(
  startClientX: number,
  startClientY: number,
  endClientX: number,
  endClientY: number,
  imageRect: DOMRect,
): NormalizedRegion {
  const x0 = clamp01((Math.min(startClientX, endClientX) - imageRect.left) / imageRect.width)
  const y0 = clamp01((Math.min(startClientY, endClientY) - imageRect.top) / imageRect.height)
  const x1 = clamp01((Math.max(startClientX, endClientX) - imageRect.left) / imageRect.width)
  const y1 = clamp01((Math.max(startClientY, endClientY) - imageRect.top) / imageRect.height)
  return { x: x0, y: y0, w: Math.max(0, x1 - x0), h: Math.max(0, y1 - y0) }
}

/** Converts a normalized region into CSS percent left/top/width/height, for
 * an absolutely positioned overlay box. Percent-of-parent tracks the
 * image's rendered size automatically on resize -- the overlay's positioned
 * parent must exactly hug the <img>'s rendered box for this to line up. */
export function normalizedToPercentStyle(region: NormalizedRegion): {
  left: string
  top: string
  width: string
  height: string
} {
  return {
    left: `${region.x * 100}%`,
    top: `${region.y * 100}%`,
    width: `${region.w * 100}%`,
    height: `${region.h * 100}%`,
  }
}
