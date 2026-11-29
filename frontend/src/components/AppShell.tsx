import { useEffect, useState } from 'react'
import { NavLink, Outlet } from 'react-router-dom'
import {
  FolderOpen,
  Image,
  ListChecks,
  PanelLeftClose,
  PanelLeftOpen,
  ScrollText,
  Settings,
  Users,
} from 'lucide-react'
import { useMediaQuery } from '../lib/useMediaQuery'
import { useActiveJobs } from '../lib/useJobs'

const NAV_ITEMS = [
  { to: '/library', label: 'Library', icon: Image },
  { to: '/albums', label: 'Albums', icon: FolderOpen },
  { to: '/people', label: 'People', icon: Users },
  { to: '/jobs', label: 'Jobs', icon: ListChecks },
  { to: '/logs', label: 'Logs', icon: ScrollText },
  { to: '/settings', label: 'Settings', icon: Settings },
]

/** Count of queued/running jobs, shown on the Jobs nav item. */
function JobsBadge({ count, compact }: { count: number; compact: boolean }) {
  if (count === 0) return null
  return (
    <span
      className={`inline-flex min-w-5 items-center justify-center rounded-full bg-blue-600 px-1.5 text-[11px] font-semibold leading-5 text-white tabular-nums ${
        compact ? 'absolute -right-2 -top-1.5' : 'ml-auto'
      }`}
    >
      {count}
    </span>
  )
}

export function AppShell() {
  const isMobile = useMediaQuery('(max-width: 768px)')
  const { data: activeJobs } = useActiveJobs()
  const activeJobCount = activeJobs?.length ?? 0
  const jobsTitle =
    activeJobCount > 0 ? `Jobs (${activeJobCount} running or queued)` : 'Jobs'
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem('sidebar-collapsed') === '1')

  useEffect(() => {
    localStorage.setItem('sidebar-collapsed', collapsed ? '1' : '0')
  }, [collapsed])

  if (isMobile) {
    return (
      <div className="flex h-dvh w-screen flex-col bg-white dark:bg-gray-950">
        <main className="min-h-0 flex-1 overflow-hidden pb-16">
          <Outlet />
        </main>
        <nav className="fixed inset-x-0 bottom-0 z-30 flex border-t border-gray-200 bg-white/95 backdrop-blur dark:border-gray-800 dark:bg-gray-950/95">
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              className={({ isActive }) =>
                `flex flex-1 flex-col items-center gap-1 py-2.5 text-xs font-medium ${
                  isActive ? 'text-blue-600 dark:text-blue-400' : 'text-gray-500 dark:text-gray-400'
                }`
              }
            >
              <span className="relative">
                <item.icon className="h-5 w-5" strokeWidth={1.75} />
                {item.to === '/jobs' && <JobsBadge count={activeJobCount} compact />}
              </span>
              {item.label}
            </NavLink>
          ))}
        </nav>
      </div>
    )
  }

  return (
    <div className="flex h-dvh w-screen bg-white dark:bg-gray-950">
      <aside
        className={`flex flex-col border-r border-gray-200 bg-white transition-all dark:border-gray-800 dark:bg-gray-950 ${
          collapsed ? 'w-16' : 'w-60'
        }`}
      >
        <div className="flex items-center justify-between px-4 py-5">
          {!collapsed && (
            <span className="truncate text-lg font-semibold tracking-tight text-gray-900 dark:text-gray-100">
              photomanagrr
            </span>
          )}
          <button
            type="button"
            onClick={() => setCollapsed((c) => !c)}
            className="shrink-0 rounded-lg p-1.5 text-gray-400 hover:bg-gray-100 hover:text-gray-600 dark:hover:bg-gray-800 dark:hover:text-gray-300"
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          >
            {collapsed ? (
              <PanelLeftOpen className="h-5 w-5" strokeWidth={1.75} />
            ) : (
              <PanelLeftClose className="h-5 w-5" strokeWidth={1.75} />
            )}
          </button>
        </div>
        <nav className="flex flex-col gap-1 px-3">
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              title={item.to === '/jobs' ? jobsTitle : item.label}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors ${
                  isActive
                    ? 'bg-blue-50 text-blue-700 dark:bg-blue-950 dark:text-blue-300'
                    : 'text-gray-600 hover:bg-gray-100 dark:text-gray-300 dark:hover:bg-gray-800'
                }`
              }
            >
              <span className="relative shrink-0">
                <item.icon className="h-5 w-5" strokeWidth={1.75} />
                {item.to === '/jobs' && collapsed && <JobsBadge count={activeJobCount} compact />}
              </span>
              {!collapsed && item.label}
              {item.to === '/jobs' && !collapsed && (
                <JobsBadge count={activeJobCount} compact={false} />
              )}
            </NavLink>
          ))}
        </nav>
      </aside>
      <main className="min-h-0 flex-1 overflow-hidden">
        <Outlet />
      </main>
    </div>
  )
}
