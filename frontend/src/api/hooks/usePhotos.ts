import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiClient } from '@/api/client'
import type { paths } from '@/api/schema'

type PhotoListQuery = NonNullable<paths['/api/v1/photos']['get']['parameters']['query']>
type PhotoListFilters = Omit<PhotoListQuery, 'limit' | 'offset'>

const PHOTOS_PAGE_SIZE = 60

/** The Library grid — paginated (60/page), loading more as you scroll, rather
 * than fetching the whole library (and re-running its tag/post enrichment
 * queries) on every visit regardless of how many photos exist. */
export function useInfinitePhotos(filters: PhotoListFilters = {}) {
  return useInfiniteQuery({
    queryKey: ['photos', filters],
    initialPageParam: 0,
    queryFn: async ({ pageParam }) => {
      const { data, error } = await apiClient.GET('/api/v1/photos', {
        params: { query: { ...filters, limit: PHOTOS_PAGE_SIZE, offset: pageParam } },
      })
      if (error) throw error
      return data ?? []
    },
    getNextPageParam: (lastPage, allPages) =>
      lastPage.length === PHOTOS_PAGE_SIZE
        ? allPages.reduce((n, page) => n + page.length, 0)
        : undefined,
  })
}

export function usePhoto(photoRef: string | undefined) {
  return useQuery({
    queryKey: ['photo', photoRef],
    enabled: photoRef != null,
    // No retry: this also backs speculative short-code lookups (see
    // MarkdownRenderer's cross-post hover resolution) where a 404 usually
    // means "this 4-char token wasn't actually a short code" — a permanent,
    // not transient, failure not worth retrying.
    retry: false,
    queryFn: async () => {
      const { data, error } = await apiClient.GET('/api/v1/photos/{photo_ref}', {
        params: { path: { photo_ref: photoRef! } },
      })
      if (error) throw error
      return data
    },
  })
}

export function useImportLocalPhoto() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (path: string) => {
      const { data, error } = await apiClient.POST('/api/v1/photos/import/local', {
        body: { path },
      })
      if (error) throw error
      return data
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['photos'] })
    },
  })
}

export function useImportInbox() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async () => {
      const { data, error } = await apiClient.POST('/api/v1/photos/import/inbox')
      if (error) throw error
      return data
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['photos'] })
    },
  })
}

export function useDeletePhoto() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (photoRef: string) => {
      const { error } = await apiClient.DELETE('/api/v1/photos/{photo_ref}', {
        params: { path: { photo_ref: photoRef } },
      })
      if (error) throw error
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['photos'] })
      // A post that had this photo attached needs to drop it from its own view too.
      queryClient.invalidateQueries({ queryKey: ['post'] })
    },
  })
}

export function useUpdatePhoto() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async ({
      photoRef,
      rating,
      critique_markdown,
    }: {
      photoRef: string
      rating?: number | null
      critique_markdown?: string | null
    }) => {
      const body: { rating?: number | null; critique_markdown?: string | null } = {}
      if (rating !== undefined) body.rating = rating
      if (critique_markdown !== undefined) body.critique_markdown = critique_markdown
      const { data, error } = await apiClient.PATCH('/api/v1/photos/{photo_ref}', {
        params: { path: { photo_ref: photoRef } },
        body,
      })
      if (error) throw error
      return data
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['photos'] })
      queryClient.invalidateQueries({ queryKey: ['photo'] })
      queryClient.invalidateQueries({ queryKey: ['post'] })
    },
  })
}

export function useUploadPhoto() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (file: File) => {
      const body = new FormData()
      body.append('file', file)
      // @ts-expect-error — openapi-fetch's generated body type for a multipart
      // endpoint is the decoded object shape, but the wire format (and what the
      // client actually accepts at runtime) is FormData.
      const { data, error } = await apiClient.POST('/api/v1/photos/upload', { body })
      if (error) throw error
      return data
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['photos'] })
    },
  })
}
