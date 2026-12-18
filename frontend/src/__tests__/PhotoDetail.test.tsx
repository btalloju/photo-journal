import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'

import { apiClient } from '@/api/client'
import { PhotoDetail } from '@/pages/PhotoDetail'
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
    rating: 7.5,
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

function renderAt(path: string, state?: { photoIds: string[] }) {
  const queryClient = new QueryClient({
    defaultOptions: { mutations: { retry: false }, queries: { retry: false } },
  })
  const entry = state ? { pathname: path, state } : path
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[entry]}>
        <Routes>
          <Route path="/photos/:photoRef" element={<PhotoDetail />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('PhotoDetail', () => {
  it('shows the photo, short_code, and rating', async () => {
    vi.spyOn(apiClient, 'GET').mockResolvedValue({
      data: makePhoto(),
      error: undefined,
      response: new Response(),
    } as Awaited<ReturnType<typeof apiClient.GET>>)

    renderAt('/photos/A1B2')

    expect(await screen.findByText('A1B2')).toBeInTheDocument()
    expect(screen.getByRole('spinbutton', { name: /rating/i })).toHaveValue(7.5)
    expect(screen.getByRole('img')).toHaveAttribute('src', expect.stringContaining('abc_medium.jpg'))
  })

  it('shows no prev/next chevrons without a photoIds list', async () => {
    vi.spyOn(apiClient, 'GET').mockResolvedValue({
      data: makePhoto(),
      error: undefined,
      response: new Response(),
    } as Awaited<ReturnType<typeof apiClient.GET>>)

    renderAt('/photos/A1B2')

    await screen.findByText('A1B2')
    expect(screen.queryByLabelText('Previous photo')).not.toBeInTheDocument()
    expect(screen.queryByLabelText('Next photo')).not.toBeInTheDocument()
  })

  it('shows a next chevron when photoIds places this photo first', async () => {
    vi.spyOn(apiClient, 'GET').mockResolvedValue({
      data: makePhoto({ id: 'p1' }),
      error: undefined,
      response: new Response(),
    } as Awaited<ReturnType<typeof apiClient.GET>>)

    renderAt('/photos/p1', { photoIds: ['p1', 'p2'] })

    await screen.findByText('A1B2')
    expect(screen.queryByLabelText('Previous photo')).not.toBeInTheDocument()
    expect(screen.getByLabelText('Next photo')).toBeInTheDocument()
  })

  it('updates rating on blur', async () => {
    vi.spyOn(apiClient, 'GET').mockResolvedValue({
      data: makePhoto(),
      error: undefined,
      response: new Response(),
    } as Awaited<ReturnType<typeof apiClient.GET>>)
    const patchSpy = vi.spyOn(apiClient, 'PATCH').mockResolvedValue({
      data: makePhoto({ rating: 9 }),
      error: undefined,
      response: new Response(),
    } as Awaited<ReturnType<typeof apiClient.PATCH>>)

    renderAt('/photos/A1B2')
    await screen.findByText('A1B2')

    const ratingInput = screen.getByRole('spinbutton', { name: /rating/i })
    await userEvent.clear(ratingInput)
    await userEvent.type(ratingInput, '9')
    await userEvent.tab()

    expect(patchSpy).toHaveBeenCalledWith(
      '/api/v1/photos/{photo_ref}',
      expect.objectContaining({
        params: { path: { photo_ref: '11111111-1111-1111-1111-111111111111' } },
        body: { rating: 9 },
      }),
    )
  })

  it('collapses the critique panel, hiding its content', async () => {
    vi.spyOn(apiClient, 'GET').mockResolvedValue({
      data: makePhoto({ critique_markdown: 'Some critique text' }),
      error: undefined,
      response: new Response(),
    } as Awaited<ReturnType<typeof apiClient.GET>>)

    renderAt('/photos/A1B2')
    await screen.findByText('Some critique text')

    await userEvent.click(screen.getByLabelText('Hide critique panel'))
    expect(screen.queryByText('Some critique text')).not.toBeInTheDocument()

    await userEvent.click(screen.getByLabelText('Show critique panel'))
    expect(await screen.findByText('Some critique text')).toBeInTheDocument()
  })

  it('returns to the originating post on Back after browsing to another photo', async () => {
    vi.spyOn(apiClient, 'GET').mockImplementation(async (_path, options) => {
      const photoRef = (options as { params: { path: { photo_ref: string } } }).params.path
        .photo_ref
      return {
        data: makePhoto({ id: photoRef, short_code: photoRef === 'p1' ? 'AAAA' : 'BBBB' }),
        error: undefined,
        response: new Response(),
      } as Awaited<ReturnType<typeof apiClient.GET>>
    })

    const queryClient = new QueryClient({
      defaultOptions: { mutations: { retry: false }, queries: { retry: false } },
    })
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter
          initialEntries={[
            '/posts/post-1',
            { pathname: '/photos/p1', state: { photoIds: ['p1', 'p2'] } },
          ]}
          initialIndex={1}
        >
          <Routes>
            <Route path="/posts/:postId" element={<p>Post page</p>} />
            <Route path="/photos/:photoRef" element={<PhotoDetail />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    )

    await screen.findByText('AAAA')
    await userEvent.click(screen.getByLabelText('Next photo'))
    await screen.findByText('BBBB')

    await userEvent.click(screen.getByText('← Back'))
    expect(await screen.findByText('Post page')).toBeInTheDocument()
  })

  it('returns to the originating post on Escape after browsing to another photo', async () => {
    vi.spyOn(apiClient, 'GET').mockImplementation(async (_path, options) => {
      const photoRef = (options as { params: { path: { photo_ref: string } } }).params.path
        .photo_ref
      return {
        data: makePhoto({ id: photoRef, short_code: photoRef === 'p1' ? 'AAAA' : 'BBBB' }),
        error: undefined,
        response: new Response(),
      } as Awaited<ReturnType<typeof apiClient.GET>>
    })

    const queryClient = new QueryClient({
      defaultOptions: { mutations: { retry: false }, queries: { retry: false } },
    })
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter
          initialEntries={[
            '/posts/post-1',
            { pathname: '/photos/p1', state: { photoIds: ['p1', 'p2'] } },
          ]}
          initialIndex={1}
        >
          <Routes>
            <Route path="/posts/:postId" element={<p>Post page</p>} />
            <Route path="/photos/:photoRef" element={<PhotoDetail />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    )

    await screen.findByText('AAAA')
    await userEvent.click(screen.getByLabelText('Next photo'))
    await screen.findByText('BBBB')

    await userEvent.keyboard('{Escape}')
    expect(await screen.findByText('Post page')).toBeInTheDocument()
  })
})
