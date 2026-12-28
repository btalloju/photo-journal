# Year-end wrap-up ("Wrapped") — design spec

Date: 2026-12-28. Status: approved from the clickable mockup.

## Intent

Once a year, a full-screen, tap-through story of what the user shot and how they grew. It is for
enjoying the look back and seeing progress, and optionally for sharing one picture of it.

## What it is

A "Wrapped" link in the top bar opens the latest year that has photos (`/wrapped`), with a picker for
other years (`/wrapped/:year`). Eight slides, each filling the window with one strong colour:

1. Opening: "Your 2026 in photos" over a collage
2. Volume: photos, days out, busiest month; months drawn as stacks of frames
3. Rhythm: peak two hours, favourite weekday, longest streak; hours drawn as a dial
4. Gear: most-used camera + lens, most-used focal length + aperture; drawn as a lens opening
5. Themes: top five photo tags, sized by count
6. Growth: average rating by month, and against last year
7. Top five: counts down from five to one, with a line from each critique
8. Finale: a tall summary card, "Save image" and "Replay"

Plays by itself, with pause, arrow keys, tap left/right and Esc to leave. With reduced motion it
starts paused.

## Rules

- A year is the year in `taken_at`. Undated photos are never guessed from the import date; the
  opening says how many were left out.
- `taken_at` holds the camera's own clock stored as UTC, so every date part is read in UTC.
- The running year is labelled "so far".
- Slides without enough data are skipped: Rhythm under 10 photos, Gear with no camera, Themes under
  3 tags, Growth with fewer than 2 rated months and no rated previous year, Top five with no ratings.
- Headlines must be true of the data. "Your photos got better" needs a higher average than last year.
  Months with no ratings are gaps in the line, not zeros. "Strongest month" needs 5 rated photos.
- "Your best photo" needs a single top rating; when several tie, the slide says how many share it.
  Ties are ordered to favour days not yet shown, never skipping a higher rating.
- The critique line is the first sentence after "What works:", with markdown stripped, dropped if it
  cites another photo's short code, and shortened. Otherwise only the critique title shows.
- Titles drop references to other photos by short code ("the old ferryman from QQ7X").
- Frames per month scale to the busiest month; any month with photos gets at least one frame.
- The saved image must not reveal location: no GPS, and no tags, because tags include place names and
  nothing marks which ones do. (The mockup's "Mostly street and portrait" line became the longest
  streak.) It is drawn in the browser; nothing is uploaded.

## Approaches

1. **Work it out on each visit, on the server (chosen).** New ratings show at once, no migration.
2. Save a yearly snapshot. Faster to open, but freezes mistakes and needs a table and a job.
3. Compute in the browser. No new endpoint, but downloads the whole library's records.

## Non-goals

AI-written text, music, video export, uploading or publishing, an MCP tool, new dependencies.
