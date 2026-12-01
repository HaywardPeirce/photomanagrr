import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronRight, Folder, FolderTree, Pencil, Plus, Trash2, X } from 'lucide-react'
import {
  createFolderAlbumRule,
  deleteFolderAlbumRule,
  listFolderAlbumRules,
  listLibraryFolders,
  listLibraryRoots,
  restoreLeftOutFolders,
  syncFolderAlbumRule,
  updateFolderAlbumRule,
  type FolderAlbumRule,
} from '../api/client'
import { useJobTrigger } from '../lib/useJobs'
import { parseServerDate } from '../lib/serverDate'
import { AlbumLayoutTree } from './AlbumLayoutTree'
import { JobButton, JobStatusLine } from './JobButton'

const SECONDARY_BUTTON =
  'rounded-lg border border-gray-300 px-3.5 py-2 text-sm font-medium hover:bg-gray-50 disabled:opacity-50 dark:border-gray-700 dark:hover:bg-gray-800'

/** Whether `path` is `folder` itself or inside it ('' is the library root). */
function isWithin(path: string, folder: string): boolean {
  return folder === '' || path === folder || path.startsWith(`${folder}/`)
}

function ruleLabel(rule: FolderAlbumRule): string {
  return [rule.library_root_label, rule.folder_path].filter(Boolean).join('/')
}

function invalidateAll(queryClient: ReturnType<typeof useQueryClient>) {
  queryClient.invalidateQueries({ queryKey: ['folder-album-rules'] })
  queryClient.invalidateQueries({ queryKey: ['albums'] })
  queryClient.invalidateQueries({ queryKey: ['album'] })
}

export function FolderAlbumsSettings() {
  const { data: rules, isLoading } = useQuery({
    queryKey: ['folder-album-rules'],
    queryFn: listFolderAlbumRules,
  })
  const [adding, setAdding] = useState(false)

  return (
    <div className="max-w-3xl space-y-10">
      <section className="space-y-5">
        <div className="flex items-center justify-between gap-3">
          <h2 className="text-lg font-semibold text-gray-900 dark:text-gray-100">Folders</h2>
          <button
            type="button"
            onClick={() => setAdding(true)}
            className="flex items-center gap-1.5 rounded-lg bg-blue-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-blue-700"
          >
            <Plus className="h-4 w-4" strokeWidth={2} />
            Add folder
          </button>
        </div>
        <p className="text-xs text-gray-400">
          Pick a folder and photomanagrr makes an album for it and for every folder inside it,
          nested the same way, and keeps them up to date after each scan. Rearrange the result in
          the album layout below; later scans follow your layout. Plex albums show up in Plex with
          the same nesting.
        </p>

        {isLoading && <p className="text-sm text-gray-400">Loading…</p>}
        {!isLoading && rules?.length === 0 && (
          <p className="text-sm text-gray-400">No folders yet.</p>
        )}
        <div className="space-y-3">
          {(rules ?? []).map((rule) => (
            <RuleCard key={rule.id} rule={rule} />
          ))}
        </div>

        {adding && <FolderSourceModal onClose={() => setAdding(false)} />}
      </section>

      <AlbumLayoutTree />
    </div>
  )
}

