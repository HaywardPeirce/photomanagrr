import { useQuery } from '@tanstack/react-query'
import { getActivityRegistry } from '../api/client'

/** The server's action registry (labels and filter options). It only changes
 *  with a deploy, so it's fetched once. */
export function useActivityRegistry() {
  return useQuery({ queryKey: ['activity-registry'], queryFn: getActivityRegistry, staleTime: Infinity })
}
