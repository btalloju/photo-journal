import type { ReactNode } from 'react'
import { Fragment } from 'react'
import ReactMarkdown from 'react-markdown'

import { usePhoto } from '@/api/hooks/usePhotos'
import type { components } from '@/api/schema'
import { LazyImage } from '@/components/LazyImage'
import { mediaUrl } from '@/lib/media'
import { cn } from '@/lib/utils'

type PhotoRead = components['schemas']['PhotoRead']

// Matches a short_code (e.g. "4GDI") called out at the start of a heading, the
// convention the MCP-writing agent uses to say "this section is about this
// photo" — e.g. "### 4GDI — the curling vine tendril". Also used to find
// short codes mentioned inline in running text (see ShortCodeSpan below).
const SHORT_CODE_SPLIT_RE = /\b([A-Z0-9]{4})\b/g
const H3_LINE_RE = /^###\s/

/** Headings sometimes call out more than one short_code — e.g.
 * "### LM4E / 69PA — convex mirror reflecting the market" for a near-duplicate
 * cluster. Only the first is treated as the section's "keeper" photo (shown
 * pinned in the sidebar); the rest are just references, resolved the same way
 * inline mentions are — a hover preview, not another full image (see
 * withShortCodeHovers). Returns every match, deduped, in the order found. */
function extractHeadingCodes(text: string): string[] {
  return [...new Set([...text.matchAll(SHORT_CODE_SPLIT_RE)].map((m) => m[1]))]
}

function extractText(node: ReactNode): string {
  if (typeof node === 'string') return node
  if (typeof node === 'number') return String(node)
  if (Array.isArray(node)) return node.map(extractText).join('')
  if (node && typeof node === 'object' && 'props' in node) {
    return extractText((node as { props: { children?: ReactNode } }).props.children)
  }
  return ''
}

/** Splits raw markdown on `### ` heading lines — the per-photo section
 * boundary — so each photo's block can be laid out with its image pinned
 * alongside its own critique text, rather than the image scrolling away
 * within a single flat document. `intro` is everything before the first such
 * heading (the post-level `##` title and overview paragraph). */
function splitByH3(content: string): { intro: string; sections: string[] } {
  const lines = content.split('\n')
  const introLines: string[] = []
  const sectionLines: string[][] = []
  let current: string[] | null = null
  for (const line of lines) {
    if (H3_LINE_RE.test(line)) {
      if (current) sectionLines.push(current)
      current = [line]
    } else if (current) {
      current.push(line)
    } else {
      introLines.push(line)
    }
  }
  if (current) sectionLines.push(current)
  return { intro: introLines.join('\n'), sections: sectionLines.map((l) => l.join('\n')) }
}

function ShortCodeHoverImage({ photo }: { photo: PhotoRead }) {
  return (
    <span className="group/short-code relative inline-block cursor-default border-b border-dotted border-accent/60 font-medium text-accent">
      {photo.short_code}
      <span className="pointer-events-none absolute bottom-full left-1/2 z-20 mb-2 hidden w-64 -translate-x-1/2 overflow-hidden rounded-lg border border-border bg-background shadow-xl group-hover/short-code:block">
        {photo.thumb_path ? (
          <img src={mediaUrl(photo.thumb_path)} alt={photo.short_code} className="block w-full" />
        ) : null}
      </span>
    </span>
  )
}

/** A short_code mentioned in text that isn't one of this post's own photos —
 * e.g. referencing an earlier shot from a different post ("the same vine
 * frame shot earlier (4GDI)"). Resolved with a live lookup rather than left
 * as plain text; a 404 (not actually a short_code) just renders as-is. */
function ResolvedShortCode({ code }: { code: string }) {
  const { data: photo } = usePhoto(code)
  if (!photo) return <>{code}</>
  return <ShortCodeHoverImage photo={photo} />
}

/** Splits a run of text on any 4-char short_code-shaped token, replacing each
 * with a hover-preview span — so "...shots D31R and NEVQ were taken..." shows
 * both photos on hover without needing them to be a heading. Known photos
 * (this post's own) resolve instantly from `photoByCode`; anything else falls
 * back to ResolvedShortCode's live lookup, since a 4-char match here isn't
 * necessarily attached to the post currently being viewed. */
function withShortCodeHovers(text: string, photoByCode: Map<string, PhotoRead>): ReactNode {
  const parts = text.split(SHORT_CODE_SPLIT_RE)
  if (parts.length === 1) return text
  return parts.map((part, i) => {
    if (i % 2 === 0) return <Fragment key={i}>{part}</Fragment>
    const known = photoByCode.get(part)
    return known ? (
      <ShortCodeHoverImage key={i} photo={known} />
    ) : (
      <ResolvedShortCode key={i} code={part} />
    )
  })
}

function processInlineChildren(
  children: ReactNode,
  photoByCode: Map<string, PhotoRead>,
): ReactNode {
  const items = Array.isArray(children) ? children : [children]
  return items.map((child, i) =>
    typeof child === 'string' ? (
      <Fragment key={i}>{withShortCodeHovers(child, photoByCode)}</Fragment>
    ) : (
      child
    ),
  )
}

/** Small always-visible label on a pinned sidebar photo — lets you match the
 * image back to the short_code it's discussed under (and, once clicked, back
 * to the exact photo's detail page) without hovering. */
