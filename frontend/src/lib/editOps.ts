// Mirrors app/services/image_service.py's op vocabulary (Phase 7). This is a
// separate, approximate reimplementation for instant client-side preview
// only -- the backend's apply_ops() is always the authoritative source of
// truth for what actually gets saved, and can differ slightly (full
// resolution/bit-depth vs this capped-size 8-bit preview canvas).

export type Channel = 'rgb' | 'r' | 'g' | 'b'

export type EditOp =
  | { op: 'invert' }
  | { op: 'levels'; channel: Channel; black: number; white: number; gamma: number }
  | { op: 'crop'; x: number; y: number; w: number; h: number }
  | { op: 'rotate'; degrees: number }
  | { op: 'exposure'; stops: number }
  | { op: 'contrast'; amount: number }
  | { op: 'brightness'; amount: number }

const CHANNEL_INDEX: Record<'r' | 'g' | 'b', number> = { r: 0, g: 1, b: 2 }

function clamp01(x: number): number {
  return x < 0 ? 0 : x > 1 ? 1 : x
}

/** Applies pixel-value ops (invert/levels/exposure/contrast/brightness) to an
 * ImageData. Crop/rotate are handled separately (they change dimensions) --
 * this is only used for the "Adjust" panel's live preview. */
export function applyPixelOps(source: ImageData, ops: EditOp[]): ImageData {
  const { width, height, data } = source
  const n = width * height
  const buf = new Float32Array(n * 3)
  for (let i = 0; i < n; i++) {
    buf[i * 3] = data[i * 4] / 255
    buf[i * 3 + 1] = data[i * 4 + 1] / 255
    buf[i * 3 + 2] = data[i * 4 + 2] / 255
  }

  for (const op of ops) {
    applyPixelOp(buf, op)
  }

  const out = new Uint8ClampedArray(data.length)
  for (let i = 0; i < n; i++) {
    out[i * 4] = buf[i * 3] * 255
    out[i * 4 + 1] = buf[i * 3 + 1] * 255
    out[i * 4 + 2] = buf[i * 3 + 2] * 255
    out[i * 4 + 3] = data[i * 4 + 3]
  }
  return new ImageData(out, width, height)
}

function applyPixelOp(buf: Float32Array, op: EditOp): void {
  const n = buf.length / 3

  if (op.op === 'invert') {
    for (let i = 0; i < buf.length; i++) buf[i] = 1 - buf[i]
    return
  }

  if (op.op === 'levels') {
    const span = Math.max(op.white - op.black, 1e-6)
    const gamma = op.gamma || 1
    const channels = op.channel === 'rgb' ? [0, 1, 2] : [CHANNEL_INDEX[op.channel]]
    for (let i = 0; i < n; i++) {
      for (const c of channels) {
        const idx = i * 3 + c
        const normalized = clamp01((buf[idx] - op.black) / span)
        buf[idx] = Math.pow(normalized, 1 / gamma)
      }
    }
    return
  }

  if (op.op === 'exposure') {
    const factor = Math.pow(2, op.stops)
    for (let i = 0; i < buf.length; i++) buf[i] = clamp01(buf[i] * factor)
    return
  }

  if (op.op === 'contrast') {
    const factor = 1 + op.amount
    for (let i = 0; i < buf.length; i++) buf[i] = clamp01((buf[i] - 0.5) * factor + 0.5)
    return
  }

  if (op.op === 'brightness') {
    for (let i = 0; i < buf.length; i++) buf[i] = clamp01(buf[i] + op.amount)
    return
  }
  // crop/rotate: no-op here, handled by the Crop & Rotate panel separately.
}
