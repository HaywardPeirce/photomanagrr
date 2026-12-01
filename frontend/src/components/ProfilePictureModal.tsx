import { useEffect } from 'react'
import { Check, X } from 'lucide-react'
import type { PersonDetail } from '../api/client'

interface ProfilePictureModalProps {
  person: PersonDetail
  pending: boolean
  error?: string
  /** null goes back to the first face box drawn for them. */
  onPick: (photoId: number | null) => void
  onClose: () => void
}

/** Pick which of a person's face boxes is their profile picture. */
export function ProfilePictureModal({
  person,
  pending,
  error,
  onPick,
  onClose,
}: ProfilePictureModalProps) {
  useEffect(() => {
    function handleKey(e: KeyboardEvent) {
      if (e.key === 'Escape') {
        e.stopPropagation()
        onClose()
      }
    }
    // Capture, so Escape closes this and not the person window under it.
    window.addEventListener('keydown', handleKey, true)
    return () => window.removeEventListener('keydown', handleKey, true)
  }, [onClose])

  // What's shown now: the picked face, or else the first one drawn.
  const shownPhotoId = person.profile_photo_id ?? person.faces[0]?.photo_id

  return (
    <div
      className="fixed inset-0 z-[60] flex items-center justify-center bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
      onClick={onClose}
    >
      <div
        className="flex max-h-[80vh] w-full max-w-lg flex-col rounded-xl bg-white shadow-xl dark:bg-gray-900"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex shrink-0 items-center justify-between border-b border-gray-200 px-5 py-4 dark:border-gray-800">
          <h2 className="text-base font-semibold text-gray-900 dark:text-gray-100">
            Profile picture
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-gray-500 hover:bg-gray-100 dark:hover:bg-gray-800"
            aria-label="Close"
          >
            <X className="h-4 w-4" strokeWidth={2} />
          </button>
        </div>
        <div className="min-h-0 flex-1 overflow-auto p-5 text-sm">
          <p className="mb-4 text-gray-500 dark:text-gray-400">
            Pick one of the face boxes drawn for {person.name}. Until you pick one, the first box
            drawn is used.
          </p>
          <div className="grid grid-cols-4 gap-3 sm:grid-cols-5">
            {person.faces.map((face) => {
              const isShown = face.photo_id === shownPhotoId
              return (
                <button
                  key={face.photo_id}
                  type="button"
                  disabled={pending}
                  onClick={() => onPick(face.photo_id)}
                  aria-label={`Use the face from photo ${face.photo_id}`}
                  aria-pressed={isShown}
                  className={`relative aspect-square overflow-hidden rounded-full ring-offset-2 dark:ring-offset-gray-900 ${
                    isShown ? 'ring-2 ring-blue-500' : 'hover:ring-2 hover:ring-gray-300 dark:hover:ring-gray-600'
                  }`}
                >
                  <img src={face.image_url} alt="" className="h-full w-full object-cover" />
                  {isShown && (
                    <span className="absolute bottom-1 right-1 rounded-full bg-blue-600 p-0.5 text-white">
                      <Check className="h-3 w-3" strokeWidth={3} />
                    </span>
                  )}
                </button>
              )
            })}
          </div>
          {error && <p className="mt-3 text-sm text-red-600 dark:text-red-400">{error}</p>}
        </div>
        {person.profile_photo_id !== null && (
          <div className="flex shrink-0 justify-end border-t border-gray-200 px-5 py-3 dark:border-gray-800">
            <button
              type="button"
              disabled={pending}
              onClick={() => onPick(null)}
              className="rounded-lg border border-gray-300 px-3.5 py-2 text-sm font-medium hover:bg-gray-50 disabled:opacity-50 dark:border-gray-700 dark:hover:bg-gray-800"
            >
              Use the first face box drawn
            </button>
          </div>
        )}
      </div>
    </div>
  )
}
