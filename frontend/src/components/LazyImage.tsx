import { useState } from 'react'

import { cn } from '@/lib/utils'

export function LazyImage({
  src,
  lqip,
  alt,
  aspectRatio,
  className,
}: {
  src: string | null | undefined
  lqip?: string | null
  alt: string
  aspectRatio?: string
  className?: string
}) {
  const [loaded, setLoaded] = useState(false)

  return (
    <div className={cn('relative overflow-hidden bg-muted', className)} style={{ aspectRatio }}>
      {lqip ? (
        <img
          src={lqip}
          alt=""
          aria-hidden="true"
          className={cn(
            'absolute inset-0 h-full w-full scale-105 object-cover blur-md transition-opacity duration-500',
            loaded && 'opacity-0',
          )}
        />
      ) : null}
      {src ? (
        <img
          src={src}
          alt={alt}
          loading="lazy"
          onLoad={() => setLoaded(true)}
          className={cn(
            'absolute inset-0 h-full w-full object-cover transition-opacity duration-500',
            loaded ? 'opacity-100' : 'opacity-0',
          )}
        />
      ) : null}
    </div>
  )
}
