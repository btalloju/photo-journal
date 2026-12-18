import { cn } from '@/lib/utils'

export function TagChip({ children, className }: { children: string; className?: string }) {
  return (
    <span
      className={cn(
        'inline-flex items-center rounded-full border border-border bg-secondary px-2.5 py-0.5 font-sans text-[0.6875rem] font-medium uppercase tracking-wide text-muted-foreground',
        className,
      )}
    >
      {children}
    </span>
  )
}
