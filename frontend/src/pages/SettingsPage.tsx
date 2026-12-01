import { useState, type ReactNode } from 'react'
import { Navigate, NavLink, useParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Cast,
  Database,
  FolderCog,
  FolderTree,
  HardDrive,
  ListChecks,
  ListTodo,
  Pencil,
  RefreshCw,
  ScrollText,
  type LucideIcon,
} from 'lucide-react'
import { getMediaPaths, listLibraryRoots, scanLibraryRoot, type LibraryRoot } from '../api/client'
import { JobButton, JobStatusLine } from '../components/JobButton'
import { useJobTrigger } from '../lib/useJobs'
import { parseServerDate } from '../lib/serverDate'
import { PlexSettings } from '../components/PlexSettings'
import { FolderAlbumsSettings } from '../components/FolderAlbumsSettings'
import { ConversionDefaultsSettings } from '../components/ConversionDefaultsSettings'
import { BackgroundTasksSettings } from '../components/BackgroundTasksSettings'
import { StorageSettings } from '../components/StorageSettings'
import { BackupSettings } from '../components/BackupSettings'
import { JobsTable } from '../components/JobsTable'
import { NeedsAttention } from '../components/NeedsAttention'
import { LogsSettings } from '../components/LogsSettings'
import { LibraryRootRenameModal } from '../components/LibraryRootRenameModal'
import { JobsBadge } from '../components/JobsBadge'
import { useActiveJobs } from '../lib/useJobs'

const TABS = [
  'library',
  'folders',
  'plex',
  'conversion',
  'background',
  'jobs',
  'logs',
  'storage',
  'backup',
] as const
type SettingsTab = (typeof TABS)[number]

const TAB_LABELS: Record<SettingsTab, string> = {
  library: 'Library',
  folders: 'Folder albums',
  plex: 'Plex',
  conversion: 'Conversion defaults',
  background: 'Background tasks',
  jobs: 'Jobs',
  logs: 'Logs',
  storage: 'Storage',
  backup: 'Backup',
}

const TAB_ICONS: Record<SettingsTab, LucideIcon> = {
  library: FolderCog,
  folders: FolderTree,
  plex: Cast,
  conversion: RefreshCw,
  background: ListChecks,
  jobs: ListTodo,
  logs: ScrollText,
  storage: HardDrive,
  backup: Database,
}

/** Each tab has its own URL (/settings/<tab>) so a refresh stays on it and
 *  it can be linked to directly. Logs has one sub-view, /settings/logs/app. */
export function SettingsPage() {
  const { tab: tabParam, view } = useParams()
  const { data: activeJobs } = useActiveJobs()
  if (!TABS.includes(tabParam as SettingsTab)) return <Navigate to="/settings/library" replace />
  const tab = tabParam as SettingsTab
  if (view !== undefined && !(tab === 'logs' && view === 'app'))
    return <Navigate to={`/settings/${tab}`} replace />

  return (
    <div className="flex h-full flex-col md:flex-row">
      <nav className="flex shrink-0 gap-1 overflow-x-auto border-b border-gray-200 p-3 md:w-52 md:flex-col md:overflow-visible md:border-b-0 md:border-r dark:border-gray-800">
        {TABS.map((t) => {
          const Icon = TAB_ICONS[t]
          return (
            <NavLink
              key={t}
              to={`/settings/${t}`}
              className={({ isActive }) =>
                `flex shrink-0 items-center gap-2.5 whitespace-nowrap rounded-lg px-3 py-2.5 text-left text-sm font-medium transition-colors ${
                  isActive
                    ? 'bg-blue-50 text-blue-700 dark:bg-blue-950 dark:text-blue-300'
                    : 'text-gray-600 hover:bg-gray-100 dark:text-gray-300 dark:hover:bg-gray-800'
                }`
              }
            >
              <Icon className="h-4 w-4 shrink-0" strokeWidth={1.75} />
              {TAB_LABELS[t]}
              {t === 'jobs' && <JobsBadge count={activeJobs?.length ?? 0} compact={false} />}
            </NavLink>
          )
        })}
      </nav>
      <div className="min-h-0 flex-1 overflow-auto p-5">
        {tab === 'library' && (
          <div className="space-y-8">
            <LibraryRootsSettings />
            <MediaPathsSettings />
          </div>
        )}
        {tab === 'folders' && <FolderAlbumsSettings />}
        {tab === 'plex' && <PlexSettings />}
        {tab === 'conversion' && <ConversionDefaultsSettings />}
        {tab === 'background' && <BackgroundTasksSettings />}
        {tab === 'jobs' && (
          <div>
            <h2 className="mb-5 text-lg font-semibold text-gray-900 dark:text-gray-100">Jobs</h2>
            <NeedsAttention />
            <JobsTable />
          </div>
        )}
        {tab === 'logs' && <LogsSettings view={view === 'app' ? 'app' : 'activity'} />}
        {tab === 'storage' && <StorageSettings />}
        {tab === 'backup' && <BackupSettings />}
      </div>
    </div>
  )
}

