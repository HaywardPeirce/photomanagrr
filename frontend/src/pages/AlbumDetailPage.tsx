import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, ArrowRight, ChevronRight, FolderTree, ListTree, Plus, Trash2 } from 'lucide-react'
import {
  deleteAlbum,
  getAlbum,
  listAlbums,
  renameAlbum,
  restoreRemovedPhotos,
  setAlbumMode,
} from '../api/client'
import { AlbumCard } from '../components/AlbumCard'
import { AlbumDeleteBody } from '../components/AlbumConfirmBodies'
import { AlbumModeBadge } from '../components/AlbumModeBadge'
import { AlbumPhotoPickerModal } from '../components/AlbumPhotoPickerModal'
import { ConfirmModal } from '../components/ConfirmModal'
import { EntityActivity } from '../components/ActivityList'
import { folderLabel } from '../lib/albumTree'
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

const SECONDARY_BUTTON =
  'flex items-center gap-1.5 rounded-lg border border-gray-300 px-3 py-1.5 text-xs font-medium hover:bg-gray-100 dark:border-gray-700 dark:hover:bg-gray-800'

type Dialog = 'delete' | null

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
  const [dialog, setDialog] = useState<Dialog>(null)

  const { data: album, isLoading } = useQuery({
    queryKey: ['album', id],
    queryFn: () => getAlbum(id),
  })
  const { data: allAlbums } = useQuery({ queryKey: ['albums'], queryFn: listAlbums })
  const children = (allAlbums ?? [])
    .filter((a) => a.parent_id === id)
    .sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }))

  function invalidateAlbums() {
    queryClient.invalidateQueries({ queryKey: ['album'] })
    queryClient.invalidateQueries({ queryKey: ['albums'] })
    queryClient.invalidateQueries({ queryKey: ['album-photos'] })
    queryClient.invalidateQueries({ queryKey: ['jobs'] })
  }

  const renameMutation = useMutation({
    mutationFn: (name: string) => renameAlbum(id, name),
    onSuccess: () => {
      invalidateAlbums()
      setEditingName(false)
    },
  })

  const modeMutation = useMutation({
    mutationFn: (mode: 'tool_only' | 'plex_visible') => setAlbumMode(id, mode),
    onSuccess: () => {
      invalidateAlbums()
      setPendingMode(null)
    },
  })

  const deleteMutation = useMutation({
    mutationFn: () => deleteAlbum(id),
    onSuccess: () => {
      invalidateAlbums()
      navigate(album?.parent_id ? `/albums/${album.parent_id}` : '/albums')
    },
  })

  const restoreMutation = useMutation({
    mutationFn: () => restoreRemovedPhotos(id),
    onSuccess: invalidateAlbums,
  })

  if (isLoading || !album) {
    return <p className="p-4 text-sm text-gray-400">Loading…</p>
  }

  const hasPhotos = album.photo_count > 0
  const hasChildren = children.length > 0
  const parentName = album.ancestors.at(-1)?.name
  const isFolderAlbum = album.folder_sources.length > 0
  const layoutLink = `/settings/folders?album=${album.id}`

  return (
    <div className="flex h-full flex-col">
      <div className="flex shrink-0 items-center justify-between gap-2 border-b border-gray-200 px-4 py-3 dark:border-gray-800">
        <div className="flex min-w-0 items-center gap-2.5">
          <Link
            to={album.parent_id ? `/albums/${album.parent_id}` : '/albums'}
            className="shrink-0 rounded-lg p-1.5 text-gray-500 hover:bg-gray-100 dark:hover:bg-gray-800"
            aria-label={parentName ? `Back to ${parentName}` : 'Back to albums'}
          >
            <ArrowLeft className="h-4 w-4" strokeWidth={2} />
          </Link>
          <nav className="hidden min-w-0 items-center gap-1 text-sm sm:flex" aria-label="Album path">
            <Link
              to="/albums"
              className="shrink-0 text-gray-500 hover:underline dark:text-gray-400"
            >
              Albums
            </Link>
            {album.ancestors.map((ancestor) => (
              <span key={ancestor.id} className="flex min-w-0 items-center gap-1">
                <ChevronRight className="h-3.5 w-3.5 shrink-0 text-gray-400" />
                <Link
                  to={`/albums/${ancestor.id}`}
                  className="truncate text-gray-500 hover:underline dark:text-gray-400"
                >
                  {ancestor.name}
                </Link>
              </span>
            ))}
            <ChevronRight className="h-3.5 w-3.5 shrink-0 text-gray-400" />
          </nav>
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
          <span className="hidden sm:block">
            <AlbumModeBadge mode={album.mode} />
          </span>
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
        <div className="max-h-[60%] shrink-0 space-y-4 overflow-auto border-b border-gray-200 bg-gray-50 px-4 py-4 text-sm dark:border-gray-800 dark:bg-gray-900">
          <div className="flex items-center gap-2.5">
            <span className="text-xs font-medium uppercase tracking-wide text-gray-500">
              Plex album
            </span>
            <ToggleSwitch
              checked={album.mode === 'plex_visible'}
              disabled={modeMutation.isPending}
              onClick={() =>
                setPendingMode(album.mode === 'plex_visible' ? 'tool_only' : 'plex_visible')
              }
            />
            {modeMutation.isPending && <span className="text-xs text-gray-400">Switching…</span>}
          </div>

          {isFolderAlbum && (
            <div className="space-y-1.5">
              <span className="text-xs font-medium uppercase tracking-wide text-gray-500">
                From {album.folder_sources.length === 1 ? 'folder' : 'folders'}
              </span>
              <ul className="space-y-1">
                {album.folder_sources.map((source) => (
                  <li
                    key={`${source.library_root_id}:${source.folder_path}`}
                    className="flex items-center gap-2 text-gray-700 dark:text-gray-300"
                  >
                    <FolderTree className="h-3.5 w-3.5 shrink-0 text-gray-400" strokeWidth={1.75} />
                    <Link
                      to={layoutLink}
                      className="truncate font-mono text-xs hover:underline"
                      title="Show in the album layout"
                    >
                      {folderLabel(source)}
                    </Link>
                    {source.include_subfolders && (
                      <span className="shrink-0 text-xs text-gray-400">(and folders below)</span>
                    )}
                  </li>
                ))}
              </ul>
              <p className="text-xs text-gray-400">
                New photos in these folders are added after each scan. Photos you add or remove
                here by hand stay that way.
              </p>
              {album.excluded_count > 0 && (
                <div className="flex items-center gap-2.5 pt-1">
                  <span className="text-xs text-gray-600 dark:text-gray-300">
                    {album.excluded_count} photo(s) removed by hand
                  </span>
                  <button
                    type="button"
                    disabled={restoreMutation.isPending}
                    onClick={() => restoreMutation.mutate()}
                    className={SECONDARY_BUTTON}
                  >
                    {restoreMutation.isPending ? 'Restoring…' : 'Put them back'}
                  </button>
                </div>
              )}
            </div>
          )}

          <div className="space-y-1.5">
            <span className="text-xs font-medium uppercase tracking-wide text-gray-500">
              Organize
            </span>
            <Link to={layoutLink} className={SECONDARY_BUTTON + ' w-fit'}>
              <ListTree className="h-3.5 w-3.5" strokeWidth={2} />
              Rearrange in the album layout
              <ArrowRight className="h-3.5 w-3.5" strokeWidth={2} />
            </Link>
            <p className="text-xs text-gray-400">
              Move, rename, combine or flatten albums, and add sub-albums, in Settings → Folder
              albums.
            </p>
          </div>

          <button
            type="button"
            onClick={() => setDialog('delete')}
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

      {hasChildren && (
        <div
          className={`overflow-auto px-4 py-4 ${
            hasPhotos
              ? 'max-h-[40%] shrink-0 border-b border-gray-200 dark:border-gray-800'
              : 'min-h-0 flex-1'
          }`}
        >
          <h2 className="mb-3 text-xs font-medium uppercase tracking-wide text-gray-500">
            Albums in {album.name}
          </h2>
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6">
            {children.map((child) => (
              <AlbumCard key={child.id} album={child} />
            ))}
          </div>
        </div>
      )}

      {(hasPhotos || !hasChildren) && (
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
      )}

      {pickerOpen && <AlbumPhotoPickerModal albumId={id} onClose={() => setPickerOpen(false)} />}

      {dialog === 'delete' && (
        <ConfirmModal
          title={`Delete "${album.name}"?`}
          danger
          body={<AlbumDeleteBody album={album} childCount={children.length} />}
          confirmLabel="Delete album"
          pending={deleteMutation.isPending}
          onConfirm={() => deleteMutation.mutate()}
          onClose={() => setDialog(null)}
        />
      )}

      {pendingMode && (
        <ConfirmModal
          title={pendingMode === 'plex_visible' ? 'Make this a Plex album?' : 'Remove from Plex?'}
          body={
            <p>
              {pendingMode === 'plex_visible'
                ? "This creates a folder of symlinks under your Plex media share for every photo in this album (converting any that don't have a viewable version yet), so the album shows up in Plex."
                : 'This removes the on-disk Plex symlink folder for this album. Album membership and every photo stay intact in photomanagrr — only its visibility in Plex changes.'}
            </p>
          }
          confirmLabel="Confirm"
          pending={modeMutation.isPending}
          onConfirm={() => modeMutation.mutate(pendingMode)}
          onClose={() => setPendingMode(null)}
        />
      )}
    </div>
  )
}
