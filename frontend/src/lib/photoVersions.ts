import type { Derivative } from '../api/client'

// Thumbnails and previews are made from whichever version is current --
// they're a side effect, not a version of their own -- so only conversions
// from the original and edits count as versions.
const VERSION_KINDS = new Set(['viewable_conversion', 'edit_render'])

export function photoVersions(derivatives: Derivative[] | undefined): Derivative[] {
  return (derivatives ?? []).filter((d) => VERSION_KINDS.has(d.kind))
}

const OP_LABELS: Record<string, string> = {
  rotate: 'rotated',
  crop: 'cropped',
  invert: 'inverted',
  levels: 'levels',
  exposure: 'exposure',
  contrast: 'contrast',
  brightness: 'brightness',
}

function editedWhat(opsJson: string | null): string[] {
  if (!opsJson) return []
  try {
    const ops = JSON.parse(opsJson) as { op: string }[]
    return [...new Set(ops.map((o) => OP_LABELS[o.op] ?? o.op))]
  } catch {
    return []
  }
}

/** "Converted from the original (JPEG)", "Edited: rotated, cropped",
 *  "Restored an earlier version". */
export function versionLabel(version: Derivative): string {
  if (version.kind === 'viewable_conversion') {
    return `Converted from the original (${version.format})`
  }
  const what = editedWhat(version.ops_json)
  return what.length > 0 ? `Edited: ${what.join(', ')}` : 'Restored an earlier version'
}
