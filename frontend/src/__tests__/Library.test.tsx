import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'

import { apiClient } from '@/api/client'
import { Library } from '@/pages/Library'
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
    taken_at: '2026-01-15T10:00:00Z',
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

function renderLibrary() {
  const queryClient = new QueryClient({
    defaultOptions: { mutations: { retry: false }, queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <Library />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('Library import → select all imported', () => {
  it('shows a "Select all imported" button after import, which selects exactly those photos', async () => {
    const existingPhoto = makePhoto({ id: 'existing-1', short_code: 'OLD1' })
    const importedPhoto = makePhoto({ id: 'new-1', short_code: 'NEW1' })

    vi.spyOn(apiClient, 'GET').mockImplementation(async (path) => {
      if (path === '/api/v1/posts') {
        return { data: [], error: undefined, response: new Response() } as Awaited<
          ReturnType<typeof apiClient.GET>
        >
      }
      // /api/v1/photos — imported photo now shows up alongside the existing one
      return {
        data: [importedPhoto, existingPhoto],
        error: undefined,
        response: new Response(),
      } as Awaited<ReturnType<typeof apiClient.GET>>
    })

    vi.spyOn(apiClient, 'POST').mockImplementation(async (path) => {
      if (path === '/api/v1/photos/import/inbox') {
        return {
          data: { imported: [importedPhoto], skipped_duplicates: 0 },
          error: undefined,
          response: new Response(),
        } as Awaited<ReturnType<typeof apiClient.POST>>
      }
      throw new Error(`unexpected POST ${path}`)
    })

    renderLibrary()

    await screen.findByText('OLD1')
    expect(screen.queryByText('Select all imported')).not.toBeInTheDocument()

    await userEvent.click(screen.getByText('Import from inbox'))
    expect(await screen.findByText('1 new')).toBeInTheDocument()

    await userEvent.click(await screen.findByText('Select all imported'))

    expect(await screen.findByText('1 selected')).toBeInTheDocument()
  })

  it('reports RAW backup outcomes alongside the normal import counts', async () => {
    vi.spyOn(apiClient, 'GET').mockImplementation(async (path) => {
      if (path === '/api/v1/posts') {
        return { data: [], error: undefined, response: new Response() } as Awaited<
          ReturnType<typeof apiClient.GET>
        >
      }
      return { data: [], error: undefined, response: new Response() } as Awaited<
        ReturnType<typeof apiClient.GET>
      >
    })

    vi.spyOn(apiClient, 'POST').mockImplementation(async (path) => {
      if (path === '/api/v1/photos/import/inbox') {
        return {
          data: {
            imported: [],
            skipped_duplicates: 0,
            raw_backed_up: 2,
            raw_skipped_existing: 1,
            raw_skipped_unconfigured: 0,
          },
          error: undefined,
          response: new Response(),
        } as Awaited<ReturnType<typeof apiClient.POST>>
      }
      throw new Error(`unexpected POST ${path}`)
    })

    renderLibrary()

    await userEvent.click(screen.getByText('Import from inbox'))

    expect(
      await screen.findByText('2 RAW backed up, 1 RAW already backed up'),
    ).toBeInTheDocument()
  })
})

describe('Library selection download', () => {
  it('shows a Download link for the selected photos pointing at the zip endpoint', async () => {
    const photo = makePhoto({ id: 'photo-1', short_code: 'A1B2' })

    vi.spyOn(apiClient, 'GET').mockImplementation(async (path) => {
      if (path === '/api/v1/posts') {
        return { data: [], error: undefined, response: new Response() } as Awaited<
          ReturnType<typeof apiClient.GET>
        >
      }
      return { data: [photo], error: undefined, response: new Response() } as Awaited<
        ReturnType<typeof apiClient.GET>
      >
    })

    renderLibrary()

    await screen.findByText('A1B2')
    await userEvent.click(screen.getByText('Select'))
    await userEvent.click(screen.getAllByText('A1B2')[0])

    const downloadLink = await screen.findByText('Download')
    expect(downloadLink.closest('a')).toHaveAttribute(
      'href',
      '/api/v1/photos/download?photo_ids=photo-1',
    )
    expect(downloadLink.closest('a')).toHaveAttribute('download')
  })
})

describe('Library sort persistence across photo detail navigation', () => {
  it('keeps the chosen sort after clicking into a photo and hitting Back', async () => {
    const photo = makePhoto({ id: 'p1', short_code: 'A1B2' })

    vi.spyOn(apiClient, 'GET').mockImplementation(async (path) => {
      if (path === '/api/v1/posts') {
        return { data: [], error: undefined, response: new Response() } as Awaited<
          ReturnType<typeof apiClient.GET>
        >
      }
      // Both the Library grid (/api/v1/photos) and the photo detail page
      // (/api/v1/photos/{photo_ref}) resolve the same single photo here.
      return {
        data: path === '/api/v1/photos' ? [photo] : photo,
        error: undefined,
        response: new Response(),
      } as Awaited<ReturnType<typeof apiClient.GET>>
    })

    const queryClient = new QueryClient({
      defaultOptions: { mutations: { retry: false }, queries: { retry: false } },
    })
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/']}>
          <Routes>
            <Route path="/" element={<Library />} />
            <Route path="/photos/:photoRef" element={<PhotoDetail />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    )

    await screen.findByText('A1B2')

    await userEvent.click(screen.getByText(/^Sort:/))
    await userEvent.click(await screen.findByText('Highest rated'))
    expect(await screen.findByText('Sort: Highest rated')).toBeInTheDocument()

    await userEvent.click(screen.getAllByText('A1B2')[0])
    await screen.findByText('← Back')

    await userEvent.click(screen.getByText('← Back'))

    expect(await screen.findByText('Sort: Highest rated')).toBeInTheDocument()
  })
})
