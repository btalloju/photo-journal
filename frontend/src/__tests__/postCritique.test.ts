import { describe, expect, it } from 'vitest'

import { splitCritiqueFrame } from '@/lib/postCritique'

describe('splitCritiqueFrame', () => {
  it('treats everything as intro when there is no wrap-up heading', () => {
    const result = splitCritiqueFrame('Just an opening paragraph, no wrap-up.')
    expect(result).toEqual({ intro: 'Just an opening paragraph, no wrap-up.', wrapup: '' })
  })

  it('splits intro from a trailing ## heading', () => {
    const content =
      'Opening paragraph.\n\n## Looking across these photos\n\nA real pattern across the set.'
    const result = splitCritiqueFrame(content)
    expect(result.intro).toBe('Opening paragraph.')
    expect(result.wrapup).toBe('## Looking across these photos\n\nA real pattern across the set.')
  })

  it('returns empty strings for empty content', () => {
    expect(splitCritiqueFrame('')).toEqual({ intro: '', wrapup: '' })
  })
})
