import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type DragEvent,
  type KeyboardEvent,
  type MouseEvent,
} from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ChevronRight,
  Combine,
  ExternalLink,
  Folder,
  FolderTree,
  MoreHorizontal,
  Pencil,
  Plus,
  X,
} from 'lucide-react'
import {
  combineAlbum,
  createAlbum,
  deleteAlbum,
  flattenAlbum,
  listAlbums,
  moveAlbum,
  renameAlbum,
  type Album,
} from '../api/client'
import { subtreeIds } from '../lib/albumTree'
import { AlbumDeleteBody, AlbumFlattenBody } from './AlbumConfirmBodies'
import { ConfirmModal } from './ConfirmModal'

type Dialog =
  | { kind: 'flatten' | 'delete'; album: Album }
  | { kind: 'new'; parent: Album | null }

const ROOT = 'root' as const
/** How long a drag has to hover a collapsed album before it opens. */
const HOVER_EXPAND_MS = 600

function byName(a: Album, b: Album) {
  return a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: 'base' })
}

function sourceLabel(album: Album): string | null {
  const source = album.folder_sources[0]
  if (!source) return null
  const label = [source.library_root_label, source.folder_path].filter(Boolean).join('/')
  const more = album.folder_sources.length - 1
  return more > 0 ? `${label} +${more}` : label
}

/** Every album as a nested, explorer-style tree: drag an album onto another
 *  to put it inside, onto the top-level strip to un-nest it, rename in place
 *  (double-click or F2), and use the row menu for the rest. The selected
 *  album is in the URL (?album=<id>) so album pages can link straight to it. */
