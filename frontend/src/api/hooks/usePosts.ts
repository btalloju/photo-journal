import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiClient } from '@/api/client'
import type { components } from '@/api/schema'

type PostCreate = components['schemas']['PostCreate']
type PostUpdate = components['schemas']['PostUpdate']
type UpdateSectionRequest = components['schemas']['UpdateSectionRequest']

export function usePosts() {
  return useQuery({
    queryKey: ['posts'],
    queryFn: async () => {
      const { data, error } = await apiClient.GET('/api/v1/posts')
      if (error) throw error
      return data
    },
  })
}

export function usePost(postId: string | undefined) {
  return useQuery({
    queryKey: ['post', postId],
    enabled: postId != null,
    queryFn: async () => {
      const { data, error } = await apiClient.GET('/api/v1/posts/{post_id}', {
        params: { path: { post_id: postId! } },
      })
      if (error) throw error
      return data
    },
  })
}

export function useCreatePost() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (body: PostCreate) => {
      const { data, error } = await apiClient.POST('/api/v1/posts', { body })
      if (error) throw error
      return data
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['posts'] })
      // Photos attached at creation time (e.g. a Library multi-selection) move
      // out of the "no post" filter, so that view needs to refresh too.
      queryClient.invalidateQueries({ queryKey: ['photos'] })
    },
  })
}

export function useUpdatePost(postId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (body: PostUpdate) => {
      const { data, error } = await apiClient.PATCH('/api/v1/posts/{post_id}', {
        params: { path: { post_id: postId } },
        body,
      })
      if (error) throw error
      return data
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['post', postId] })
      queryClient.invalidateQueries({ queryKey: ['posts'] })
    },
  })
}

export function useUpdatePostSection(postId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async ({
      sectionKey,
      ...body
    }: UpdateSectionRequest & { sectionKey: string }) => {
      const { data, error } = await apiClient.PUT(
        '/api/v1/posts/{post_id}/sections/{section_key}',
        {
          params: { path: { post_id: postId, section_key: sectionKey } },
          body,
        },
      )
      if (error) throw error
      return data
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['post', postId] })
    },
  })
}

export function useAddPhotosToPost(postId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (photoIds: string[]) => {
      const { data, error } = await apiClient.POST('/api/v1/posts/{post_id}/photos', {
        params: { path: { post_id: postId } },
        body: { photo_ids: photoIds },
      })
      if (error) throw error
      return data
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['post', postId] })
    },
  })
}

/** Like useAddPhotosToPost, but for callers that don't know the target post_id
 * until the mutation is actually triggered (e.g. picking a post from a dropdown
 * over a Library multi-selection) — postId is a mutate-time argument instead of
 * baked into the hook at render time, so there's no stale-closure risk. */
export function useAddPhotosToAnyPost() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async ({ postId, photoIds }: { postId: string; photoIds: string[] }) => {
      const { data, error } = await apiClient.POST('/api/v1/posts/{post_id}/photos', {
        params: { path: { post_id: postId } },
        body: { photo_ids: photoIds },
      })
      if (error) throw error
      return data
    },
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({ queryKey: ['post', variables.postId] })
      queryClient.invalidateQueries({ queryKey: ['photos'] })
    },
  })
}

export function useRemovePhotoFromPost(postId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (photoId: string) => {
      const { data, error } = await apiClient.DELETE(
        '/api/v1/posts/{post_id}/photos/{photo_id}',
        { params: { path: { post_id: postId, photo_id: photoId } } },
      )
      if (error) throw error
      return data
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['post', postId] })
    },
  })
}
