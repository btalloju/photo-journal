export const CARD_WIDTH = 1080
export const CARD_HEIGHT = 1920
const PHOTO_HEIGHT = 790
const MARGIN = 80

async function loadPhoto(url: string): Promise<ImageBitmap | null> {
  try {
    // Fetched fresh rather than reused from an <img>: a copy cached without CORS
    // headers would taint the canvas in dev (API on another port) and block saving.
    const response = await fetch(url, { cache: 'no-store' })
    if (!response.ok) return null
    return await createImageBitmap(await response.blob())
  } catch {
    return null
  }
}

function wrapText(ctx: CanvasRenderingContext2D, text: string, maxWidth: number): string[] {
  const lines: string[] = []
  let line = ''
  for (const word of text.split(' ')) {
    const next = line ? `${line} ${word}` : word
    if (line && ctx.measureText(next).width > maxWidth) {
      lines.push(line)
      line = word
    } else {
      line = next
    }
  }
  return [...lines, line]
}

/** Draws the finale card. The same canvas is shown on the slide and saved, so the
 * preview can't differ from the file. Nothing leaves the browser, and pixels drawn
 * to a canvas carry no EXIF, so no GPS either. */
export async function drawWrappedCard(
  canvas: HTMLCanvasElement,
  { title, lines, photoUrl }: { title: string; lines: string[]; photoUrl: string | null },
): Promise<void> {
  // Everything slow first, so the drawing itself happens in one go.
  const [photo] = await Promise.all([
    photoUrl ? loadPhoto(photoUrl) : null,
    document.fonts.load('500 120px "Fraunces Variable"'),
    document.fonts.load('400 54px "Inter Variable"'),
  ])
  const ctx = canvas.getContext('2d')
  if (!ctx) throw new Error('Canvas is not available')
  const tokens = getComputedStyle(document.documentElement)
  const color = (name: string) => tokens.getPropertyValue(`--wrapped-${name}`).trim()

  ctx.fillStyle = color('paper')
  ctx.fillRect(0, 0, CARD_WIDTH, CARD_HEIGHT)
  ctx.fillStyle = color('ochre')
  ctx.fillRect(0, 0, CARD_WIDTH, PHOTO_HEIGHT)
  if (photo) {
    const scale = Math.max(CARD_WIDTH / photo.width, PHOTO_HEIGHT / photo.height)
    const sw = CARD_WIDTH / scale
    const sh = PHOTO_HEIGHT / scale
    ctx.drawImage(
      photo,
      (photo.width - sw) / 2, (photo.height - sh) / 2, sw, sh,
      0, 0, CARD_WIDTH, PHOTO_HEIGHT,
    )
    photo.close()
  }

  ctx.fillStyle = color('ink')
  ctx.textBaseline = 'alphabetic'
  ctx.font = '500 120px "Fraunces Variable", Georgia, serif'
  wrapText(ctx, title, CARD_WIDTH - MARGIN * 2).forEach((line, i) => {
    ctx.fillText(line, MARGIN, PHOTO_HEIGHT + 170 + i * 128)
  })
  ctx.font = '400 54px "Inter Variable", sans-serif'
  lines.forEach((line, i) => {
    ctx.fillText(line, MARGIN, CARD_HEIGHT - 100 - (lines.length - 1 - i) * 92)
  })
}

export async function saveCanvas(canvas: HTMLCanvasElement, filename: string): Promise<void> {
  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/png'))
  if (!blob) throw new Error('The picture could not be created')
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 10_000)
}
