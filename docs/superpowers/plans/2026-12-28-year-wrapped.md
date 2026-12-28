# Year Wrapped Implementation Plan

**Goal:** A full-screen yearly story at `/wrapped`, computed live from the photo library.

**Architecture:** `core/services/wrapped.py` reads one year's light columns and computes everything in
pure Python; two GET routes expose it. The frontend turns the numbers into copy (`lib/wrapped.ts`),
draws slides, and draws the finale card on a canvas that is both the preview and the saved file.

**Spec:** `docs/superpowers/specs/2026-12-28-year-wrapped-design.md`

## Global constraints

No new packages or migrations. Colours are tokens in `src/index.css`. Business logic stays in
`core/services`. mypy strict, ruff, eslint and tsc pass.

## Review focus

- Only one year of photos: no comparison, no false "better" claim.
- Months with no ratings: gaps, no zeros, no NaN.
- A photo at 23:30 on 31 December stays in its own year whatever the server's timezone.
- Photo file missing when the card is drawn: the card still draws and saves.
- One photo in the year: no broken slides, singular wording.

## Tasks

- [x] **1. Numbers.** `core/schemas.py` (`YearWrapped` and parts), `core/services/wrapped.py`
  (`list_wrapped_years(session) -> list[int]`, `get_year_wrapped(session, year) -> YearWrapped`,
  raises `NotFoundError` for an empty year), `api/routers/wrapped.py` (`GET /wrapped/years`,
  `GET /wrapped/{year}`). Tests: `tests/unit/test_wrapped.py`, `tests/integration/test_wrapped.py`.
- [x] **2. Copy and slide choice.** `src/lib/wrapped.ts`; test `src/__tests__/wrapped.test.ts`.
- [x] **3. Player and slides.** `src/pages/Wrapped.tsx`, `src/components/wrapped/*`, route outside the
  app header; test `src/__tests__/Wrapped.test.tsx`.
- [x] **4. Card.** `src/lib/wrappedCard.ts`, drawn at 1080x1920; saved as `wrapped-<year>.png`.
- [x] **5. Check** in a browser against real data, run every CI command, update README and CLAUDE.md.
