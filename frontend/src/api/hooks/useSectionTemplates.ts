import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiClient } from '@/api/client'
import type { components } from '@/api/schema'

type SectionTemplateCreate = components['schemas']['SectionTemplateCreate']
type SectionTemplateUpdate = components['schemas']['SectionTemplateUpdate']

export function useSectionTemplates() {
  return useQuery({
    queryKey: ['section-templates'],
    queryFn: async () => {
      const { data, error } = await apiClient.GET('/api/v1/section-templates')
      if (error) throw error
      return data
    },
  })
}

export function useCreateSectionTemplate() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (body: SectionTemplateCreate) => {
      const { data, error } = await apiClient.POST('/api/v1/section-templates', { body })
      if (error) throw error
      return data
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['section-templates'] })
    },
  })
}

export function useUpdateSectionTemplate() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async ({
      templateId,
      ...body
    }: SectionTemplateUpdate & { templateId: string }) => {
      const { data, error } = await apiClient.PATCH('/api/v1/section-templates/{template_id}', {
        params: { path: { template_id: templateId } },
        body,
      })
      if (error) throw error
      return data
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['section-templates'] })
    },
  })
}
