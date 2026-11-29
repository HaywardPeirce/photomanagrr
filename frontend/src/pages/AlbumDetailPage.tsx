import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Plus, Trash2 } from 'lucide-react'
import { deleteAlbum, getAlbum, renameAlbum, setAlbumMode } from '../api/client'
import { AlbumModeBadge } from '../components/AlbumModeBadge'
import { AlbumPhotoPickerModal } from '../components/AlbumPhotoPickerModal'
import { EntityActivity } from '../components/ActivityList'
import { PhotoBrowser } from './PhotoBrowser'

function ToggleSwitch({
  checked,
  onClick,
  disabled,
}: {
  checked: boolean
  onClick: () => void
  disabled?: boolean
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      disabled={disabled}
      onClick={onClick}
      className={`relative h-5 w-9 shrink-0 rounded-full transition-colors disabled:opacity-50 ${
        checked ? 'bg-green-600' : 'bg-gray-300 dark:bg-gray-700'
      }`}
    >
      <span
        className={`absolute left-0 top-0.5 h-4 w-4 rounded-full bg-white transition-transform ${
          checked ? 'translate-x-4' : 'translate-x-0.5'
        }`}
      />
    </button>
  )
}

export function AlbumDetailPage() {
  const { albumId } = useParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const id = Number(albumId)

  const [editingName, setEditingName] = useState(false)
  const [nameDraft, setNameDraft] = useState('')
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [pendingMode, setPendingMode] = useState<'tool_only' | 'plex_visible' | null>(null)
  const [pickerOpen, setPickerOpen] = useState(false)
  const [confirmingDelete, setConfirmingDelete] = useState(false)

  const { data: album, isLoading } = useQuery({
    queryKey: ['album', id],
    queryFn: () => getAlbum(id),
  })

  const renameMutation = useMutation({
    mutationFn: (name: string) => renameAlbum(id, name),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['album', id] })
      queryClient.invalidateQueries({ queryKey: ['albums'] })
      setEditingName(false)
    },
  })

  const modeMutation = useMutation({
    mutationFn: (mode: 'tool_only' | 'plex_visible') => setAlbumMode(id, mode),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['album', id] })
      queryClient.invalidateQueries({ queryKey: ['albums'] })
      queryClient.invalidateQueries({ queryKey: ['jobs'] })
      setPendingMode(null)
    },
  })

  const deleteMutation = useMutation({
    mutationFn: () => deleteAlbum(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['albums'] })
      navigate('/albums')
    },
  })

  if (isLoading || !album) {
    return <p className="p-4 text-sm text-gray-400">Loading…</p>
  }

  return (
    <div className="flex h-full flex-col">
      <div className="flex shrink-0 items-center justify-between gap-2 border-b border-gray-200 px-4 py-3 dark:border-gray-800">
        <div className="flex min-w-0 items-center gap-2.5">
          <Link
            to="/albums"
            className="shrink-0 rounded-lg p-1.5 text-gray-500 hover:bg-gray-100 dark:hover:bg-gray-800"
            aria-label="Back to albums"
          >
            <ArrowLeft className="h-4 w-4" strokeWidth={2} />
          </Link>
          {editingName ? (
            <input
              type="text"
              autoFocus
              value={nameDraft}
              onChange={(e) => setNameDraft(e.target.value)}
              onBlur={() => nameDraft.trim() && renameMutation.mutate(nameDraft.trim())}
              onKeyDown={(e) => {
                if (e.key === 'Enter') e.currentTarget.blur()
                if (e.key === 'Escape') setEditingName(false)
              }}
              className="min-w-0 rounded-lg border border-gray-300 px-2.5 py-1 text-sm font-semibold dark:border-gray-700 dark:bg-gray-900"
            />
          ) : (
            <button
              type="button"
              onClick={() => {
                setNameDraft(album.name)
                setEditingName(true)
              }}
              className="truncate text-left text-sm font-semibold text-gray-900 hover:underline dark:text-gray-100"
              title="Click to rename"
            >
              {album.name}
            </button>
          )}
          <AlbumModeBadge mode={album.mode} />
        </div>

        <div className="flex shrink-0 items-center gap-2">
          <button
            type="button"
            onClick={() => setPickerOpen(true)}
            className="flex items-center gap-1.5 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-700"
          >
            <Plus className="h-3.5 w-3.5" strokeWidth={2.25} />
            Add photos
          </button>
          <button
            type="button"
            onClick={() => setSettingsOpen((o) => !o)}
            className="rounded-lg border border-gray-300 px-3 py-1.5 text-xs font-medium hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800"
          >
            Album settings
          </button>
        </div>
      </div>

      {settingsOpen && (
        <div className="shrink-0 space-y-3 border-b border-gray-200 bg-gray-50 px-4 py-4 text-sm dark:border-gray-800 dark:bg-gray-900">
          <div className="flex items-center gap-2.5">
            <span className="text-xs font-medium uppercase tracking-wide text-gray-500">
              Plex album
            </span>
            <ToggleSwitch
              checked={album.mode === 'plex_visible'}
              disabled={modeMutation.isPending}
              onClick={() => setPendingMode(album.mode === 'plex_visible' ? 'tool_only' : 'plex_visible')}
            />
            {modeMutation.isPending && <span className="text-xs text-gray-400">Switching…</span>}
          </div>
          <button
            type="button"
            onClick={() => setConfirmingDelete(true)}
            className="flex items-center gap-1.5 rounded-lg border border-red-300 px-3 py-1.5 text-xs font-medium text-red-600 hover:bg-red-50 dark:border-red-800 dark:text-red-400 dark:hover:bg-red-950"
          >
            <Trash2 className="h-3.5 w-3.5" strokeWidth={2} />
            Delete album
          </button>
          <div className="max-h-72 overflow-auto pt-2">
            <EntityActivity entityType="album" entityId={id} />
          </div>
        </div>
      )}

      <div className="min-h-0 flex-1">
        <PhotoBrowser
          basePath={`/albums/${id}`}
          albumId={id}
          albumMode={album.mode}
          emptyStateExtra={
            <button
              type="button"
              onClick={() => setPickerOpen(true)}
              className="flex items-center gap-1.5 rounded-lg bg-blue-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-blue-700"
            >
              <Plus className="h-4 w-4" strokeWidth={2.25} />
              Add photos
            </button>
          }
        />
      </div>

      {pickerOpen && <AlbumPhotoPickerModal albumId={id} onClose={() => setPickerOpen(false)} />}

      {confirmingDelete && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <div className="w-full max-w-sm rounded-xl bg-white p-6 shadow-xl dark:bg-gray-900">
            <h2 className="mb-3 text-base font-semibold text-gray-900 dark:text-gray-100">
              Delete "{album.name}"?
            </h2>
            <p className="mb-5 text-sm text-gray-600 dark:text-gray-300">
              {album.mode === 'plex_visible'
                ? "This also removes the album's folder of symlinks from your Plex media share, so the album disappears from Plex. The photos themselves and their converted copies stay in photomanagrr."
                : 'The photos themselves stay in your library — only the album is removed.'}
            </p>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setConfirmingDelete(false)}
                className="rounded-lg border border-gray-300 px-3.5 py-2 text-sm font-medium hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={deleteMutation.isPending}
                onClick={() => deleteMutation.mutate()}
                className="rounded-lg bg-red-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-red-700 disabled:opacity-50"
              >
                {deleteMutation.isPending ? 'Deleting…' : 'Delete album'}
              </button>
            </div>
          </div>
        </div>
      )}

      {pendingMode && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <div className="w-full max-w-sm rounded-xl bg-white p-6 shadow-xl dark:bg-gray-900">
            <h2 className="mb-3 text-base font-semibold text-gray-900 dark:text-gray-100">
              {pendingMode === 'plex_visible' ? 'Make this a Plex album?' : 'Remove from Plex?'}
            </h2>
            <p className="mb-5 text-sm text-gray-600 dark:text-gray-300">
              {pendingMode === 'plex_visible'
                ? "This creates a folder of symlinks under your Plex media share for every photo in this album (converting any that don't have a viewable version yet), so the album shows up in Plex."
                : 'This removes the on-disk Plex symlink folder for this album. Album membership and every photo stay intact in photomanagrr — only its visibility in Plex changes.'}
            </p>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setPendingMode(null)}
                className="rounded-lg border border-gray-300 px-3.5 py-2 text-sm font-medium hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={modeMutation.isPending}
                onClick={() => modeMutation.mutate(pendingMode)}
                className="rounded-lg bg-blue-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50"
              >
                {modeMutation.isPending ? 'Switching…' : 'Confirm'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
