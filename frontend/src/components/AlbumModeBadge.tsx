import type { AlbumMode } from '../api/client'

interface AlbumModeBadgeProps {
  mode: AlbumMode
}

// Every album is fundamentally a photomanagrr entity -- Plex visibility is
// an optional add-on flag, not a mutually exclusive alternative -- so this
// always shows the base badge and layers a second one on top when relevant,
// rather than picking between two either/or labels.
export function AlbumModeBadge({ mode }: AlbumModeBadgeProps) {
  return (
    <span className="inline-flex shrink-0 items-center gap-1">
      <span className="rounded-full bg-gray-100 px-2 py-0.5 text-xs font-medium text-gray-600 dark:bg-gray-800 dark:text-gray-300">
        Photomanagrr
      </span>
      {mode === 'plex_visible' && (
        <span className="rounded-full bg-green-100 px-2 py-0.5 text-xs font-medium text-green-700 dark:bg-green-950 dark:text-green-300">
          Plex
        </span>
      )}
    </span>
  )
}
