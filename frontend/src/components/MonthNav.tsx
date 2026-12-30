import { ChevronLeft, ChevronRight } from 'lucide-react'
import { addMonths, currentMonth } from '../utils/format'
import { cn } from './ui'

export default function MonthNav({
  month,
  onChange,
  className = '',
}: {
  month: string
  onChange: (month: string) => void
  className?: string
}) {
  const cur = currentMonth()
  return (
    <div className={cn('inline-flex min-h-11 max-w-full items-center gap-0.5 rounded-lg border border-line bg-surface p-1 shadow-card lg:h-10 lg:min-h-0', className)}>
      <button
        type="button"
        onClick={() => onChange(addMonths(month, -1))}
        className="inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-md text-muted transition hover:bg-hover hover:text-ink"
        aria-label="Previous month"
      >
        <ChevronLeft className="h-4 w-4" />
      </button>
      <input
        type="month"
        value={month}
        onChange={(e) => e.target.value && onChange(e.target.value)}
        className="h-8 cursor-pointer rounded-md border-0 bg-transparent px-1.5 text-[13px] font-semibold text-ink outline-none focus:ring-2 focus:ring-brand/20"
        aria-label="Select month"
      />
      <button
        type="button"
        onClick={() => onChange(addMonths(month, 1))}
        className="inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-md text-muted transition hover:bg-hover hover:text-ink"
        aria-label="Next month"
      >
        <ChevronRight className="h-4 w-4" />
      </button>
      {month !== cur && (
        <button
          type="button"
          onClick={() => onChange(cur)}
          className="ml-0.5 h-8 cursor-pointer rounded-md px-2.5 text-[11px] font-semibold text-muted transition hover:bg-hover hover:text-ink"
        >
          Today
        </button>
      )}
    </div>
  )
}
