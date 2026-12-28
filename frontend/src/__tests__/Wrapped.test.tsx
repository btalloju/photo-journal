import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { apiClient } from '@/api/client'
import type { YearWrapped } from '@/lib/wrapped'
import * as card from '@/lib/wrappedCard'
import { Wrapped } from '@/pages/Wrapped'
import { makeWrapped } from '@/test/wrappedFixture'

function mockApi(years: number[], wrapped: YearWrapped = makeWrapped()) {
  vi.spyOn(apiClient, 'GET').mockImplementation((async (path: string) => ({
    data: path === '/api/v1/wrapped/years' ? years : wrapped,
    error: undefined,
    response: new Response(),
  })) as unknown as typeof apiClient.GET)
}

function setReducedMotion(matches: boolean) {
  vi.spyOn(window, 'matchMedia').mockImplementation(
    (media) => ({ matches, media }) as MediaQueryList,
  )
}

function renderAt(path = '/wrapped') {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/" element={<p>Library page</p>} />
          <Route path="/wrapped" element={<Wrapped />} />
          <Route path="/wrapped/:year" element={<Wrapped />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('Wrapped', () => {
  beforeEach(() => {
    setReducedMotion(true)
    vi.spyOn(card, 'drawWrappedCard').mockResolvedValue()
  })
  afterEach(() => {
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it('opens the latest year and moves with buttons and arrow keys', async () => {
    mockApi([2026, 2025])
    renderAt()
    expect(await screen.findByText('Your 2026 in photos')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Next' }))
    expect(screen.getByText('You took 120 photos')).toBeInTheDocument()
    await userEvent.keyboard('{ArrowLeft}')
    expect(screen.getByText('Your 2026 in photos')).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Year' })).toHaveValue('2026')
  })

  it('leaves on Escape', async () => {
    mockApi([2026])
    renderAt()
    await screen.findByText('Your 2026 in photos')
    await userEvent.keyboard('{Escape}')
    expect(screen.getByText('Library page')).toBeInTheDocument()
  })

  it('starts paused with reduced motion', async () => {
    mockApi([2026])
    renderAt()
    expect(await screen.findByRole('button', { name: 'Play' })).toBeInTheDocument()
  })

  it('plays by itself and stops when paused', async () => {
    setReducedMotion(false)
    mockApi([2026])
    renderAt()
    await screen.findByText('Your 2026 in photos')
    vi.useFakeTimers()
    fireEvent.keyDown(window, { key: 'ArrowRight' })
    act(() => void vi.advanceTimersByTime(10_000))
    expect(screen.getByText('You chase the evening light')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Pause' }))
    act(() => void vi.advanceTimersByTime(60_000))
    expect(screen.getByText('You chase the evening light')).toBeInTheDocument()
  })

  it('counts down the top five and saves the card', async () => {
    mockApi([2026])
    const save = vi.spyOn(card, 'saveCanvas').mockResolvedValue()
    renderAt()
    await screen.findByText('Your 2026 in photos')
    await userEvent.click(screen.getByRole('button', { name: 'Go to top five' }))
    expect(screen.getByText('Photo number 5')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Show photo 1 of 5' }))
    expect(screen.getByText('Your best photo of the year')).toBeInTheDocument()

    await userEvent.keyboard('{ArrowRight}')
    await userEvent.click(await screen.findByRole('button', { name: 'Save image' }))
    expect(save).toHaveBeenCalledWith(expect.any(HTMLCanvasElement), 'wrapped-2026.png')
    expect(await screen.findByText('Saved to your downloads.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Replay' }))
    expect(screen.getByText('Your 2026 in photos')).toBeInTheDocument()
  })

  it('says what to do when saving fails', async () => {
    mockApi([2026])
    vi.spyOn(card, 'saveCanvas').mockRejectedValue(new Error('no'))
    renderAt()
    await screen.findByText('Your 2026 in photos')
    await userEvent.click(screen.getByRole('button', { name: 'Go to finale' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Save image' }))
    expect(await screen.findByText(/couldn’t be saved/)).toBeInTheDocument()
  })

  function mockFailingYear() {
    vi.spyOn(apiClient, 'GET').mockImplementation((async (path: string) =>
      path === '/api/v1/wrapped/years'
        ? { data: [2026], error: undefined, response: new Response() }
        : { data: undefined, error: { detail: 'no' }, response: new Response() }
    ) as unknown as typeof apiClient.GET)
  }

  it('says loading failed when a year that exists cannot be fetched', async () => {
    mockFailingYear()
    renderAt()
    expect(await screen.findByText('Your year couldn’t be loaded')).toBeInTheDocument()
  })

  it('points to the latest year when the asked-for one has no photos', async () => {
    mockFailingYear()
    renderAt('/wrapped/1999')
    expect(await screen.findByText('No wrap-up for 1999')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'See 2026 instead' })).toBeInTheDocument()
  })

  it('explains an empty library', async () => {
    mockApi([])
    renderAt()
    expect(await screen.findByText('Nothing to wrap up yet')).toBeInTheDocument()
  })
})
