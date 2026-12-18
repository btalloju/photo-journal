import createClient from 'openapi-fetch'

import type { paths } from '@/api/schema'

// Empty string = same origin as the page itself. This is the right default for
// a self-hosted, single-origin deployment (Caddy fronting web+api+mcp on one
// host) — VITE_API_BASE_URL only needs setting for local dev, where the Vite
// dev server (5173) and the API (8000) are genuinely different origins (see
// .env.development). A hardcoded absolute fallback here was a real bug: it got
// baked into the production build and pointed the deployed app at
// http://localhost:8000 regardless of what host it was actually served from.
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? ''

// Paths in the generated schema already include the /api/v1 prefix (they're taken
// verbatim from the OpenAPI spec's path keys), so baseUrl must be just the origin.
export const apiClient = createClient<paths>({ baseUrl: API_BASE_URL })
