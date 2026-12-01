import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ListTree, Plus } from 'lucide-react'
import { createAlbum, listAlbums } from '../api/client'
import { AlbumCard } from '../components/AlbumCard'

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
        <div className="flex items-center gap-2">
          <Link
            to="/settings/folders"
            className="flex items-center gap-1.5 rounded-lg border border-gray-300 px-3.5 py-2 text-sm font-medium hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800"
          >
            <ListTree className="h-4 w-4" strokeWidth={2} />
            Organize
          </Link>
          <button
            type="button"
            onClick={() => setCreateOpen(true)}
            className="flex items-center gap-1.5 rounded-lg bg-blue-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-blue-700"
          >
            <Plus className="h-4 w-4" strokeWidth={2} />
            New album
          </button>
        </div>
      </div>

      {isLoading && <p className="text-sm text-gray-400">Loading…</p>}
      {!isLoading && albums && albums.length === 0 && (
        <p className="text-sm text-gray-400">No albums yet. Create one to get started.</p>
      )}

      {!isLoading && albums && albums.length === 0 && (
        <p className="mt-2 text-xs text-gray-400">
          To make albums from your library's folders automatically, see{' '}
          <Link to="/settings/folders" className="text-blue-600 hover:underline dark:text-blue-400">
            Settings → Folder albums
          </Link>
          .
        </p>
      )}

      {/* Sub-albums are reached through their parent, like folders. */}
      <div className="grid grid-cols-2 gap-5 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5">
        {(albums ?? [])
          .filter((album) => album.parent_id === null)
          .map((album) => (
            <AlbumCard key={album.id} album={album} />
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
