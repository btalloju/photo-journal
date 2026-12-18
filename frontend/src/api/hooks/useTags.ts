import { useMutation, useQueryClient } from '@tanstack/react-query'

import { apiClient } from '@/api/client'

/** Adds one or more tags to a photo — used by the photo detail page's tag
 * editor. Invalidates both the single-photo query (so the panel's chip list
 * updates) and the Library's photo list (so grid filters like "untagged"
 * stay correct). */
export function useAddPhotoTags(photoRef: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (tagNames: string[]) => {
      const { data, error } = await apiClient.POST('/api/v1/photos/{photo_ref}/tags', {
        params: { path: { photo_ref: photoRef } },
        body: { tags: tagNames },
      })
      if (error) throw error
      return data
    },
    onSuccess: () => {
      // Broad invalidation, not ['photo', photoRef]: usePhoto's actual query
      // key is keyed by whatever ref the URL used (often the short_code),
      // which can differ from this photo.id — a narrower key here would
      // silently never match and the panel would never refetch.
      queryClient.invalidateQueries({ queryKey: ['photo'] })
      queryClient.invalidateQueries({ queryKey: ['photos'] })
    },
  })
}

/** Unlinks one tag from a photo — the tag itself keeps existing globally,
 * this only removes it from this one photo (matches the backend's
 * remove_tags semantics, see core/services/tags.py). */
export function useRemovePhotoTag(photoRef: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (tagName: string) => {
      const { error } = await apiClient.DELETE('/api/v1/photos/{photo_ref}/tags/{tag_name}', {
        params: { path: { photo_ref: photoRef, tag_name: tagName } },
      })
      if (error) throw error
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['photo'] })
      queryClient.invalidateQueries({ queryKey: ['photos'] })
    },
  })
}
