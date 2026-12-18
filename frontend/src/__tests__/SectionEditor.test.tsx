import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { apiClient } from '@/api/client'
import { SectionEditor } from '@/components/SectionEditor'

function renderWithClient(ui: React.ReactElement) {
  const queryClient = new QueryClient({
    defaultOptions: { mutations: { retry: false }, queries: { retry: false } },
  })
  return render(<QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>)
}

describe('SectionEditor', () => {
  it('shows placeholder text when content is empty', () => {
    renderWithClient(
      <SectionEditor postId="p1" sectionKey="my_notes" label="My Notes" initialContent="" />,
    )
    expect(screen.getByText('My Notes')).toBeInTheDocument()
    expect(screen.getByText('Click to write…')).toBeInTheDocument()
  })

  it('renders existing markdown content', () => {
    renderWithClient(
      <SectionEditor
        postId="p1"
        sectionKey="my_notes"
        label="My Notes"
        initialContent="Hello **world**"
      />,
    )
    expect(screen.getByText('world')).toBeInTheDocument()
  })

  it('switches to a textarea on click and saves on blur when changed', async () => {
    const putSpy = vi.spyOn(apiClient, 'PUT').mockResolvedValue({
      data: { id: 's1', section_template_id: 't1', content_markdown: 'Updated', updated_at: '' },
      error: undefined,
      response: new Response(),
    } as Awaited<ReturnType<typeof apiClient.PUT>>)

    renderWithClient(
      <SectionEditor postId="p1" sectionKey="my_notes" label="My Notes" initialContent="Old" />,
    )

    await userEvent.click(screen.getByText('Old'))
    const textarea = screen.getByRole('textbox')
    await userEvent.clear(textarea)
    await userEvent.type(textarea, 'Updated')
    await userEvent.tab()

    expect(putSpy).toHaveBeenCalledWith(
      '/api/v1/posts/{post_id}/sections/{section_key}',
      expect.objectContaining({
        params: { path: { post_id: 'p1', section_key: 'my_notes' } },
        body: { content_markdown: 'Updated', mode: 'replace' },
      }),
    )
  })
})
