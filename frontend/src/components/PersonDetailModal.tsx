import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, X } from 'lucide-react'
import {
  getPerson,
  listPhotos,
  renamePerson,
  setProfilePhoto,
  updatePersonNotes,
} from '../api/client'
import { EntityActivity } from './ActivityList'
import { PhotoGrid } from './PhotoGrid'
import { PersonAvatar } from './PersonAvatar'
import { ProfilePictureModal } from './ProfilePictureModal'

interface PersonDetailModalProps {
  personId: number
  onClose: () => void
}

export function PersonDetailModal({ personId, onClose }: PersonDetailModalProps) {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [nameDraft, setNameDraft] = useState('')
  const [notesDraft, setNotesDraft] = useState('')
  const [pickingPicture, setPickingPicture] = useState(false)

  useEffect(() => {
    function handleKey(e: KeyboardEvent) {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', handleKey)
    return () => window.removeEventListener('keydown', handleKey)
  }, [onClose])

  const { data: person, isLoading } = useQuery({
    queryKey: ['person', personId],
    queryFn: () => getPerson(personId),
  })

  useEffect(() => {
    if (person) {
      setNameDraft(person.name)
      setNotesDraft(person.notes ?? '')
    }
  }, [person])

  const { data: photosData } = useQuery({
    queryKey: ['photos', 'person-preview', personId],
    queryFn: () => listPhotos({ person: [personId], page_size: 24 }),
  })

  function invalidate() {
    queryClient.invalidateQueries({ queryKey: ['person', personId] })
    queryClient.invalidateQueries({ queryKey: ['people'] })
  }

  const renameMutation = useMutation({
    mutationFn: (name: string) => renamePerson(personId, name),
    onSuccess: invalidate,
  })
  const notesMutation = useMutation({
    mutationFn: (notes: string) => updatePersonNotes(personId, notes),
    onSuccess: invalidate,
  })
  const pictureMutation = useMutation({
    mutationFn: (photoId: number | null) => setProfilePhoto(personId, photoId),
    onSuccess: () => {
      invalidate()
      setPickingPicture(false)
    },
  })

  const photos = photosData?.items ?? []
  const totalPhotoCount = person?.photo_count ?? 0

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
      onClick={onClose}
    >
      <div
        className="flex h-[80vh] w-full max-w-2xl flex-col rounded-xl bg-white shadow-xl dark:bg-gray-900"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex shrink-0 items-center justify-between border-b border-gray-200 px-5 py-4 dark:border-gray-800">
          <h2 className="text-base font-semibold text-gray-900 dark:text-gray-100">Person</h2>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-gray-500 hover:bg-gray-100 dark:hover:bg-gray-800"
            aria-label="Close"
          >
            <X className="h-4 w-4" strokeWidth={2} />
          </button>
        </div>

        <div className="min-h-0 flex-1 overflow-auto p-5">
          {isLoading && <p className="text-sm text-gray-400">Loading…</p>}
          {person && (
            <div className="space-y-6 text-sm">
              <div className="flex items-center gap-4">
                <div className="flex shrink-0 flex-col items-center gap-1.5">
                  <PersonAvatar url={person.profile_picture_url} size="lg" />
                  {person.faces.length > 0 && (
                    <button
                      type="button"
                      onClick={() => setPickingPicture(true)}
                      className="text-xs font-medium text-blue-600 hover:underline dark:text-blue-400"
                    >
                      Change
                    </button>
                  )}
                </div>
                <div className="min-w-0 flex-1">
                  <label className="block">
                    <span className="mb-1.5 block text-xs font-medium uppercase tracking-wide text-gray-500">
                      Name
                    </span>
                    <input
                      type="text"
                      value={nameDraft}
                      onChange={(e) => setNameDraft(e.target.value)}
                      onBlur={() =>
                        nameDraft.trim() &&
                        nameDraft !== person.name &&
                        renameMutation.mutate(nameDraft.trim())
                      }
                      className="w-full rounded-lg border border-gray-300 px-3 py-2 text-lg font-semibold dark:border-gray-700 dark:bg-gray-800"
                    />
                  </label>
                  {person.faces.length === 0 && (
                    <p className="mt-1.5 text-xs text-gray-400">
                      Draw a box around their face on a photo's Faces tab to give them a profile
                      picture.
                    </p>
                  )}
                </div>
              </div>

              <label className="block">
                <span className="mb-1.5 block text-xs font-medium uppercase tracking-wide text-gray-500">
                  Notes
                </span>
                <textarea
                  value={notesDraft}
                  onChange={(e) => setNotesDraft(e.target.value)}
                  onBlur={() =>
                    notesDraft !== (person.notes ?? '') && notesMutation.mutate(notesDraft)
                  }
                  rows={2}
                  placeholder="Nothing yet."
                  className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm dark:border-gray-700 dark:bg-gray-800"
                />
              </label>

              <div>
                <span className="mb-1.5 block text-xs font-medium uppercase tracking-wide text-gray-500">
                  Albums
                </span>
                {person.albums.length === 0 ? (
                  <p className="text-xs text-gray-400">
                    None of their tagged photos are in an album yet.
                  </p>
                ) : (
                  <div className="flex flex-wrap gap-1.5">
                    {person.albums.map((album) => (
                      <Link
                        key={album.id}
                        to={`/albums/${album.id}`}
                        className="rounded-full bg-gray-100 px-3 py-1 text-xs font-medium text-gray-700 hover:bg-gray-200 dark:bg-gray-800 dark:text-gray-300 dark:hover:bg-gray-700"
                      >
                        {album.name}
                      </Link>
                    ))}
                  </div>
                )}
              </div>

              <div>
                <div className="mb-2.5 flex items-center justify-between">
                  <span className="text-xs font-medium uppercase tracking-wide text-gray-500">
                    Photos ({totalPhotoCount})
                  </span>
                  <Link
                    to={`/library?person=${personId}`}
                    className="flex items-center gap-1 text-xs font-medium text-blue-600 hover:underline dark:text-blue-400"
                  >
                    View all in Library
                    <ArrowRight className="h-3 w-3" strokeWidth={2.5} />
                  </Link>
                </div>
                {photos.length === 0 ? (
                  <p className="text-xs text-gray-400">Not tagged in any photos yet.</p>
                ) : (
                  <div className="h-64 overflow-hidden rounded-lg border border-gray-200 dark:border-gray-800">
                    <PhotoGrid
                      photos={photos}
                      columnCount={5}
                      selected={new Set()}
                      isSelecting={false}
                      onOpen={(photo) => navigate(`/library/${photo.id}?person=${personId}`)}
                      onToggle={() => {}}
                      onRangeSelect={() => {}}
                      onLongPressStart={() => {}}
                    />
                  </div>
                )}
              </div>

              <EntityActivity entityType="person" entityId={personId} />
            </div>
          )}
          {person && pickingPicture && (
            <ProfilePictureModal
              person={person}
              pending={pictureMutation.isPending}
              error={pictureMutation.error?.message}
              onPick={(photoId) => pictureMutation.mutate(photoId)}
              onClose={() => setPickingPicture(false)}
            />
          )}
        </div>
      </div>
    </div>
  )
}
