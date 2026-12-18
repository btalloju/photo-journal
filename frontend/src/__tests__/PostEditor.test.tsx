import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'

import { apiClient } from '@/api/client'
import { PhotoDetail } from '@/pages/PhotoDetail'
import { PostEditor } from '@/pages/PostEditor'
import type { components } from '@/api/schema'

type PhotoRead = components['schemas']['PhotoRead']
type PostDetailRead = components['schemas']['PostDetailRead']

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

function makePost(photos: PhotoRead[]): PostDetailRead {
  return {
    id: 'post-1',
    title: 'Test Post',
    slug: 'test-post',
    post_date: '2026-01-15',
    status: 'draft',
    created_at: '2026-01-15T10:00:00Z',
    updated_at: '2026-01-15T10:00:00Z',
    sections: [],
    photos,
    tags: [],
  }
}

function photoOrderInGrid(): string[] {
  return screen.getAllByText(/^[A-Z0-9]{4}$/).map((el) => el.textContent ?? '')
}

describe('PostEditor photo sort', () => {
  it('sorts the photo grid by rating and preserves it across a photo-detail round trip', async () => {
    const photos = [
      makePhoto({ id: 'p1', short_code: 'AAAA', rating: 5 }),
      makePhoto({ id: 'p2', short_code: 'BBBB', rating: 9 }),
      makePhoto({ id: 'p3', short_code: 'CCCC', rating: null }),
      makePhoto({ id: 'p4', short_code: 'DDDD', rating: 7 }),
    ]
    const post = makePost(photos)

    vi.spyOn(apiClient, 'GET').mockImplementation(async (path, options) => {
      if (path === '/api/v1/posts/{post_id}') {
        return { data: post, error: undefined, response: new Response() } as Awaited<
          ReturnType<typeof apiClient.GET>
        >
      }
      if (path === '/api/v1/section-templates') {
        return { data: [], error: undefined, response: new Response() } as Awaited<
          ReturnType<typeof apiClient.GET>
        >
      }
      if (path === '/api/v1/photos/{photo_ref}') {
        const photoRef = (options as { params: { path: { photo_ref: string } } }).params.path
          .photo_ref
        const photo = photos.find((p) => p.id === photoRef)
        return { data: photo, error: undefined, response: new Response() } as Awaited<
          ReturnType<typeof apiClient.GET>
        >
      }
      throw new Error(`unexpected GET ${path}`)
    })

    const queryClient = new QueryClient({
      defaultOptions: { mutations: { retry: false }, queries: { retry: false } },
    })
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/posts/post-1']}>
          <Routes>
            <Route path="/posts/:postId" element={<PostEditor />} />
            <Route path="/photos/:photoRef" element={<PhotoDetail />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    )

    await screen.findByText('Test Post')
    expect(photoOrderInGrid()).toEqual(['AAAA', 'BBBB', 'CCCC', 'DDDD'])

    await userEvent.click(screen.getByText('Sort: Post order'))
    await userEvent.click(await screen.findByText('Highest rated'))

    // Highest to lowest rating, unrated (CCCC) sinks to the bottom.
    expect(photoOrderInGrid()).toEqual(['BBBB', 'DDDD', 'AAAA', 'CCCC'])

    // Clicking into a photo carries the sorted order (next/prev navigation).
    await userEvent.click(screen.getAllByText('BBBB')[0])
    await screen.findByText('← Back')
    expect(screen.getByLabelText('Next photo')).toBeInTheDocument()

    // ...and Back returns with the sort still applied (URL-backed, not local state).
    await userEvent.click(screen.getByText('← Back'))
    await screen.findByText('Test Post')
    expect(screen.getByText('Sort: Highest rated')).toBeInTheDocument()
    expect(photoOrderInGrid()).toEqual(['BBBB', 'DDDD', 'AAAA', 'CCCC'])
  })

  it("doesn't reorder the critique section's per-photo blocks when the grid sort changes", async () => {
    const photos = [
      makePhoto({
        id: 'p1',
        short_code: 'AAAA',
        rating: 3,
        critique_markdown: 'First critique.',
      }),
      makePhoto({
        id: 'p2',
        short_code: 'BBBB',
        rating: 9,
        critique_markdown: 'Second critique.',
      }),
    ]
    const post = {
      ...makePost(photos),
      sections: [
        {
          id: 's1',
          section_template_id: 't1',
          content_markdown: 'Intro.',
          updated_at: '2026-01-15T10:00:00Z',
        },
      ],
    }

    vi.spyOn(apiClient, 'GET').mockImplementation(async (path) => {
      if (path === '/api/v1/posts/{post_id}') {
        return { data: post, error: undefined, response: new Response() } as Awaited<
          ReturnType<typeof apiClient.GET>
        >
      }
      if (path === '/api/v1/section-templates') {
        return {
          data: [{ id: 't1', key: 'ai_notes', label: 'AI Notes', position: 0 }],
          error: undefined,
          response: new Response(),
        } as Awaited<ReturnType<typeof apiClient.GET>>
      }
      throw new Error(`unexpected GET ${path}`)
    })

    const queryClient = new QueryClient({
      defaultOptions: { mutations: { retry: false }, queries: { retry: false } },
    })
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/posts/post-1']}>
          <Routes>
            <Route path="/posts/:postId" element={<PostEditor />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    )

    await screen.findByText('Test Post')
    await userEvent.click(screen.getByText('Sort: Post order'))
    await userEvent.click(await screen.findByText('Highest rated'))

    const critiqueOrder = screen
      .getAllByText(/critique\./)
      .map((el) => el.textContent)
    expect(critiqueOrder).toEqual(['First critique.', 'Second critique.'])
  })
})