export function AlbumLayoutTree() {
  const queryClient = useQueryClient()
  const { data: albums, isLoading } = useQuery({ queryKey: ['albums'], queryFn: listAlbums })
  const [params, setParams] = useSearchParams()
  const selectedId = Number(params.get('album')) || null

  const [expanded, setExpanded] = useState<Set<number>>(new Set())
  // Ctrl/⌘- or Shift-click selects several albums (in click order) to combine.
  const [multi, setMulti] = useState<number[]>([])
  const [keepId, setKeepId] = useState<number | null>(null)
  // A name typed for the combined album, for the album kept when it was typed.
  const [combineName, setCombineName] = useState<{ keep: number; name: string } | null>(null)
  const [renamingId, setRenamingId] = useState<number | null>(null)
  const [menuId, setMenuId] = useState<number | null>(null)
  const [dialog, setDialog] = useState<Dialog | null>(null)
  const [dragId, setDragId] = useState<number | null>(null)
  const [dropTarget, setDropTarget] = useState<number | typeof ROOT | null>(null)
  const hoverTimer = useRef<{ id: number; timer: number } | null>(null)
  const rowRefs = useRef(new Map<number, HTMLDivElement>())

  const byId = useMemo(() => new Map((albums ?? []).map((a) => [a.id, a])), [albums])
  const children = useMemo(() => {
    const map = new Map<number | null, Album[]>()
    for (const album of albums ?? []) {
      const list = map.get(album.parent_id) ?? []
      list.push(album)
      map.set(album.parent_id, list)
    }
    for (const list of map.values()) list.sort(byName)
    return map
  }, [albums])

  // Every album starts open, so the whole layout shows without clicking.
  // Albums that appear later (e.g. from a folder sync) open too; ones
  // already seen keep whatever you collapsed them to.
  const seen = useRef(new Set<number>())
  useEffect(() => {
    if (!albums) return
    const added = albums.filter((a) => !seen.current.has(a.id)).map((a) => a.id)
    if (added.length === 0) return
    for (const id of added) seen.current.add(id)
    setExpanded((prev) => new Set([...prev, ...added]))
  }, [albums])

  // Open the path to the selected album (e.g. arriving from an album page)
  // and bring it into view.
  useEffect(() => {
    const album = selectedId ? byId.get(selectedId) : undefined
    if (!album) return
    setExpanded((prev) => {
      const missing = album.ancestors.filter((a) => !prev.has(a.id))
      return missing.length ? new Set([...prev, ...missing.map((a) => a.id)]) : prev
    })
    requestAnimationFrame(() =>
      rowRefs.current.get(album.id)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }),
    )
  }, [selectedId, byId])

  function select(id: number | null) {
    const next = new URLSearchParams(params)
    if (id === null) next.delete('album')
    else next.set('album', String(id))
    setParams(next, { replace: true })
  }

  /** Albums in on-screen order, for Shift-click ranges. */
  function visibleOrder(): number[] {
    const order: number[] = []
    const walk = (parentId: number | null) => {
      for (const album of children.get(parentId) ?? []) {
        order.push(album.id)
        if (expanded.has(album.id)) walk(album.id)
      }
    }
    walk(null)
    return order
  }

  function onRowClick(e: MouseEvent, album: Album) {
    if (e.metaKey || e.ctrlKey) {
      const base = multi.length ? multi : selectedId ? [selectedId] : []
      setMulti(
        base.includes(album.id) ? base.filter((id) => id !== album.id) : [...base, album.id],
      )
    } else if (e.shiftKey && selectedId !== null) {
      const order = visibleOrder()
      const [a, b] = [order.indexOf(selectedId), order.indexOf(album.id)].sort((x, y) => x - y)
      if (a >= 0) {
        const range = order.slice(a, b + 1)
        // The anchor first, so it's the default album to keep.
        setMulti([selectedId, ...range.filter((id) => id !== selectedId)])
        return
      }
    } else {
      setMulti([])
    }
    select(album.id)
  }

  function toggle(id: number) {
    setExpanded((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  function invalidate() {
    queryClient.invalidateQueries({ queryKey: ['albums'] })
    queryClient.invalidateQueries({ queryKey: ['album'] })
    queryClient.invalidateQueries({ queryKey: ['folder-album-rules'] })
    queryClient.invalidateQueries({ queryKey: ['jobs'] })
  }

  const move = useMutation({
    mutationFn: ({ id, parentId }: { id: number; parentId: number | null }) =>
      moveAlbum(id, parentId),
    onSuccess: (moved) => {
      invalidate()
      if (moved.parent_id !== null) setExpanded((prev) => new Set([...prev, moved.parent_id!]))
      select(moved.id)
    },
  })
  const rename = useMutation({
    mutationFn: ({ id, name }: { id: number; name: string }) => renameAlbum(id, name),
    onSuccess: () => {
      invalidate()
      setRenamingId(null)
    },
  })
  const combineMany = useMutation({
    mutationFn: async ({
      sourceIds,
      targetId,
      name,
    }: {
      sourceIds: number[]
      targetId: number
      name: string
    }) => {
      // Renamed with the first one, so every Plex rebuild uses the new folder.
      for (const [i, id] of sourceIds.entries())
        await combineAlbum(id, targetId, i === 0 ? name : undefined)
      return targetId
    },
    onSettled: () => invalidate(),
    onSuccess: (targetId) => {
      setMulti([])
      select(targetId)
    },
  })
  const flatten = useMutation({
    mutationFn: (id: number) => flattenAlbum(id),
    onSuccess: () => {
      invalidate()
      setDialog(null)
    },
  })
  const remove = useMutation({
    mutationFn: (id: number) => deleteAlbum(id),
    onSuccess: () => {
      invalidate()
      select(null)
      setDialog(null)
    },
  })
  const create = useMutation({
    mutationFn: ({ name, parent }: { name: string; parent: Album | null }) =>
      createAlbum(name, parent?.mode ?? 'tool_only', parent?.id ?? null),
    onSuccess: (album) => {
      invalidate()
      if (album.parent_id !== null) setExpanded((prev) => new Set([...prev, album.parent_id!]))
      select(album.id)
      setDialog(null)
    },
  })

  /** Whether the dragged album can go into `target` (null = top level). */
  function canDrop(target: number | null): boolean {
    if (dragId === null || !albums) return false
    const dragged = byId.get(dragId)
    if (!dragged || dragged.parent_id === target) return false
    return target === null || !subtreeIds(albums, dragId).has(target)
  }

  function clearHover() {
    if (hoverTimer.current) window.clearTimeout(hoverTimer.current.timer)
    hoverTimer.current = null
  }

  function onRowDragOver(e: DragEvent, album: Album) {
    e.stopPropagation()
    if (!canDrop(album.id)) {
      setDropTarget(null)
      return
    }
    e.preventDefault()
    e.dataTransfer.dropEffect = 'move'
    setDropTarget(album.id)
    const hasChildren = (children.get(album.id)?.length ?? 0) > 0
    if (hasChildren && !expanded.has(album.id) && hoverTimer.current?.id !== album.id) {
      clearHover()
      hoverTimer.current = {
        id: album.id,
        timer: window.setTimeout(
          () => setExpanded((prev) => new Set([...prev, album.id])),
          HOVER_EXPAND_MS,
        ),
      }
    }
  }

  function endDrag() {
    clearHover()
    setDragId(null)
    setDropTarget(null)
  }

  function onDrop(e: DragEvent, target: number | null) {
    e.preventDefault()
    e.stopPropagation()
    if (dragId !== null && canDrop(target)) move.mutate({ id: dragId, parentId: target })
    endDrag()
  }

  function onRowKeyDown(e: KeyboardEvent, album: Album) {
    if (renamingId !== null) return
    const kids = children.get(album.id) ?? []
    if (e.key === 'Escape' && multi.length) {
      setMulti([])
    } else if (e.key === 'F2') {
      e.preventDefault()
      setRenamingId(album.id)
    } else if (e.key === 'ArrowRight' && kids.length && !expanded.has(album.id)) {
      toggle(album.id)
    } else if (e.key === 'ArrowLeft' && expanded.has(album.id)) {
      toggle(album.id)
    }
  }

  const actionError =
    move.error?.message ??
    rename.error?.message ??
    combineMany.error?.message ??
    flatten.error?.message ??
    remove.error?.message

  // The combine bar: which selected album the others merge into. One that's
  // inside another selected album can't be kept (it would be merged away).
  const picked = multi.filter((id) => byId.has(id))
  const keepable = picked.filter(
    (id) => !picked.some((other) => other !== id && subtreeIds(albums ?? [], other).has(id)),
  )
  const keep = keepId !== null && keepable.includes(keepId) ? keepId : (keepable[0] ?? null)
  const combinedName =
    keep === null ? '' : combineName?.keep === keep ? combineName.name : (byId.get(keep)?.name ?? '')

  function combinePicked() {
    if (keep === null || !combinedName.trim() || combineMany.isPending) return
    combineMany.mutate({
      sourceIds: picked.filter((id) => id !== keep),
      targetId: keep,
      name: combinedName.trim(),
    })
  }

  function renderRows(parentId: number | null, depth: number) {
    return (children.get(parentId) ?? []).map((album) => {
      const kids = children.get(album.id) ?? []
      const isOpen = expanded.has(album.id)
      const isSelected = multi.length ? multi.includes(album.id) : selectedId === album.id
      const isDropTarget = dropTarget === album.id
      const source = sourceLabel(album)
      return (
        <div key={album.id} role="treeitem" aria-expanded={kids.length ? isOpen : undefined}>
          <div
            ref={(el) => {
              if (el) rowRefs.current.set(album.id, el)
              else rowRefs.current.delete(album.id)
            }}
            tabIndex={0}
            draggable={renamingId !== album.id}
            onDragStart={(e) => {
              e.dataTransfer.effectAllowed = 'move'
              e.dataTransfer.setData('text/plain', String(album.id))
              setDragId(album.id)
              setMenuId(null)
            }}
            onDragEnd={endDrag}
            onDragOver={(e) => onRowDragOver(e, album)}
            onDragLeave={() => {
              if (hoverTimer.current?.id === album.id) clearHover()
            }}
            onDrop={(e) => onDrop(e, album.id)}
            onClick={(e) => onRowClick(e, album)}
            onDoubleClick={() => setRenamingId(album.id)}
            onKeyDown={(e) => onRowKeyDown(e, album)}
            style={{ paddingLeft: `${depth * 18 + 6}px` }}
            className={`group relative flex h-9 cursor-default select-none items-center gap-1.5 rounded-lg pr-1.5 text-sm outline-none focus-visible:ring-2 focus-visible:ring-blue-500 ${
              isDropTarget
                ? 'bg-blue-100 ring-2 ring-blue-500 dark:bg-blue-950'
                : isSelected
                  ? 'bg-blue-50 dark:bg-blue-950/60'
                  : 'hover:bg-gray-100 dark:hover:bg-gray-800/70'
            } ${dragId === album.id ? 'opacity-40' : ''}`}
          >
            <button
              type="button"
              tabIndex={-1}
              aria-label={isOpen ? 'Collapse' : 'Expand'}
              onClick={(e) => {
                e.stopPropagation()
                toggle(album.id)
              }}
              className={`flex h-5 w-5 shrink-0 items-center justify-center rounded text-gray-400 hover:text-gray-700 dark:hover:text-gray-200 ${
                kids.length ? '' : 'invisible'
              }`}
            >
              <ChevronRight
                className={`h-4 w-4 transition-transform ${isOpen ? 'rotate-90' : ''}`}
                strokeWidth={2}
              />
            </button>
            {source ? (
              <FolderTree className="h-4 w-4 shrink-0 text-amber-500" strokeWidth={1.75} />
            ) : (
              <Folder className="h-4 w-4 shrink-0 text-gray-400" strokeWidth={1.75} />
            )}

            {renamingId === album.id ? (
              <RenameInput
                initial={album.name}
                pending={rename.isPending}
                onSave={(name) =>
                  name === album.name
                    ? setRenamingId(null)
                    : rename.mutate({ id: album.id, name })
                }
                onCancel={() => setRenamingId(null)}
              />
            ) : (
              <span className="min-w-0 truncate text-gray-900 dark:text-gray-100">
                {album.name}
              </span>
            )}
            <span
              className="shrink-0 text-xs text-gray-400"
              title={
                kids.length
                  ? `${album.photo_count} photo(s) in this album, ${album.total_photo_count} including the albums inside it`
                  : `${album.photo_count} photo(s)`
              }
            >
              {album.photo_count}
              {kids.length > 0 && (
                <span className="text-gray-500 dark:text-gray-400">
                  {' '}
                  · {album.total_photo_count} in all
                </span>
              )}
            </span>
            {source && (
              <span
                className="hidden min-w-0 truncate font-mono text-xs text-gray-400 md:inline"
                title={`From ${source}`}
              >
                {source}
              </span>
            )}

            <span className="ml-auto flex shrink-0 items-center gap-1">
              {album.mode === 'plex_visible' && (
                <span className="rounded-full bg-green-100 px-1.5 py-0.5 text-[11px] font-medium text-green-700 dark:bg-green-950 dark:text-green-300">
                  Plex
                </span>
              )}
              <button
                type="button"
                tabIndex={-1}
                aria-label={`Rename ${album.name}`}
                onClick={(e) => {
                  e.stopPropagation()
                  setRenamingId(album.id)
                }}
                className="rounded p-1 text-gray-400 opacity-0 hover:bg-gray-200 hover:text-gray-700 group-hover:opacity-100 dark:hover:bg-gray-700 dark:hover:text-gray-200"
              >
                <Pencil className="h-3.5 w-3.5" strokeWidth={2} />
              </button>
              <button
                type="button"
                aria-label={`More actions for ${album.name}`}
                aria-haspopup="menu"
                onClick={(e) => {
                  e.stopPropagation()
                  setMulti([])
                  select(album.id)
                  setMenuId(menuId === album.id ? null : album.id)
                }}
                className={`rounded p-1 text-gray-400 hover:bg-gray-200 hover:text-gray-700 group-hover:opacity-100 dark:hover:bg-gray-700 dark:hover:text-gray-200 ${
                  menuId === album.id || isSelected ? 'opacity-100' : 'opacity-0'
                }`}
              >
                <MoreHorizontal className="h-4 w-4" strokeWidth={2} />
              </button>
            </span>

            {menuId === album.id && (
              <RowMenu
                album={album}
                hasChildren={kids.length > 0}
                onClose={() => setMenuId(null)}
                onAction={(kind) => {
                  setMenuId(null)
                  if (kind === 'new') setDialog({ kind: 'new', parent: album })
                  else setDialog({ kind, album })
                }}
              />
            )}
          </div>
          {isOpen && kids.length > 0 && <div role="group">{renderRows(album.id, depth + 1)}</div>}
        </div>
      )
    })
  }

  const draggedHasParent = dragId !== null && byId.get(dragId)?.parent_id !== null

  return (
    <section className="space-y-3">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-lg font-semibold text-gray-900 dark:text-gray-100">Album layout</h2>
        <button
          type="button"
          onClick={() => setDialog({ kind: 'new', parent: null })}
          className="flex items-center gap-1.5 rounded-lg border border-gray-300 px-3 py-1.5 text-sm font-medium hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800"
        >
          <Plus className="h-4 w-4" strokeWidth={2} />
          New album
        </button>
      </div>
      <p className="text-xs text-gray-400">
        Every album, nested the way it shows in photomanagrr and Plex. Drag an album onto another
        to put it inside, or onto the strip at the bottom to move it to the top level. Double-click
        (or F2) to rename. Ctrl/⌘- or Shift-click several to combine them. Folder albums are marked{' '}
        <FolderTree className="inline h-3.5 w-3.5 text-amber-500" strokeWidth={1.75} />; later
        scans follow the layout you set here.
      </p>

      {actionError && <p className="text-sm text-red-600 dark:text-red-400">{actionError}</p>}

      {picked.length >= 2 && (
        <div className="flex flex-wrap items-center gap-2.5 rounded-xl border border-blue-200 bg-blue-50 px-3.5 py-2.5 text-sm dark:border-blue-900 dark:bg-blue-950/50">
          <span className="font-medium text-gray-900 dark:text-gray-100">
            {picked.length} albums selected
          </span>
          {keep !== null ? (
            <>
              <label className="flex items-center gap-2 text-gray-600 dark:text-gray-300">
                Keep
                <select
                  value={keep}
                  onChange={(e) => setKeepId(Number(e.target.value))}
                  className="rounded-lg border border-gray-300 bg-white px-2.5 py-1.5 text-sm dark:border-gray-700 dark:bg-gray-900"
                >
                  {keepable.map((id) => (
                    <option key={id} value={id}>
                      {byId.get(id)?.name}
                    </option>
                  ))}
                </select>
                and combine the others into it, named
              </label>
              <input
                type="text"
                aria-label="Name of the combined album"
                value={combinedName}
                onChange={(e) => setCombineName({ keep, name: e.target.value })}
                onKeyDown={(e) => e.key === 'Enter' && combinePicked()}
                className="min-w-0 flex-1 basis-40 rounded-lg border border-gray-300 bg-white px-2.5 py-1.5 text-sm dark:border-gray-700 dark:bg-gray-900"
              />
              <button
                type="button"
                disabled={combineMany.isPending || !combinedName.trim()}
                onClick={combinePicked}
                className="flex items-center gap-1.5 rounded-lg bg-blue-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50"
              >
                <Combine className="h-4 w-4" strokeWidth={2} />
                {combineMany.isPending ? 'Combining…' : `Combine ${picked.length}`}
              </button>
            </>
          ) : (
            <span className="text-gray-500">
              Each selected album is inside another one; pick albums side by side to combine.
            </span>
          )}
          <button
            type="button"
            onClick={() => setMulti([])}
            className="ml-auto rounded-lg px-2.5 py-1.5 text-sm text-gray-600 hover:bg-blue-100 dark:text-gray-300 dark:hover:bg-blue-900/50"
          >
            Clear
          </button>
          <p className="basis-full text-xs text-gray-500 dark:text-gray-400">
            Their photos, source folders and sub-albums move into the one you keep, and the others
            are deleted. Plex follows.
          </p>
        </div>
      )}

      <div
        role="tree"
        aria-label="Album layout"
        className="rounded-xl border border-gray-200 p-1.5 dark:border-gray-800"
        onDragOver={(e) => {
          if (canDrop(null)) {
            e.preventDefault()
            setDropTarget(ROOT)
          }
        }}
        onDrop={(e) => onDrop(e, null)}
      >
        {isLoading && <p className="px-2.5 py-2 text-sm text-gray-400">Loading…</p>}
        {!isLoading && albums?.length === 0 && (
          <p className="px-2.5 py-2 text-sm text-gray-400">
            No albums yet. Add a folder above, or create one.
          </p>
        )}
        {renderRows(null, 0)}
        {dragId !== null && draggedHasParent && (
          <div
            className={`mt-1.5 rounded-lg border-2 border-dashed px-3 py-2.5 text-center text-xs ${
              dropTarget === ROOT
                ? 'border-blue-500 bg-blue-50 text-blue-700 dark:bg-blue-950 dark:text-blue-300'
                : 'border-gray-300 text-gray-400 dark:border-gray-700'
            }`}
          >
            Drop here to move it to the top level
          </div>
        )}
      </div>

      {dialog?.kind === 'flatten' && (
        <ConfirmModal
          title={`Flatten "${dialog.album.name}"?`}
          body={<AlbumFlattenBody album={dialog.album} />}
          confirmLabel="Flatten"
          pending={flatten.isPending}
          onConfirm={() => flatten.mutate(dialog.album.id)}
          onClose={() => setDialog(null)}
        />
      )}
      {dialog?.kind === 'delete' && (
        <ConfirmModal
          title={`Delete "${dialog.album.name}"?`}
          danger
          body={
            <AlbumDeleteBody
              album={dialog.album}
              childCount={children.get(dialog.album.id)?.length ?? 0}
            />
          }
          confirmLabel="Delete album"
          pending={remove.isPending}
          onConfirm={() => remove.mutate(dialog.album.id)}
          onClose={() => setDialog(null)}
        />
      )}
      {dialog?.kind === 'new' && (
        <NewAlbumModal
          parent={dialog.parent}
          pending={create.isPending}
          error={create.error?.message}
          onCreate={(name) => create.mutate({ name, parent: dialog.parent })}
          onClose={() => setDialog(null)}
        />
      )}
    </section>
  )
}

function RenameInput({
  initial,
  pending,
  onSave,
  onCancel,
}: {
  initial: string
  pending: boolean
  onSave: (name: string) => void
  onCancel: () => void
}) {
  const [value, setValue] = useState(initial)
  // Enter, Escape and blur can all end an edit; only the first one counts.
  const done = useRef(false)
  function finish(save: boolean) {
    if (done.current) return
    done.current = true
    if (save && value.trim()) onSave(value.trim())
    else onCancel()
  }
  return (
    <input
      type="text"
      autoFocus
      value={value}
      disabled={pending}
      onFocus={(e) => e.currentTarget.select()}
      onClick={(e) => e.stopPropagation()}
      onDoubleClick={(e) => e.stopPropagation()}
      onChange={(e) => setValue(e.target.value)}
      onBlur={() => finish(true)}
      onKeyDown={(e) => {
        e.stopPropagation()
        if (e.key === 'Enter') finish(true)
        if (e.key === 'Escape') finish(false)
      }}
      className="h-7 min-w-0 flex-1 rounded-md border border-blue-500 bg-white px-2 text-sm outline-none dark:bg-gray-900"
    />
  )
}

type MenuAction = 'new' | 'flatten' | 'delete'

function RowMenu({
  album,
  hasChildren,
  onClose,
  onAction,
}: {
  album: Album
  hasChildren: boolean
  onClose: () => void
  onAction: (kind: MenuAction) => void
}) {
  useEffect(() => {
    function onKey(e: globalThis.KeyboardEvent) {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const item =
    'flex w-full items-center rounded-md px-3 py-1.5 text-left text-sm hover:bg-gray-100 dark:hover:bg-gray-800'
  const items: { kind: MenuAction; label: string; hidden?: boolean; danger?: boolean }[] = [
    { kind: 'new', label: 'New album inside' },
    { kind: 'flatten', label: 'Flatten', hidden: !hasChildren },
    { kind: 'delete', label: 'Delete', danger: true },
  ]
  return (
    <>
      {/* Click-away layer */}
      <div
        className="fixed inset-0 z-40"
        onClick={(e) => {
          e.stopPropagation()
          onClose()
        }}
      />
      <div
        role="menu"
        onClick={(e) => e.stopPropagation()}
        onDoubleClick={(e) => e.stopPropagation()}
        className="absolute right-1 top-9 z-50 w-48 rounded-lg border border-gray-200 bg-white p-1 shadow-lg dark:border-gray-700 dark:bg-gray-900"
      >
        <Link
          to={`/albums/${album.id}`}
          role="menuitem"
          className={`${item} justify-between text-gray-900 dark:text-gray-100`}
        >
          Open album
          <ExternalLink className="h-3.5 w-3.5 text-gray-400" strokeWidth={2} />
        </Link>
        <div className="my-1 border-t border-gray-100 dark:border-gray-800" />
        {items
          .filter((i) => !i.hidden)
          .map((i) => (
            <button
              key={i.kind}
              type="button"
              role="menuitem"
              onClick={() => onAction(i.kind)}
              className={`${item} ${
                i.danger ? 'text-red-600 dark:text-red-400' : 'text-gray-900 dark:text-gray-100'
              }`}
            >
              {i.label}
            </button>
          ))}
      </div>
    </>
  )
}

function NewAlbumModal({
  parent,
  pending,
  error,
  onCreate,
  onClose,
}: {
  parent: Album | null
  pending: boolean
  error?: string
  onCreate: (name: string) => void
  onClose: () => void
}) {
  const [name, setName] = useState('')
  useEffect(() => {
    function onKey(e: globalThis.KeyboardEvent) {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
      <div className="w-full max-w-sm rounded-xl bg-white p-6 shadow-xl dark:bg-gray-900">
        <div className="mb-4 flex items-start justify-between gap-3">
          <h2 className="text-base font-semibold text-gray-900 dark:text-gray-100">
            {parent ? `New album in "${parent.name}"` : 'New album'}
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
        <input
          type="text"
          autoFocus
          placeholder="Name"
          value={name}
          onChange={(e) => setName(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && name.trim() && onCreate(name.trim())}
          className="mb-4 w-full rounded-lg border border-gray-300 px-3 py-2 text-sm dark:border-gray-700 dark:bg-gray-800"
        />
        {parent?.mode === 'plex_visible' && (
          <p className="mb-4 text-xs text-gray-400">
            It'll be a Plex album too, like "{parent.name}". You can change that on the album.
          </p>
        )}
        {error && <p className="mb-3 text-sm text-red-600 dark:text-red-400">{error}</p>}
        <div className="flex justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-gray-300 px-3.5 py-2 text-sm font-medium hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={!name.trim() || pending}
            onClick={() => onCreate(name.trim())}
            className="rounded-lg bg-blue-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50"
          >
            {pending ? 'Creating…' : 'Create'}
          </button>
        </div>
      </div>
    </div>
  )
}