function RuleCard({ rule }: { rule: FolderAlbumRule }) {
  const queryClient = useQueryClient()
  const [confirmingRemove, setConfirmingRemove] = useState(false)
  const [editing, setEditing] = useState(false)
  const sync = useJobTrigger({
    scope: { type: 'folder_album_sync', targetType: 'folder_album_rule', targetId: rule.id },
    start: () => syncFolderAlbumRule(rule.id),
    onFinished: () => invalidateAll(queryClient),
    trackLastResult: true,
  })
  const plexMutation = useMutation({
    mutationFn: (plexVisible: boolean) =>
      updateFolderAlbumRule(rule.id, { plex_visible: plexVisible }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['folder-album-rules'] }),
  })
  const restoreMutation = useMutation({
    mutationFn: () => restoreLeftOutFolders(rule.id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['folder-album-rules'] })
      queryClient.invalidateQueries({ queryKey: ['jobs'] })
    },
  })
  const removeMutation = useMutation({
    mutationFn: () => deleteFolderAlbumRule(rule.id),
    onSuccess: () => invalidateAll(queryClient),
  })

  return (
    <div className="space-y-3 rounded-xl border border-gray-200 p-4 dark:border-gray-800">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0 space-y-0.5">
          <p className="flex items-center gap-2 font-medium text-gray-900 dark:text-gray-100">
            <FolderTree className="h-4 w-4 shrink-0 text-gray-400" strokeWidth={1.75} />
            <span className="truncate font-mono text-sm">{ruleLabel(rule)}</span>
          </p>
          <p className="text-xs text-gray-400">
            {rule.album_count} album(s)
            {rule.last_synced_at &&
              ` · last synced ${parseServerDate(rule.last_synced_at).toLocaleString()}`}
          </p>
          {rule.album_count === 0 && (
            <p className="text-xs text-gray-400">
              Albums are made from scanned photos, so they appear after the next scan of{' '}
              {rule.library_root_label}.
            </p>
          )}
          <JobStatusLine trigger={sync} />
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <JobButton
            trigger={sync}
            idleLabel="Sync now"
            activeLabel="Syncing"
            retryLabel="Retry sync"
            className="rounded-lg bg-blue-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-blue-700"
          />
          <button
            type="button"
            onClick={() => setEditing(true)}
            aria-label="Edit this folder"
            title="Edit"
            className="rounded-lg border border-gray-300 p-2 text-gray-500 hover:bg-gray-50 hover:text-gray-800 dark:border-gray-700 dark:hover:bg-gray-800 dark:hover:text-gray-200"
          >
            <Pencil className="h-4 w-4" strokeWidth={1.75} />
          </button>
          <button
            type="button"
            onClick={() => setConfirmingRemove(true)}
            aria-label="Stop making albums from this folder"
            title="Remove"
            className="rounded-lg border border-gray-300 p-2 text-gray-500 hover:bg-gray-50 hover:text-red-600 dark:border-gray-700 dark:hover:bg-gray-800"
          >
            <Trash2 className="h-4 w-4" strokeWidth={1.75} />
          </button>
        </div>
      </div>

      <label className="flex items-start gap-2.5 text-sm">
        <input
          type="checkbox"
          checked={rule.plex_visible}
          disabled={plexMutation.isPending}
          onChange={(e) => plexMutation.mutate(e.target.checked)}
          className="mt-0.5"
        />
        <span>
          Make new albums Plex albums too
          <span className="block text-xs text-gray-400">
            Applies to albums made from now on. Existing albums keep their own setting.
          </span>
        </span>
      </label>

      {rule.left_out_count > 0 && (
        <div className="flex flex-wrap items-center gap-2.5 text-xs text-gray-600 dark:text-gray-300">
          <span>
            {rule.left_out_count} folder(s) left out because you deleted their album.
          </span>
          <button
            type="button"
            disabled={restoreMutation.isPending}
            onClick={() => restoreMutation.mutate()}
            className="rounded-lg border border-gray-300 px-3 py-1.5 text-xs font-medium hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800"
          >
            Make albums for them again
          </button>
        </div>
      )}

      {editing && <FolderSourceModal rule={rule} onClose={() => setEditing(false)} />}

      {confirmingRemove && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <div className="w-full max-w-sm rounded-xl bg-white p-6 shadow-xl dark:bg-gray-900">
            <h2 className="mb-3 text-base font-semibold text-gray-900 dark:text-gray-100">
              Stop making albums from {ruleLabel(rule)}?
            </h2>
            <p className="mb-5 text-sm text-gray-600 dark:text-gray-300">
              The {rule.album_count} album(s) it made stay, with their photos, as ordinary
              albums. New folders and photos won't be added to them any more.
            </p>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setConfirmingRemove(false)}
                className={SECONDARY_BUTTON}
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={removeMutation.isPending}
                onClick={() => removeMutation.mutate()}
                className="rounded-lg bg-red-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-red-700 disabled:opacity-50"
              >
                {removeMutation.isPending ? 'Removing…' : 'Stop'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

/** Add a folder, or edit one (`rule`): same folder picker, but the
 *  library root is fixed when editing. */
function FolderSourceModal({ rule, onClose }: { rule?: FolderAlbumRule; onClose: () => void }) {
  const queryClient = useQueryClient()
  const { data: roots } = useQuery({ queryKey: ['library-roots'], queryFn: listLibraryRoots })
  const [rootId, setRootId] = useState<number | null>(rule?.library_root_id ?? null)
  const [path, setPath] = useState(rule?.folder_path ?? '')
  const [plexVisible, setPlexVisible] = useState(rule?.plex_visible ?? false)

  const activeRootId = rootId ?? roots?.[0]?.id ?? null
  const activeRoot = roots?.find((r) => r.id === activeRootId)
  const { data: listing, error: listingError } = useQuery({
    queryKey: ['library-folders', activeRootId, path],
    queryFn: () => listLibraryFolders(activeRootId as number, path),
    enabled: activeRootId !== null,
  })

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const createMutation = useMutation({
    mutationFn: () =>
      rule
        ? updateFolderAlbumRule(rule.id, { folder_path: path, plex_visible: plexVisible })
        : createFolderAlbumRule(activeRootId as number, path, plexVisible),
    onSuccess: () => {
      invalidateAll(queryClient)
      queryClient.invalidateQueries({ queryKey: ['jobs'] })
      onClose()
    },
  })

  const segments = path ? path.split('/') : []

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
      <div className="flex max-h-[85vh] w-full max-w-md flex-col rounded-xl bg-white p-6 shadow-xl dark:bg-gray-900">
        <div className="mb-4 flex items-start justify-between gap-3">
          <h2 className="text-base font-semibold text-gray-900 dark:text-gray-100">
            {rule ? 'Edit folder' : 'Make albums from a folder'}
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="rounded-lg p-1 text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-800"
          >
            <X className="h-4 w-4" strokeWidth={2} />
          </button>
        </div>

        {!rule && roots && roots.length > 1 && (
          <label className="mb-4 block text-sm">
            <span className="mb-1.5 block text-xs font-medium uppercase tracking-wide text-gray-500">
              Library root
            </span>
            <select
              value={activeRootId ?? ''}
              onChange={(e) => {
                setRootId(Number(e.target.value))
                setPath('')
              }}
              className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm dark:border-gray-700 dark:bg-gray-800"
            >
              {roots.map((root) => (
                <option key={root.id} value={root.id}>
                  {root.label}
                </option>
              ))}
            </select>
          </label>
        )}

        <span className="mb-1.5 block text-xs font-medium uppercase tracking-wide text-gray-500">
          Folder
        </span>
        <nav className="mb-2 flex flex-wrap items-center gap-1 text-sm" aria-label="Folder path">
          <button
            type="button"
            onClick={() => setPath('')}
            className="font-medium text-blue-600 hover:underline dark:text-blue-400"
          >
            {activeRoot?.label ?? 'Library'}
          </button>
          {segments.map((segment, i) => (
            <span key={i} className="flex items-center gap-1">
              <ChevronRight className="h-3.5 w-3.5 text-gray-400" />
              <button
                type="button"
                onClick={() => setPath(segments.slice(0, i + 1).join('/'))}
                className="font-medium text-blue-600 hover:underline dark:text-blue-400"
              >
                {segment}
              </button>
            </span>
          ))}
        </nav>
        <div className="mb-4 min-h-24 flex-1 space-y-0.5 overflow-auto rounded-lg border border-gray-200 p-1.5 dark:border-gray-800">
          {listingError && (
            <p className="px-2.5 py-2 text-sm text-red-600 dark:text-red-400">
              {listingError.message}
            </p>
          )}
          {listing?.folders.length === 0 && (
            <p className="px-2.5 py-2 text-sm text-gray-400">No folders inside this one.</p>
          )}
          {listing?.folders.map((folder) => (
            <button
              key={folder}
              type="button"
              onClick={() => setPath(path ? `${path}/${folder}` : folder)}
              className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-sm hover:bg-gray-100 dark:hover:bg-gray-800"
            >
              <Folder className="h-4 w-4 shrink-0 text-gray-400" strokeWidth={1.75} />
              <span className="truncate">{folder}</span>
              <ChevronRight className="ml-auto h-3.5 w-3.5 shrink-0 text-gray-400" />
            </button>
          ))}
        </div>
        <p className="mb-4 text-xs text-gray-500">
          Makes an album for{' '}
          <span className="font-mono">{[activeRoot?.label, path].filter(Boolean).join('/')}</span>{' '}
          and for each folder inside it.
          {rule && path !== rule.folder_path && (
            <>
              {' '}
              {isWithin(rule.folder_path, path)
                ? 'Albums you already have go inside the new top album, and new ones are made for the folders it adds.'
                : 'Albums for folders outside it stop syncing and stay as ordinary albums; new ones are made for any folders it adds.'}
            </>
          )}
        </p>

        <label className="mb-5 flex items-start gap-2.5 text-sm">
          <input
            type="checkbox"
            checked={plexVisible}
            onChange={(e) => setPlexVisible(e.target.checked)}
            className="mt-0.5"
          />
          <span>
            {rule ? 'Make new albums Plex albums too' : 'Also make them Plex albums'}
            <span className="block text-xs text-gray-400">
              {rule
                ? 'Applies to albums made from now on. Existing albums keep their own setting.'
                : 'Nested folders show up nested in Plex. This can be changed per album later.'}
            </span>
          </span>
        </label>

        {createMutation.error && (
          <p className="mb-3 text-sm text-red-600 dark:text-red-400">
            {createMutation.error.message}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <button type="button" onClick={onClose} className={SECONDARY_BUTTON}>
            Cancel
          </button>
          <button
            type="button"
            disabled={
              activeRootId === null ||
              createMutation.isPending ||
              (rule !== undefined &&
                path === rule.folder_path &&
                plexVisible === rule.plex_visible)
            }
            onClick={() => createMutation.mutate()}
            className="rounded-lg bg-blue-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50"
          >
            {createMutation.isPending ? 'Saving…' : rule ? 'Save' : 'Make albums'}
          </button>
        </div>
      </div>
    </div>
  )
}
