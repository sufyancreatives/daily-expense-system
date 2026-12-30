import type { ReactNode } from 'react'
import { ArrowDownRight, ArrowUpRight, Minus } from 'lucide-react'
import { cn, Progress } from '../ui'
import { Sparkline } from '../charts'

export default function SummaryCard({
  label,
  value,
  icon,
  hint,
  extra,
  trend,
  progress,
  deltaText,
  deltaDirection,
  onClick,
  className = '',
  title,
}: {
  label: string
  value: ReactNode
  icon?: ReactNode
  hint?: ReactNode
  extra?: ReactNode
  trend?: number[]
  progress?: number
  deltaText?: string
  deltaDirection?: 'up' | 'down' | 'flat'
  onClick?: () => void
  className?: string
  title?: string
}) {
  const Wrapper = onClick ? 'button' : 'div'
  const DeltaIcon = deltaDirection === 'up' ? ArrowUpRight : deltaDirection === 'down' ? ArrowDownRight : Minus
  return (
    <Wrapper
      type={onClick ? 'button' : undefined}
      onClick={onClick}
      title={title}
      className={cn(
        'group flex h-full min-h-[168px] min-w-0 flex-col rounded-xl border border-line bg-surface p-4 text-left shadow-card transition sm:p-5',
        onClick && 'cursor-pointer hover:border-faint/70 hover:shadow-pop focus-visible:ring-2 focus-visible:ring-brand/25 focus-visible:outline-none',
        className,
      )}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="text-[11px] font-semibold tracking-[0.1em] text-muted uppercase">{label}</div>
        {icon && (
          <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-line bg-panel text-ink transition group-hover:bg-soft">
            {icon}
          </span>
        )}
      </div>

      <div className="mt-2 text-[23px] leading-tight font-bold tracking-tight break-words text-ink tabular-nums sm:text-[25px]">{value}</div>

      {hint && <div className="mt-1.5 text-xs leading-relaxed text-muted">{hint}</div>}

      {extra && <div className="mt-2.5 rounded-lg border border-line bg-panel px-3 py-2 text-xs">{extra}</div>}

      {typeof progress === 'number' && (
        <div className="mt-3">
          <div className="mb-1 flex items-center justify-between text-[10.5px] font-medium text-muted">
            <span>Paid</span>
            <span className="tabular-nums">{Math.round(Math.max(0, Math.min(100, progress)))}%</span>
          </div>
          <Progress value={progress} />
        </div>
      )}

      {(trend && trend.length > 1) || deltaText ? (
        <div className="mt-auto flex items-end justify-between gap-3 pt-3">
          {deltaText ? (
            <span className="inline-flex items-center gap-1 rounded-full border border-line bg-panel px-2 py-0.5 text-[11px] font-semibold text-muted">
              <DeltaIcon className="h-3 w-3" />
              {deltaText}
            </span>
          ) : (
            <span />
          )}
          {trend && trend.length > 1 && (
            <span className="h-8 w-[96px] shrink-0 opacity-90">
              <Sparkline values={trend} />
            </span>
          )}
        </div>
      ) : null}
    </Wrapper>
  )
}
