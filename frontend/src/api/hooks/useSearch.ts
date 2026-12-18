import { useQuery } from '@tanstack/react-query'

import { apiClient } from '@/api/client'
import type { paths } from '@/api/schema'

type SearchQuery = NonNullable<paths['/api/v1/search']['get']['parameters']['query']>

/** Searches both posts (title/sections/tags FTS) and photos (camera metadata
 * + tags) in one call — see api/routers/search.py::search_all. Returns
 * `{ posts, photos }`, not a flat list. */
export function useSearch(filters: SearchQuery) {
  const hasAnyFilter = Boolean(filters.q || filters.tags?.length || filters.date_from || filters.date_to)

  return useQuery({
    queryKey: ['search', filters],
    enabled: hasAnyFilter,
    queryFn: async () => {
      const { data, error } = await apiClient.GET('/api/v1/search', {
        params: { query: filters },
      })
      if (error) throw error
      return data
    },
  })
}
