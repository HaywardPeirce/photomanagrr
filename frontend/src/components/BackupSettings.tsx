import { Download } from 'lucide-react'
import { backupDatabaseUrl } from '../api/client'

export function BackupSettings() {
  return (
    <div className="max-w-sm space-y-5">
      <h2 className="text-lg font-semibold text-gray-900 dark:text-gray-100">Backup</h2>
      <p className="text-sm text-gray-500">
        Downloads the current SQLite database file directly. This is the single source of truth
        for all metadata (tags, people, albums, edit history) -- back it up regularly. Derivatives
        and Plex-visible exports are intentionally not included: they're fully regenerable from
        the database plus your original files.
      </p>
      <a
        href={backupDatabaseUrl()}
        download
        className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-blue-700"
      >
        <Download className="h-4 w-4" strokeWidth={2} />
        Download database
      </a>
    </div>
  )
}
