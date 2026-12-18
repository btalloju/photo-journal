const WRAPUP_HEADING_RE = /^##\s/m

/** Splits a post's (post-migration, per-photo-block-free) ai_notes section
 * content into its intro and wrap-up halves — everything before the first
 * '## ' line is intro, that line onward is the wrap-up. Matches the
 * convention documented in the design spec and used by
 * scripts/migrate_critique_to_photos.py on the backend (independently
 * implemented there in Python — this is the frontend's read of the same
 * convention, not a shared module, since the two languages don't share code
 * in this project). */
export function splitCritiqueFrame(content: string): { intro: string; wrapup: string } {
  const match = WRAPUP_HEADING_RE.exec(content)
  if (!match) {
    return { intro: content, wrapup: '' }
  }
  return {
    intro: content.slice(0, match.index).trim(),
    wrapup: content.slice(match.index).trim(),
  }
}
