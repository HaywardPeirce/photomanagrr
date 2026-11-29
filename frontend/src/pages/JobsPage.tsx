import { JobsTable } from '../components/JobsTable'

export function JobsPage() {
  return (
    <div className="h-full overflow-auto p-5">
      <h1 className="mb-5 text-lg font-semibold text-gray-900 dark:text-gray-100">Jobs</h1>
      <JobsTable />
    </div>
  )
}
