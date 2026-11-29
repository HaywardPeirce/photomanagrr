import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Folder, Plus } from 'lucide-react'
import { createAlbum, derivativeFileUrl, listAlbums } from '../api/client'
import { AlbumModeBadge } from '../components/AlbumModeBadge'

export function AlbumsPage() {
  const queryClient = useQueryClient()
  const { data: albums, isLoading } = useQuery({ queryKey: ['albums'], queryFn: listAlbums })
  const [createOpen, setCreateOpen] = useState(false)
  const [name, setName] = useState('')
  const [plexAlbum, setPlexAlbum] = useState(false)

  const createMutation = useMutation({
    mutationFn: () => createAlbum(name.trim(), plexAlbum ? 'plex_visible' : 'tool_only'),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['albums'] })
      setCreateOpen(false)
      setName('')
      setPlexAlbum(false)
    },
  })

  return (
    <div className="h-full overflow-auto p-5">
      <div className="mb-5 flex items-center justify-between">
        <h1 className="text-lg font-semibold text-gray-900 dark:text-gray-100">Albums</h1>
        <button
          type="button"
          onClick={() => setCreateOpen(true)}
          className="flex items-center gap-1.5 rounded-lg bg-blue-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-blue-700"
        >
          <Plus className="h-4 w-4" strokeWidth={2} />
          New album
        </button>
      </div>

      {isLoading && <p className="text-sm text-gray-400">Loading…</p>}
      {!isLoading && albums && albums.length === 0 && (
        <p className="text-sm text-gray-400">No albums yet. Create one to get started.</p>
      )}

      <div className="grid grid-cols-2 gap-5 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5">
        {(albums ?? []).map((album) => (
          <Link
            key={album.id}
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
              <div className="mt-1.5 flex items-center justify-between text-xs text-gray-500">
                <span>{album.photo_count} photo(s)</span>
                <AlbumModeBadge mode={album.mode} />
              </div>
            </div>
          </Link>
        ))}
      </div>

      {createOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <div className="w-full max-w-sm rounded-xl bg-white p-6 shadow-xl dark:bg-gray-900">
            <h2 className="mb-4 text-base font-semibold text-gray-900 dark:text-gray-100">
              New album
            </h2>
            <label className="mb-4 block text-sm">
              <span className="mb-1.5 block text-xs font-medium uppercase tracking-wide text-gray-500">
                Name
              </span>
              <input
                type="text"
                autoFocus
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm dark:border-gray-700 dark:bg-gray-800"
              />
            </label>
            <label className="mb-5 flex items-start gap-2.5 text-sm">
              <input
                type="checkbox"
                checked={plexAlbum}
                onChange={(e) => setPlexAlbum(e.target.checked)}
                className="mt-0.5"
              />
              <span>
                Also make this a Plex album
                <span className="block text-xs text-gray-400">
                  Exports symlinks so it shows up as a folder in Plex. Every album is always a
                  photomanagrr album regardless — this can be changed later from the album's
                  settings.
                </span>
              </span>
            </label>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setCreateOpen(false)}
                className="rounded-lg border border-gray-300 px-3.5 py-2 text-sm font-medium hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={!name.trim() || createMutation.isPending}
                onClick={() => createMutation.mutate()}
                className="rounded-lg bg-blue-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50"
              >
                {createMutation.isPending ? 'Creating…' : 'Create'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
