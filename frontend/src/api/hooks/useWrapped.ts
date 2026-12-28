import { useQuery } from '@tanstack/react-query'

import { apiClient } from '@/api/client'

export function useWrappedYears() {
  return useQuery({
    queryKey: ['wrapped', 'years'],
    queryFn: async () => {
      const { data, error } = await apiClient.GET('/api/v1/wrapped/years')
      if (error) throw error
      return data
    },
  })
}

export function useYearWrapped(year: number | undefined) {
  return useQuery({
    queryKey: ['wrapped', year],
    enabled: year != null,
    // A year with no photos is a permanent 404, not worth retrying.
    retry: false,
    // Refetching mid-story could change the slides under the viewer.
    refetchOnWindowFocus: false,
    queryFn: async () => {
      const { data, error } = await apiClient.GET('/api/v1/wrapped/{year}', {
        params: { path: { year: year! } },
      })
      if (error) throw error
      return data
    },
  })
}
