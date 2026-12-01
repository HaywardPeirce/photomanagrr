import { Link } from 'react-router-dom'
import { Folder, FolderTree } from 'lucide-react'
import { derivativeFileUrl, type Album } from '../api/client'
import { folderLabel } from '../lib/albumTree'
import { AlbumModeBadge } from './AlbumModeBadge'

/** One album tile, shared by the Albums page and an album's sub-album grid. */
export function AlbumCard({ album }: { album: Album }) {
  return (
    <Link
      to={`/albums/${album.id}`}
      className="overflow-hidden rounded-xl border border-gray-200 transition-shadow hover:border-blue-400 hover:shadow-md dark:border-gray-800 dark:hover:border-blue-500"
    >
      <div className="flex aspect-square items-center justify-center bg-gray-100 dark:bg-gray-900">
        {album.cover_thumbnail_derivative_id ? (
          <img
            src={derivativeFileUrl(album.cover_thumbnail_derivative_id)}
            alt=""
            className="h-full w-full object-cover"
          />
        ) : (
          <Folder className="h-9 w-9 text-gray-300 dark:text-gray-700" strokeWidth={1.5} />
        )}
      </div>
      <div className="p-3">
        <p className="truncate text-sm font-medium text-gray-900 dark:text-gray-100">
          {album.name}
        </p>
        <p className="mt-1 truncate text-xs text-gray-500">
          {album.photo_count} photo(s)
          {album.child_count > 0 && ` · ${album.child_count} album(s)`}
        </p>
        {(album.mode === 'plex_visible' || album.folder_sources.length > 0) && (
          <div className="mt-2 flex items-center gap-1.5">
            <AlbumModeBadge mode={album.mode} />
            {album.folder_sources.length > 0 && (
              <span
                title={`Folder album, from ${album.folder_sources.map(folderLabel).join(', ')}`}
                className="inline-flex shrink-0 items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-800 dark:bg-amber-950 dark:text-amber-300"
              >
                <FolderTree className="h-3 w-3" strokeWidth={2} />
                Folder
              </span>
            )}
          </div>
        )}
      </div>
    </Link>
  )
}
