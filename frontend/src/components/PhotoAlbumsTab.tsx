import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  addPhotosToAlbum,
  listAlbums,
  listPhotoAlbums,
  removePhotosFromAlbum,
} from '../api/client'
import { AlbumModeBadge } from './AlbumModeBadge'
import { albumPath, sortByPath } from '../lib/albumTree'

interface PhotoAlbumsTabProps {
  photoId: number
}

export function PhotoAlbumsTab({ photoId }: PhotoAlbumsTabProps) {
  const queryClient = useQueryClient()
  const { data: allAlbums } = useQuery({ queryKey: ['albums'], queryFn: listAlbums })
  const { data: memberAlbums, isLoading } = useQuery({
    queryKey: ['photo-albums', photoId],
    queryFn: () => listPhotoAlbums(photoId),
  })

  function invalidate() {
    queryClient.invalidateQueries({ queryKey: ['photo-albums', photoId] })
    queryClient.invalidateQueries({ queryKey: ['albums'] })
    queryClient.invalidateQueries({ queryKey: ['album-photos'] })
  }

  const addMutation = useMutation({
    mutationFn: (albumId: number) => addPhotosToAlbum(albumId, [photoId]),
    onSuccess: invalidate,
  })
  const removeMutation = useMutation({
    mutationFn: (albumId: number) => removePhotosFromAlbum(albumId, [photoId]),
    onSuccess: invalidate,
  })

  if (isLoading) return <p className="text-sm text-gray-400">Loading…</p>

  const memberIds = new Set((memberAlbums ?? []).map((a) => a.id))

  return (
    <div className="space-y-2">
      {(!allAlbums || allAlbums.length === 0) && (
        <div className="rounded-xl border border-dashed border-gray-300 p-5 text-center dark:border-gray-700">
          <p className="mb-3 text-sm text-gray-400">No albums yet.</p>
          <Link
            to="/albums"
            className="inline-block rounded-lg bg-blue-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-blue-700"
          >
            Go to Albums
          </Link>
        </div>
      )}
      {sortByPath(allAlbums ?? []).map((album) => {
        const isMember = memberIds.has(album.id)
        return (
          <label
            key={album.id}
            className="flex items-center justify-between rounded-lg border border-gray-200 px-3.5 py-2.5 text-sm dark:border-gray-800"
          >
            <span className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={isMember}
                onChange={() =>
                  isMember ? removeMutation.mutate(album.id) : addMutation.mutate(album.id)
                }
              />
              {albumPath(album)}
            </span>
            <AlbumModeBadge mode={album.mode} />
          </label>
        )
      })}
    </div>
  )
}
