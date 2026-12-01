import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { addPhotosToAlbum, createAlbum, listAlbums } from '../api/client'
import { AlbumModeBadge } from './AlbumModeBadge'
import { albumPath, sortByPath } from '../lib/albumTree'

interface AddToAlbumModalProps {
  photoIds: number[]
  onClose: () => void
}

export function AddToAlbumModal({ photoIds, onClose }: AddToAlbumModalProps) {
  const queryClient = useQueryClient()
  const { data: albums } = useQuery({ queryKey: ['albums'], queryFn: listAlbums })
  const [newAlbumName, setNewAlbumName] = useState('')

  const addMutation = useMutation({
    mutationFn: (albumId: number) => addPhotosToAlbum(albumId, photoIds),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['albums'] })
      queryClient.invalidateQueries({ queryKey: ['album-photos'] })
      onClose()
    },
  })

  const createAndAddMutation = useMutation({
    mutationFn: async () => {
      const album = await createAlbum(newAlbumName.trim())
      return addPhotosToAlbum(album.id, photoIds)
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['albums'] })
      onClose()
    },
  })

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
      <div className="w-full max-w-sm rounded-xl bg-white p-6 shadow-xl dark:bg-gray-900">
        <h2 className="mb-4 text-base font-semibold text-gray-900 dark:text-gray-100">
          Add {photoIds.length} photo(s) to album
        </h2>

        {albums && albums.length > 0 && (
          <div className="mb-4 max-h-48 space-y-0.5 overflow-auto">
            {sortByPath(albums).map((album) => (
              <button
                key={album.id}
                type="button"
                disabled={addMutation.isPending}
                onClick={() => addMutation.mutate(album.id)}
                className="flex w-full items-center justify-between rounded-lg px-3 py-2 text-left text-sm hover:bg-gray-100 disabled:opacity-50 dark:hover:bg-gray-800"
              >
                <span className="truncate">{albumPath(album)}</span>
                <AlbumModeBadge mode={album.mode} />
              </button>
            ))}
          </div>
        )}

        <div className="flex gap-2 border-t border-gray-200 pt-5 dark:border-gray-800">
          <input
            type="text"
            placeholder="New album name…"
            value={newAlbumName}
            onChange={(e) => setNewAlbumName(e.target.value)}
            className="flex-1 rounded-lg border border-gray-300 px-3 py-2 text-sm dark:border-gray-700 dark:bg-gray-800"
          />
          <button
            type="button"
            disabled={!newAlbumName.trim() || createAndAddMutation.isPending}
            onClick={() => createAndAddMutation.mutate()}
            className="rounded-lg bg-blue-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50"
          >
            Create
          </button>
        </div>

        <div className="mt-4 flex justify-end">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-gray-300 px-3.5 py-2 text-sm font-medium hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800"
          >
            Cancel
          </button>
        </div>
      </div>
    </div>
  )
}
