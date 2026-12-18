import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'

import { apiClient } from '@/api/client'
import { PhotoCritiquePanel } from '@/components/PhotoCritiquePanel'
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

describe('PhotoCritiquePanel', () => {
  it('shows placeholder text when there is no critique yet', () => {
    renderWithClient(<PhotoCritiquePanel photo={makePhoto()} />)
    expect(screen.getByText('Click to write a critique…')).toBeInTheDocument()
  })

  it('renders existing critique markdown', () => {
    renderWithClient(
      <PhotoCritiquePanel photo={makePhoto({ critique_markdown: 'Strong **contrast**.' })} />,
    )
    expect(screen.getByText('contrast')).toBeInTheDocument()
  })

  it('saves critique text on blur when changed', async () => {
    const patchSpy = vi.spyOn(apiClient, 'PATCH').mockResolvedValue({
      data: makePhoto({ critique_markdown: 'Updated critique' }),
      error: undefined,
      response: new Response(),
    } as Awaited<ReturnType<typeof apiClient.PATCH>>)

    renderWithClient(<PhotoCritiquePanel photo={makePhoto({ critique_markdown: 'Old' })} />)

    await userEvent.click(screen.getByText('Old'))
    const textarea = screen.getByRole('textbox', { name: /critique/i })
    await userEvent.clear(textarea)
    await userEvent.type(textarea, 'Updated critique')
    await userEvent.tab()

    expect(patchSpy).toHaveBeenCalledWith(
      '/api/v1/photos/{photo_ref}',
      expect.objectContaining({
        params: { path: { photo_ref: '11111111-1111-1111-1111-111111111111' } },
        body: { critique_markdown: 'Updated critique' },
      }),
    )
  })

  it('renders existing tags and removes one on click', async () => {
    const deleteSpy = vi.spyOn(apiClient, 'DELETE').mockResolvedValue({
      data: undefined,
      error: undefined,
      response: new Response(),
    } as Awaited<ReturnType<typeof apiClient.DELETE>>)

    renderWithClient(<PhotoCritiquePanel photo={makePhoto({ tags: ['sunset', 'silhouette'] })} />)

    expect(screen.getByText('#sunset')).toBeInTheDocument()
    await userEvent.click(screen.getByLabelText('Remove sunset'))

    expect(deleteSpy).toHaveBeenCalledWith(
      '/api/v1/photos/{photo_ref}/tags/{tag_name}',
      expect.objectContaining({
        params: { path: { photo_ref: '11111111-1111-1111-1111-111111111111', tag_name: 'sunset' } },
      }),
    )
  })

  it('adds a tag on enter', async () => {
    const postSpy = vi.spyOn(apiClient, 'POST').mockResolvedValue({
      data: [],
      error: undefined,
      response: new Response(),
    } as Awaited<ReturnType<typeof apiClient.POST>>)

    renderWithClient(<PhotoCritiquePanel photo={makePhoto()} />)

    const input = screen.getByPlaceholderText('Add a tag…')
    await userEvent.type(input, 'backlit{enter}')

    expect(postSpy).toHaveBeenCalledWith(
      '/api/v1/photos/{photo_ref}/tags',
      expect.objectContaining({
        params: { path: { photo_ref: '11111111-1111-1111-1111-111111111111' } },
        body: { tags: ['backlit'] },
      }),
    )
  })

  it('renders linked posts as links', () => {
    renderWithClient(
      <PhotoCritiquePanel
        photo={makePhoto({ posts: [{ id: 'p1', title: 'Golden Hour' }] })}
      />,
    )
    expect(screen.getByRole('link', { name: 'Golden Hour' })).toHaveAttribute(
      'href',
      '/posts/p1',
    )
  })
})
