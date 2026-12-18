import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { TagChip } from '@/components/TagChip'

describe('TagChip', () => {
  it('renders its label', () => {
    render(<TagChip>golden-hour</TagChip>)
    expect(screen.getByText('golden-hour')).toBeInTheDocument()
  })
})
