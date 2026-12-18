import { expect, test } from '@playwright/test'

/**
 * §8's minimum E2E flow: import a local photo → create a post via the API
 * (simulating what the agent would do) → see it in Library and Search → edit a
 * section in the UI → see the update persist.
 *
 * Requires the backend `api` service (and `db`) running at API_BASE_URL
 * (default http://localhost:8000) — Playwright's webServer only starts the
 * frontend dev server (see playwright.config.ts), not the backend.
 */

const API_BASE_URL = process.env.VITE_API_BASE_URL ?? 'http://localhost:8000'

test('import, create post, find via search, edit a section', async ({ page, request }) => {
  const suffix = Date.now()
  const checksum = suffix.toString().padStart(64, 'a')

  const photoResp = await request.post(`${API_BASE_URL}/api/v1/photos`, {
    data: {
      source_type: 'local',
      source_ref: `inbox/e2e-${suffix}.jpg`,
      checksum_sha256: checksum,
      mime_type: 'image/jpeg',
      width: 800,
      height: 600,
    },
  })
  expect(photoResp.ok()).toBeTruthy()
  const photo = await photoResp.json()

  const title = `E2E Test Post ${suffix}`
  const postResp = await request.post(`${API_BASE_URL}/api/v1/posts`, {
    data: {
      title,
      post_date: '2026-02-01',
      photo_ids: [photo.short_code],
      sections: { my_notes: 'Original note content.' },
      tags: ['e2e'],
    },
  })
  expect(postResp.ok()).toBeTruthy()
  const post = await postResp.json()

  await page.goto('/')
  await expect(page.getByText(photo.short_code)).toBeVisible()

  await page.goto('/search')
  await page.getByPlaceholder('Search posts by title, notes, or tags…').fill(title)
  await expect(page.getByRole('link', { name: new RegExp(title) })).toBeVisible()
  await page.getByRole('link', { name: new RegExp(title) }).click()

  await expect(page).toHaveURL(new RegExp(post.id))
  await expect(page.getByText('Original note content.')).toBeVisible()

  await page.getByText('Original note content.').click()
  const textarea = page.locator('textarea')
  await textarea.fill('Edited note content.')
  await textarea.blur()

  await page.reload()
  await expect(page.getByText('Edited note content.')).toBeVisible()
})