function LibraryRootsSettings() {
  const { data: roots, isLoading } = useQuery({
    queryKey: ['library-roots'],
    queryFn: listLibraryRoots,
  })

  if (isLoading) return <p className="text-sm text-gray-400">Loading…</p>

  if (!roots || roots.length === 0) {
    return (
      <div className="space-y-2">
        <p className="text-sm text-gray-400">No library roots configured.</p>
        <AddLibraryRootHint />
      </div>
    )
  }

  return (
    <div className="space-y-4">
      <h2 className="text-lg font-semibold text-gray-900 dark:text-gray-100">Library roots</h2>
      <div className="space-y-3">
        {roots.map((root) => (
          <LibraryRootCard key={root.id} root={root} />
        ))}
      </div>
      <AddLibraryRootHint />
    </div>
  )
}

function LibraryRootCard({ root }: { root: LibraryRoot }) {
  const queryClient = useQueryClient()
  const [renaming, setRenaming] = useState(false)
  const scan = useJobTrigger({
    scope: { type: 'scan', targetType: 'library_root', targetId: root.id },
    start: () => scanLibraryRoot(root.id),
    onFinished: () => {
      queryClient.invalidateQueries({ queryKey: ['library-roots'] })
      queryClient.invalidateQueries({ queryKey: ['photos'] })
    },
  })

  return (
    <div className="flex items-center justify-between gap-3 rounded-xl border border-gray-200 p-4 dark:border-gray-800">
      <div className="min-w-0 space-y-0.5">
        <p className="truncate font-medium text-gray-900 dark:text-gray-100">
          {root.label} {!root.enabled && <span className="text-xs text-gray-400">(disabled)</span>}
        </p>
        <p className="truncate text-xs text-gray-500">{root.container_path}</p>
        <p className="text-xs text-gray-400">
          {root.photo_count} photo(s)
          {root.last_scan_at &&
            ` · last scanned ${parseServerDate(root.last_scan_at).toLocaleString()}`}
        </p>
        <JobStatusLine trigger={scan} />
      </div>
      <div className="flex shrink-0 items-center gap-2">
        <JobButton
          trigger={scan}
          idleLabel="Scan now"
          activeLabel="Scanning"
          retryLabel="Retry scan"
          disabled={!root.enabled}
          className="rounded-lg bg-blue-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-blue-700"
        />
        <button
          type="button"
          onClick={() => setRenaming(true)}
          aria-label={`Rename ${root.label}`}
          title="Rename"
          className="rounded-lg border border-gray-300 p-2 text-gray-500 hover:bg-gray-50 hover:text-gray-800 dark:border-gray-700 dark:hover:bg-gray-800 dark:hover:text-gray-200"
        >
          <Pencil className="h-4 w-4" strokeWidth={1.75} />
        </button>
      </div>
      {renaming && <LibraryRootRenameModal root={root} onClose={() => setRenaming(false)} />}
    </div>
  )
}

function EnvCode({ children }: { children: ReactNode }) {
  return <code className="rounded-md bg-gray-100 px-1.5 py-0.5 dark:bg-gray-800">{children}</code>
}

/** Roots come from env vars + Docker mounts (both fixed at container start),
 *  so there's no in-app "Add root" -- this explains the manual route instead. */
function AddLibraryRootHint() {
  return (
    <p className="text-xs text-gray-400">
      To add a root, add <EnvCode>LIBRARY_ROOT_&lt;KEY&gt;_HOST_PATH</EnvCode>,{' '}
      <EnvCode>_CONTAINER_PATH</EnvCode> and <EnvCode>_LABEL</EnvCode> entries to .env, add a
      matching read-only volume to docker-compose.yml, then restart with{' '}
      <EnvCode>docker compose up -d</EnvCode>. See .env.example for an example.
    </p>
  )
}

function MediaPathsSettings() {
  const { data: paths, isLoading } = useQuery({ queryKey: ['media-paths'], queryFn: getMediaPaths })

  if (isLoading) return <p className="text-sm text-gray-400">Loading…</p>
  if (!paths) return null

  return (
    <div className="space-y-4">
      <h2 className="text-lg font-semibold text-gray-900 dark:text-gray-100">Output</h2>
      <p className="text-xs text-gray-400">
        Where photomanagrr writes everything it generates -- thumbnails, viewable conversions,
        edit renders, and Plex-visible album symlinks. Originals in the library roots above are
        never written to.
      </p>
      <div className="rounded-xl border border-gray-200 p-4 dark:border-gray-800">
        <p className="truncate font-medium text-gray-900 dark:text-gray-100">Shared media root</p>
        <p className="truncate text-xs text-gray-500">{paths.family_media_container_path}</p>
        <dl className="mt-3 space-y-1.5 text-xs">
          <div className="flex gap-1.5">
            <dt className="shrink-0 text-gray-400">Derivatives:</dt>
            <dd className="truncate text-gray-600 dark:text-gray-300">{paths.derivatives_dir}</dd>
          </div>
          <div className="flex gap-1.5">
            <dt className="shrink-0 text-gray-400">Plex export:</dt>
            <dd className="truncate text-gray-600 dark:text-gray-300">{paths.plex_export_dir}</dd>
          </div>
        </dl>
      </div>
    </div>
  )
}
