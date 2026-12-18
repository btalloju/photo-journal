import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'

import { apiClient } from '@/api/client'
import { PostCritiqueSection } from '@/components/PostCritiqueSection'
import type { components } from '@/api/schema'

type PhotoRead = components['schemas']['PhotoRead']

function makePhoto(overrides: Partial<PhotoRead> = {}): PhotoRead {
  return {
    id: '11111111-1111-1111-1111-111111111111',
    source_type: 'local',
    source_ref: 'inbox/a.jpg',
    storage_path: 'ab/abc.jpg',
    checksum_sha256: 'a'.repeat(64),
    mime_type: 'image/jpeg',
    width: 800,
    height: 600,
    taken_at: null,
    camera_make: null,
    camera_model: null,
    lens: null,
    focal_length_mm: null,
    aperture: null,
    shutter_speed: null,
    iso: null,
    gps_lat: null,
    gps_lng: null,
    rating: null,
    short_code: 'A1B2',
    thumb_path: 'ab/abc_thumb.jpg',
    medium_path: 'ab/abc_medium.jpg',
    lqip_base64: null,
    imported_at: '2026-01-15T10:00:00Z',
    created_at: '2026-01-15T10:00:00Z',
    updated_at: '2026-01-15T10:00:00Z',
    tags: [],
    posts: [],
    ...overrides,
  }
}

function renderWithClient(ui: React.ReactElement) {
  const queryClient = new QueryClient({
    defaultOptions: { mutations: { retry: false }, queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('PostCritiqueSection', () => {
  it('renders intro, then each photo critique block, then wrap-up', () => {
    renderWithClient(
      <PostCritiqueSection
        postId="p1"
        sectionKey="ai_notes"
        label="AI Notes"
        initialContent={'Opening paragraph.\n\n## Looking across these photos\n\nA real pattern.'}
        photos={[
          makePhoto({
            id: 'photo-1',
            short_code: 'C0KY',
            critique_title: 'food stall window',
            critique_markdown: 'Warm light shot.',
          }),
        ]}
      />,
    )

    expect(screen.getByText('Opening paragraph.')).toBeInTheDocument()
    expect(screen.getByText(/C0KY/)).toBeInTheDocument()
    expect(screen.getByText(/food stall window/)).toBeInTheDocument()
    expect(screen.getByText('Warm light shot.')).toBeInTheDocument()
    expect(screen.getByText('A real pattern.')).toBeInTheDocument()
  })

  it('skips photos with no critique_markdown', () => {
    renderWithClient(
      <PostCritiqueSection
        postId="p1"
        sectionKey="ai_notes"
        label="AI Notes"
        initialContent=""
        photos={[makePhoto({ short_code: 'ZZZZ', critique_markdown: null })]}
      />,
    )
    expect(screen.queryByText(/ZZZZ/)).not.toBeInTheDocument()
  })

  it('saves the frame text (not per-photo blocks) on blur when changed', async () => {
    const putSpy = vi.spyOn(apiClient, 'PUT').mockResolvedValue({
      data: { id: 's1', section_template_id: 't1', content_markdown: 'Updated intro.', updated_at: '' },
      error: undefined,
      response: new Response(),
    } as Awaited<ReturnType<typeof apiClient.PUT>>)

    renderWithClient(
      <PostCritiqueSection
        postId="p1"
        sectionKey="ai_notes"
        label="AI Notes"
        initialContent="Old intro."
        photos={[]}
      />,
    )

    await userEvent.click(screen.getByText('Old intro.'))
    const textarea = screen.getByRole('textbox')
    await userEvent.clear(textarea)
    await userEvent.type(textarea, 'Updated intro.')
    await userEvent.tab()

    expect(putSpy).toHaveBeenCalledWith(
      '/api/v1/posts/{post_id}/sections/{section_key}',
      expect.objectContaining({
        params: { path: { post_id: 'p1', section_key: 'ai_notes' } },
        body: { content_markdown: 'Updated intro.', mode: 'replace' },
      }),
    )
  })
})
