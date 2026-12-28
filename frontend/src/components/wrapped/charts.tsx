import type { YearWrapped } from '@/lib/wrapped'
import { formatRating, monthName, peakHour, photosPerFrame } from '@/lib/wrapped'

const initial = (month: number) => monthName(month).charAt(0)

/** Each month is a stack of little frames, like prints piling up. */
export function MonthStacks({ wrapped }: { wrapped: YearWrapped }) {
  const busiest = wrapped.months[wrapped.busiest_month - 1].photo_count
  const perFrame = photosPerFrame(busiest)
  return (
    <figure>
      <svg
        viewBox="0 0 296 252"
        className="w-full"
        role="img"
        aria-label={`Photos per month: ${wrapped.months
          .filter((m) => m.photo_count > 0)
          .map((m) => `${monthName(m.month)} ${m.photo_count}`)
          .join(', ')}`}
      >
        {wrapped.months.map((m, i) => (
          <g key={m.month} fill="currentColor">
            {Array.from({ length: Math.ceil(m.photo_count / perFrame) }, (_, k) => (
              <rect
                key={k}
                x={i * 25}
                y={218 - k * 12}
                width="20"
                height="9"
                rx="1"
                opacity={m.month === wrapped.busiest_month ? 1 : 0.55}
              />
            ))}
            <text x={i * 25 + 10} y="246" textAnchor="middle" fontSize="12">
              {initial(m.month)}
            </text>
          </g>
        ))}
      </svg>
      {perFrame > 1 ? (
        <figcaption className="mt-3 text-sm">Each frame is up to {perFrame} photos.</figcaption>
      ) : null}
    </figure>
  )
}

/** A 24-hour dial with noon at the top and midnight at the bottom. */
export function HourDial({ hours }: { hours: number[] }) {
  const max = Math.max(...hours)
  const peak = peakHour(hours)
  return (
    <svg
      viewBox="0 0 260 260"
      className="w-full"
      role="img"
      aria-label={`Photos by hour of the day, busiest from ${peak}:00 to ${peak + 2}:00`}
    >
      <circle cx="130" cy="130" r="44" fill="none" stroke="currentColor" opacity="0.35" />
      {hours.map((value, hour) => {
        if (value === 0) return null
        const angle = (hour / 24) * 2 * Math.PI + Math.PI / 2
        const outer = 48 + (value / max) * 76
        return (
          <line
            key={hour}
            x1={130 + 44 * Math.cos(angle)}
            y1={130 + 44 * Math.sin(angle)}
            x2={130 + outer * Math.cos(angle)}
            y2={130 + outer * Math.sin(angle)}
            strokeWidth="9"
            className={
              hour === peak || hour === peak + 1 ? 'stroke-wrapped-terracotta' : 'stroke-current'
            }
          />
        )
      })}
      <g fill="currentColor" fontSize="12" textAnchor="middle">
        <text x="130" y="108">noon</text>
        <text x="130" y="160">midnight</text>
      </g>
    </svg>
  )
}

const RIM = 116

/** Seven aperture blades around an opening sized from the real f-number. */
export function LensOpening({ aperture }: { aperture: number }) {
  const radius = Math.min(92, Math.max(16, 58 * Math.sqrt(2 / aperture)))
  const points = Array.from({ length: 7 }, (_, i) => {
    const angle = (i / 7) * 2 * Math.PI
    return [radius * Math.cos(angle), radius * Math.sin(angle)] as const
  })
  return (
    <svg viewBox="0 0 260 296" className="w-full" role="img" aria-label={`Lens at f/${aperture}`}>
      <g transform="translate(130 130)">
        <circle r={RIM} className="fill-wrapped-mist" />
        <polygon points={points.map((p) => p.join(',')).join(' ')} fill="currentColor" />
        {points.map(([x, y], i) => {
          // Each blade edge carries on past its corner until it meets the rim.
          const [nx, ny] = points[(i + 1) % 7]
          const length = Math.hypot(nx - x, ny - y)
          const [dx, dy] = [(nx - x) / length, (ny - y) / length]
          const along = x * dx + y * dy
          const t = -along + Math.sqrt(along * along - radius * radius + RIM * RIM)
          return (
            <line
              key={i}
              x1={x}
              y1={y}
              x2={x + dx * t}
              y2={y + dy * t}
              strokeWidth="2.5"
              className="stroke-wrapped-pine"
            />
          )
        })}
      </g>
      <text x="130" y="284" textAnchor="middle" fontSize="28" fill="currentColor" className="font-serif">
        f/{aperture}
      </text>
    </svg>
  )
}

/** Average rating by month. Unrated months are gaps, never zeros. */
export function RatingLine({ wrapped }: { wrapped: YearWrapped }) {
  const previous = wrapped.previous_average_rating
  const rated = wrapped.months.flatMap((m) =>
    m.average_rating == null ? [] : [{ month: m.month, value: m.average_rating }],
  )
  const values = [...rated.map((r) => r.value), ...(previous == null ? [] : [previous])]
  const middle = (Math.min(...values) + Math.max(...values)) / 2
  const span = Math.max(1, (Math.max(...values) - Math.min(...values)) * 1.2)
  const x = (month: number) => 14 + (month - 1) * 26
  const averages = wrapped.months.map((m) => m.average_rating)
  // Labels go on the side the line isn't: below a point its neighbours rise from.
  const labelBelow = (month: number, value: number) => {
    const near = [averages[month - 2], averages[month]].filter((v) => v != null)
    return near.length > 0 && near.reduce((sum, v) => sum + v - value, 0) > 0
  }
  const y = (value: number) => 120 - ((value - middle) / span) * 150

  return (
    <svg
      viewBox="0 0 320 250"
      className="w-full"
      role="img"
      aria-label={`Average rating by month: ${rated
        .map((r) => `${monthName(r.month)} ${formatRating(r.value)}`)
        .join(', ')}`}
    >
      {previous != null ? (
        <g>
          <line x1="14" x2="300" y1={y(previous)} y2={y(previous)} stroke="currentColor" strokeDasharray="4 4" />
          <text x="300" y={y(previous) + 16} textAnchor="end" fontSize="12" fill="currentColor">
            {wrapped.year - 1} average, {formatRating(previous)}
          </text>
        </g>
      ) : null}
      {rated.slice(1).map((point, i) => {
        const before = rated[i]
        if (point.month !== before.month + 1) return null
        return (
          <line
            key={point.month}
            x1={x(before.month)}
            y1={y(before.value)}
            x2={x(point.month)}
            y2={y(point.value)}
            strokeWidth="4"
            strokeLinecap="round"
            className="stroke-wrapped-terracotta"
          />
        )
      })}
      {rated.map((r) => (
        <g key={r.month}>
          <circle cx={x(r.month)} cy={y(r.value)} r="5" className="fill-wrapped-terracotta" />
          <text x={x(r.month)} y={y(r.value) + (labelBelow(r.month, r.value) ? 22 : -12)} textAnchor="middle" fontSize="12" fill="currentColor">
            {formatRating(r.value)}
          </text>
        </g>
      ))}
      {wrapped.months.map((m) => (
        <text key={m.month} x={x(m.month)} y="240" textAnchor="middle" fontSize="12" fill="currentColor">
          {initial(m.month)}
        </text>
      ))}
    </svg>
  )
}