function ShortCodeBadge({ code }: { code: string }) {
  return (
    <span className="pointer-events-none absolute bottom-1.5 right-1.5 rounded bg-black/60 px-1.5 py-0.5 font-sans text-[10px] font-medium tracking-wide text-white/90">
      {code}
    </span>
  )
}

/** The one photo a section/heading is "about" — clickable to open its full
 * detail page (same as the Library grid), sized for the sidebar or a smaller
 * inline preview depending on `size`. */
function PinnedPhoto({
  photo,
  size,
  onPhotoClick,
}: {
  photo: PhotoRead
  size: 'sidebar' | 'inline'
  onPhotoClick?: (photo: PhotoRead) => void
}) {
  return (
    <div
      role={onPhotoClick ? 'button' : undefined}
      tabIndex={onPhotoClick ? 0 : undefined}
      onClick={(event) => {
        if (!onPhotoClick) return
        event.stopPropagation()
        onPhotoClick(photo)
      }}
      className={cn(
        'relative overflow-hidden rounded-lg border border-border',
        onPhotoClick ? 'cursor-pointer' : undefined,
        size === 'sidebar' ? 'w-full' : 'w-48 max-w-full',
      )}
    >
      {/* medium, not thumb: at this display width (416px, more on retina)
       * thumb's 480px-long-edge cap is often *narrower* than that for
       * portrait photos, upscaling a soft source image. medium (1600px)
       * comfortably covers it at effectively no extra cost — it's already
       * generated for every photo. */}
      <LazyImage
        src={photo.medium_path ? mediaUrl(photo.medium_path) : null}
        lqip={photo.lqip_base64}
        alt={photo.short_code}
        aspectRatio={`${photo.width} / ${photo.height}`}
      />
      <ShortCodeBadge code={photo.short_code} />
    </div>
  )
}

function makeHeading(
  level: 2 | 3 | 4,
  photoByCode: Map<string, PhotoRead>,
  onPhotoClick?: (photo: PhotoRead) => void,
) {
  const Tag = `h${level}` as const
  return function Heading({ children }: { children?: ReactNode }) {
    const [primaryCode] = extractHeadingCodes(extractText(children))
    const primaryPhoto = primaryCode ? photoByCode.get(primaryCode) : undefined
    return (
      <>
        {primaryPhoto ? (
          <div className="mb-3">
            <PinnedPhoto photo={primaryPhoto} size="inline" onPhotoClick={onPhotoClick} />
          </div>
        ) : null}
        <Tag>{processInlineChildren(children, photoByCode)}</Tag>
      </>
    )
  }
}

function makeInline(Tag: 'p' | 'li' | 'h3', photoByCode: Map<string, PhotoRead>) {
  return function Inline({ children }: { children?: ReactNode }) {
    return <Tag>{processInlineChildren(children, photoByCode)}</Tag>
  }
}

export function MarkdownRenderer({
  content,
  className,
  photos = [],
  onPhotoClick,
}: {
  content: string
  className?: string
  photos?: PhotoRead[]
  /** Called when a pinned sidebar/inline photo is clicked — the caller
   * navigates to that photo's detail page (see PostEditor). Referenced-but-not-pinned
   * photos (hover-only) aren't clickable to navigate, only to preview. */
  onPhotoClick?: (photo: PhotoRead) => void
}) {
  const photoByCode = new Map(photos.map((p) => [p.short_code, p]))
  const { intro, sections } = splitByH3(content)
  const inlineComponents = {
    p: makeInline('p', photoByCode),
    li: makeInline('li', photoByCode),
  }

  return (
    <div
      className={cn(
        'prose-section max-w-none text-foreground',
        '[&_p]:mb-5 [&_p:last-child]:mb-0',
        '[&_a]:text-accent [&_a]:underline [&_a]:decoration-accent/40 [&_a]:underline-offset-4 hover:[&_a]:decoration-accent',
        '[&_strong]:font-semibold',
        '[&_em]:italic',
        '[&_blockquote]:border-l-2 [&_blockquote]:border-accent/40 [&_blockquote]:pl-4 [&_blockquote]:italic [&_blockquote]:text-muted-foreground',
        '[&_ul]:mb-5 [&_ul]:list-disc [&_ul]:pl-6 [&_ol]:mb-5 [&_ol]:list-decimal [&_ol]:pl-6',
        className,
      )}
    >
      {intro.trim() ? (
        <ReactMarkdown
          components={{
            h2: makeHeading(2, photoByCode, onPhotoClick),
            h4: makeHeading(4, photoByCode, onPhotoClick),
            ...inlineComponents,
          }}
        >
          {intro}
        </ReactMarkdown>
      ) : null}

      {sections.map((section, i) => {
        const headingLine = section.match(/^###\s+(.*)$/m)?.[1] ?? ''
        const [primaryCode] = extractHeadingCodes(headingLine)
        const primaryPhoto = primaryCode ? photoByCode.get(primaryCode) : undefined
        return (
          <div key={i} className="mb-10 flex flex-col items-start gap-6 sm:flex-row">
            {primaryPhoto ? (
              <div className="w-full shrink-0 sm:sticky sm:top-6 sm:w-[26rem]">
                <PinnedPhoto photo={primaryPhoto} size="sidebar" onPhotoClick={onPhotoClick} />
              </div>
            ) : null}
            <div className="min-w-0 flex-1">
              <ReactMarkdown components={{ h3: makeInline('h3', photoByCode), ...inlineComponents }}>
                {section}
              </ReactMarkdown>
            </div>
          </div>
        )
      })}
    </div>
  )
}
