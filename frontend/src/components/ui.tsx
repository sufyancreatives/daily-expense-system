import { forwardRef, useEffect, useId, useRef } from 'react'
import type {
  ButtonHTMLAttributes,
  InputHTMLAttributes,
  ReactNode,
  SelectHTMLAttributes,
  TextareaHTMLAttributes,
} from 'react'
import { createPortal } from 'react-dom'
import clsx from 'clsx'
import type { ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Inbox,
  Info,
  Loader2,
  Moon,
  Search,
  Sun,
  X,
} from 'lucide-react'
import { useTheme } from '../context/ThemeContext'

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

/* ------------------------------------------------------------------ Button */
type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'outline' | 'danger' | 'success' | 'dark'
type ButtonSize = 'sm' | 'md' | 'lg' | 'icon'

const buttonVariants: Record<ButtonVariant, string> = {
  primary: 'border border-transparent bg-brand text-brand-ink hover:bg-brand-dark',
  secondary: 'border border-line bg-surface text-ink hover:bg-hover hover:border-faint/60',
  ghost: 'border border-transparent text-muted hover:bg-soft hover:text-ink',
  outline: 'border border-line bg-transparent text-ink hover:bg-hover',
  danger: 'border border-transparent bg-brand text-brand-ink hover:bg-brand-dark',
  success: 'border border-line bg-surface text-ink hover:bg-hover',
  dark: 'border border-transparent bg-brand text-brand-ink hover:bg-brand-dark',
}

const buttonSizes: Record<ButtonSize, string> = {
  sm: 'h-8 gap-1.5 rounded-lg px-3 text-xs',
  md: 'h-9.5 gap-2 rounded-lg px-4 text-[13px]',
  lg: 'h-11 gap-2 rounded-lg px-5 text-sm',
  icon: 'h-9 w-9 rounded-lg p-0',
}

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant
  size?: ButtonSize
  loading?: boolean
  asChild?: boolean
}

export function Button({
  asChild,
  variant = 'primary',
  size = 'md',
  loading = false,
  className = '',
  children,
  disabled,
  ...rest
}: ButtonProps) {
  const base = cn(
    'inline-flex cursor-pointer items-center justify-center font-semibold whitespace-nowrap transition-colors duration-150 focus-visible:ring-2 focus-visible:ring-brand/25 focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-50',
    buttonVariants[variant],
    buttonSizes[size],
    className,
  )
  if (asChild) {
    return (
      <span className={base} {...rest}>
        {loading && <Loader2 className="h-4 w-4 animate-spin" />}
        {children}
      </span>
    )
  }
  return (
    <button className={base} disabled={disabled || loading} {...rest}>
      {loading && <Loader2 className="h-4 w-4 animate-spin" />}
      {children}
    </button>
  )
}

/* ------------------------------------------------------------------ Inputs */
export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(function Input(
  { className = '', ...rest },
  ref,
) {
  return <input ref={ref} className={cn('input-base h-10', className)} {...rest} />
})

export const Select = forwardRef<HTMLSelectElement, SelectHTMLAttributes<HTMLSelectElement>>(function Select(
  { className = '', children, ...rest },
  ref,
) {
  const chevron =
    "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' fill='none' viewBox='0 0 24 24' stroke='%23999999' stroke-width='2'%3E%3Cpath stroke-linecap='round' stroke-linejoin='round' d='m6 9 6 6 6-6'/%3E%3C/svg%3E\")"
  return (
    <select
      ref={ref}
      className={cn(
        'input-base h-10 cursor-pointer appearance-none bg-[length:16px] bg-[right_0.75rem_center] bg-no-repeat pr-9',
        className,
      )}
      style={{ backgroundImage: chevron }}
      {...rest}
    >
      {children}
    </select>
  )
})

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaHTMLAttributes<HTMLTextAreaElement>>(function Textarea(
  { className = '', ...rest },
  ref,
) {
  return <textarea ref={ref} className={cn('input-base min-h-[88px] resize-y', className)} {...rest} />
})

type CheckboxProps = InputHTMLAttributes<HTMLInputElement> & { label?: ReactNode; description?: ReactNode }

export const Checkbox = forwardRef<HTMLInputElement, CheckboxProps>(function Checkbox(
  { label, description, className = '', ...rest },
  ref,
) {
  const id = useId()
  return (
    <label htmlFor={rest.id || id} className={cn('flex min-h-11 cursor-pointer items-start gap-2.5 py-1 text-sm text-ink', className)}>
      <input
        ref={ref}
        id={rest.id || id}
        type="checkbox"
        className="mt-0.5 h-4 w-4 shrink-0 cursor-pointer rounded border-line accent-[var(--c-brand)]"
        {...rest}
      />
      {(label || description) && (
        <span className="min-w-0">
          {label && <span className="block leading-snug font-medium">{label}</span>}
          {description && <span className="mt-0.5 block text-xs leading-relaxed text-muted">{description}</span>}
        </span>
      )}
    </label>
  )
})

export function Field({
  label,
  children,
  hint,
  error,
  required = false,
  className = '',
  htmlFor,
}: {
  label: ReactNode
  children: ReactNode
  hint?: ReactNode
  error?: string
  required?: boolean
  className?: string
  htmlFor?: string
}) {
  return (
    <label htmlFor={htmlFor} className={cn('block', className)}>
      <span className="mb-1.5 flex items-center gap-1 text-[13px] font-semibold text-ink">
        {label}
        {required && (
          <span className="text-muted" aria-hidden="true">
            *
          </span>
        )}
      </span>
      {children}
      {error ? (
        <span className="mt-1.5 flex items-start gap-1 text-xs font-medium text-ink" role="alert">
          <AlertCircle className="mt-px h-3.5 w-3.5 shrink-0" /> {error}
        </span>
      ) : (
        hint && <span className="mt-1.5 block text-xs leading-relaxed text-muted">{hint}</span>
      )}
    </label>
  )
}

/* ------------------------------------------------------------------ Card */
export function Card({
  children,
  className = '',
  title,
  subtitle,
  action,
  footer,
  padded = true,
}: {
  children?: ReactNode
  className?: string
  title?: ReactNode
  subtitle?: ReactNode
  action?: ReactNode
  footer?: ReactNode
  padded?: boolean
}) {
  return (
    <section className={cn('min-w-0', 'card-base', className)}>
      {(title || action) && (
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-5 py-4">
          <div className="min-w-0">
            {title && <h2 className="text-[15px] leading-snug font-bold tracking-tight text-ink">{title}</h2>}
            {subtitle && <p className="mt-0.5 text-xs leading-relaxed text-muted">{subtitle}</p>}
          </div>
          {action && <div className="flex flex-wrap items-center gap-2">{action}</div>}
        </div>
      )}
      <div className={padded ? 'p-5' : ''}>{children}</div>
      {footer && <div className="border-t border-line bg-panel/60 px-5 py-3.5">{footer}</div>}
    </section>
  )
}

/* ------------------------------------------------------------------ Badge */
type BadgeTone =
  | 'green'
  | 'red'
  | 'amber'
  | 'blue'
  | 'gray'
  | 'navy'
  | 'violet'
  | 'solid'
  | 'outline'
  | 'success'
  | 'warn'
  | 'danger'
  | 'default'

const badgeTones: Record<BadgeTone, string> = {
  green: 'border-transparent bg-brand text-brand-ink',
  success: 'border-transparent bg-brand text-brand-ink',
  red: 'border-line bg-surface text-ink',
  danger: 'border-line bg-surface text-ink',
  amber: 'border-line bg-panel text-muted',
  warn: 'border-line bg-panel text-muted',
  blue: 'border-line bg-panel text-ink',
  navy: 'border-line bg-panel text-ink',
  violet: 'border-line bg-panel text-muted',
  gray: 'border-line bg-panel text-muted',
  default: 'border-line bg-panel text-muted',
  solid: 'border-transparent bg-brand text-brand-ink',
  outline: 'border-line bg-transparent text-ink',
}

export function Badge({
  tone = 'gray',
  children,
  className = '',
  dot = true,
}: {
  tone?: BadgeTone
  children: ReactNode
  className?: string
  dot?: boolean
}) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold whitespace-nowrap',
        badgeTones[tone],
        className,
      )}
    >
      {dot && <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-current opacity-70" aria-hidden="true" />}
      {children}
    </span>
  )
}

/* ------------------------------------------------------------------ Alerts / states */
export function ErrorBanner({ message, onRetry }: { message: string; onRetry?: () => void }) {
  if (!message) return null
  return (
    <div
      role="alert"
      className="flex items-start gap-2.5 rounded-lg border border-line bg-panel px-4 py-3 text-sm text-ink"
    >
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
      <span className="flex-1 leading-relaxed">{message}</span>
      {onRetry && (
        <button type="button" onClick={onRetry} className="cursor-pointer text-xs font-semibold underline underline-offset-2">
          Retry
        </button>
      )}
    </div>
  )
}

export function SuccessBanner({ message }: { message: string }) {
  if (!message) return null
  return (
    <div role="status" className="flex items-start gap-2.5 rounded-lg border border-line bg-panel px-4 py-3 text-sm text-ink">
      <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
      <span className="flex-1 leading-relaxed">{message}</span>
    </div>
  )
}

export function InfoBanner({ message, icon }: { message: ReactNode; icon?: ReactNode }) {
  return (
    <div className="flex items-start gap-2.5 rounded-lg border border-line bg-panel px-4 py-3 text-xs leading-relaxed text-muted">
      <span className="mt-0.5 shrink-0">{icon || <Info className="h-4 w-4" />}</span>
      <span className="flex-1">{message}</span>
    </div>
  )
}

export function Spinner({ className = 'h-4 w-4' }: { className?: string }) {
  return <Loader2 className={cn('animate-spin', className)} />
}

export function Loading({ label = 'Loading…' }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-2.5 py-16 text-sm text-muted" role="status">
      <Loader2 className="h-5 w-5 animate-spin text-ink" />
      {label}
    </div>
  )
}

export function Skeleton({ className = '' }: { className?: string }) {
  return <div className={cn('hf-skeleton rounded-lg', className)} aria-hidden="true" />
}

export function PageSkeleton() {
  return (
    <div className="space-y-5" aria-label="Loading page" role="status">
      <div className="flex items-center justify-between">
        <div className="space-y-2">
          <Skeleton className="h-6 w-48" />
          <Skeleton className="h-3.5 w-72" />
        </div>
        <Skeleton className="h-10 w-28" />
      </div>
      <div className="grid grid-cols-1 gap-3 min-[520px]:grid-cols-2 lg:grid-cols-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <div key={i} className="card-base space-y-3 p-4">
            <Skeleton className="h-3 w-24" />
            <Skeleton className="h-6 w-32" />
            <Skeleton className="h-3 w-20" />
          </div>
        ))}
      </div>
      <div className="card-base space-y-3 p-5">
        <Skeleton className="h-4 w-40" />
        {Array.from({ length: 5 }).map((_, i) => (
          <Skeleton key={i} className="h-10 w-full" />
        ))}
      </div>
    </div>
  )
}

export function EmptyState({
  title,
  message,
  action,
  icon,
  className = '',
}: {
  title: string
  message?: string
  action?: ReactNode
  icon?: ReactNode
  className?: string
}) {
  return (
    <div className={cn('flex flex-col items-center justify-center px-6 py-12 text-center', className)}>
      <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-full border border-line bg-panel text-muted">
        {icon || <Inbox className="h-5 w-5" />}
      </div>
      <h3 className="text-sm font-bold text-ink">{title}</h3>
      {message && <p className="mt-1 max-w-sm text-sm leading-relaxed text-muted">{message}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  )
}

export function PageHeader({
  title,
  subtitle,
  actions,
  eyebrow,
  className = '',
}: {
  title: ReactNode
  subtitle?: ReactNode
  actions?: ReactNode
  eyebrow?: ReactNode
  className?: string
}) {
  return (
    <div className={cn('mb-6 flex flex-wrap items-end justify-between gap-4', className)}>
      <div className="min-w-0">
        {eyebrow && <div className="mb-1 text-[11px] font-semibold tracking-[0.14em] text-faint uppercase">{eyebrow}</div>}
        <h1 className="text-[24px] leading-tight font-bold tracking-tight text-ink sm:text-[28px]">{title}</h1>
        {subtitle && <p className="mt-1.5 max-w-2xl text-sm leading-relaxed text-muted">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  )
}

/* ------------------------------------------------------------------ Modal */
const modalSizes = {
  sm: 'max-w-md',
  md: 'max-w-lg',
  lg: 'max-w-2xl',
  xl: 'max-w-4xl',
  '2xl': 'max-w-6xl',
}

export function Modal({
  open,
  onClose,
  title,
  subtitle,
  children,
  footer,
  size = 'md',
}: {
  open: boolean
  onClose: () => void
  title: ReactNode
  subtitle?: ReactNode
  children: ReactNode
  footer?: ReactNode
  size?: keyof typeof modalSizes
}) {
  const titleId = useId()
  const panelRef = useRef<HTMLDivElement>(null)
  const onCloseRef = useRef(onClose)
  onCloseRef.current = onClose

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        onCloseRef.current()
        return
      }
      if (e.key !== 'Tab') return
      const panel = panelRef.current
      if (!panel) return
      const focusable = Array.from(
        panel.querySelectorAll<HTMLElement>(
          'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
        ),
      ).filter((el) => el.getClientRects().length > 0)
      if (focusable.length === 0) return
      const first = focusable[0]
      const last = focusable[focusable.length - 1]
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault()
        last.focus()
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault()
        first.focus()
      }
    }
    document.addEventListener('keydown', onKey)
    const prev = document.body.style.overflow
    const previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
    document.body.style.overflow = 'hidden'
    const timer = window.setTimeout(() => {
      const el = panelRef.current?.querySelector<HTMLElement>(
        'input:not([type="hidden"]), select, textarea, button:not([data-modal-close])',
      )
      el?.focus({ preventScroll: true })
    }, 30)
    return () => {
      document.removeEventListener('keydown', onKey)
      document.body.style.overflow = prev
      window.clearTimeout(timer)
      if (previousFocus && document.contains(previousFocus)) previousFocus.focus({ preventScroll: true })
    }
  }, [open])

  if (!open) return null

  return createPortal(
    <div
      className="no-print fixed inset-0 z-[60] flex items-end justify-center overflow-y-auto bg-black/55 p-0 backdrop-blur-[2px] sm:items-center sm:p-6"
      onMouseDown={onClose}
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-labelledby={titleId}
    >
      <div
        ref={panelRef}
        className={cn(
          'hf-scale-in relative my-auto flex max-h-[92dvh] w-full flex-col rounded-t-2xl border border-line bg-surface shadow-pop sm:max-h-[calc(100dvh-3rem)] sm:rounded-2xl',
          modalSizes[size],
        )}
        onMouseDown={(e) => e.stopPropagation()}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex shrink-0 items-start justify-between gap-3 border-b border-line px-4 py-4 sm:gap-4 sm:px-5">
          <div className="min-w-0 flex-1">
            <h2 id={titleId} className="text-base leading-snug font-bold break-words text-ink">
              {title}
            </h2>
            {subtitle && <p className="mt-0.5 text-xs leading-relaxed text-muted">{subtitle}</p>}
          </div>
          <button
            type="button"
            onClick={onClose}
            data-modal-close
            className="-mr-2 inline-flex h-11 w-11 shrink-0 cursor-pointer items-center justify-center rounded-lg p-0 text-faint transition hover:bg-soft hover:text-ink sm:-mr-1 sm:h-10 sm:w-10"
            aria-label="Close dialog"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 py-4 sm:px-5">{children}</div>
        {footer && (
          <div className="flex shrink-0 flex-wrap items-center justify-end gap-2 rounded-b-2xl border-t border-line bg-panel/60 px-4 pt-3.5 pb-[max(0.875rem,env(safe-area-inset-bottom))] sm:px-5 sm:pb-3.5">
            {footer}
          </div>
        )}
      </div>
    </div>,
    document.body,
  )
}

/* ------------------------------------------------------------------ Confirm dialog */
export function ConfirmDialog({
  open,
  title,
  message,
  confirmLabel = 'Confirm',
  cancelLabel = 'Cancel',
  tone = 'danger',
  loading = false,
  confirmDisabled = false,
  onConfirm,
  onCancel,
}: {
  open: boolean
  title: string
  message: ReactNode
  confirmLabel?: string
  cancelLabel?: string
  tone?: 'danger' | 'primary'
  loading?: boolean
  confirmDisabled?: boolean
  onConfirm: () => void
  onCancel: () => void
}) {
  return (
    <Modal
      open={open}
      onClose={loading ? () => undefined : onCancel}
      title={title}
      size="sm"
      footer={
        <>
          <Button variant="secondary" onClick={onCancel} disabled={loading}>
            {cancelLabel}
          </Button>
          <Button variant={tone === 'danger' ? 'danger' : 'primary'} onClick={onConfirm} loading={loading} disabled={confirmDisabled}>
            {confirmLabel}
          </Button>
        </>
      }
    >
      <div className="text-sm leading-relaxed text-muted">{message}</div>
    </Modal>
  )
}

/* ------------------------------------------------------------------ Summary tile */
type SummaryTone = 'default' | 'good' | 'bad' | 'brand' | 'amber'

export function SummaryTile({
  label,
  value,
  hint,
  tone = 'default',
  icon,
  delta,
  trend,
  onClick,
  className = '',
}: {
  label: ReactNode
  value: ReactNode
  hint?: ReactNode
  tone?: SummaryTone
  icon?: ReactNode
  delta?: ReactNode
  trend?: ReactNode
  onClick?: () => void
  className?: string
}) {
  const tones: Record<SummaryTone, string> = {
    default: 'text-ink',
    good: 'text-ink',
    bad: 'text-muted',
    brand: 'text-ink',
    amber: 'text-ink',
  }
  const Wrapper = onClick ? 'button' : 'div'
  return (
    <Wrapper
      type={onClick ? 'button' : undefined}
      onClick={onClick}
      className={cn(
        'group flex h-full min-w-0 flex-col rounded-xl border border-line bg-surface px-4 py-3.5 text-left transition',
        onClick && 'hf-card-hover cursor-pointer',
        className,
      )}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="text-[11px] font-semibold tracking-[0.08em] text-muted uppercase">{label}</div>
        {icon && <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-line bg-panel text-ink">{icon}</span>}
      </div>
      <div className={cn('mt-1.5 text-[21px] leading-tight font-bold tracking-tight break-words tabular-nums lg:text-[19px] xl:text-[21px]', tones[tone])}>{value}</div>
      {hint && <div className="mt-1 text-xs leading-relaxed text-muted">{hint}</div>}
      {delta && <div className="mt-2 text-xs font-medium text-muted">{delta}</div>}
      {trend && <div className="mt-2 h-9 w-full">{trend}</div>}
    </Wrapper>
  )
}

/* ------------------------------------------------------------------ Search input */
export function SearchInput({
  value,
  onChange,
  placeholder = 'Search…',
  className = '',
  'aria-label': ariaLabel,
}: {
  value: string
  onChange: (value: string) => void
  placeholder?: string
  className?: string
  'aria-label'?: string
}) {
  return (
    <div className={cn('relative', className)}>
      <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-faint" />
      <input
        type="search"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        aria-label={ariaLabel || placeholder}
        className="input-base h-10 pr-11 pl-9"
      />
      {value && (
        <button
          type="button"
          onClick={() => onChange('')}
          className="absolute top-1/2 right-2.5 -translate-y-1/2 cursor-pointer rounded p-1 text-faint transition hover:bg-soft hover:text-ink"
          aria-label="Clear search"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      )}
    </div>
  )
}

/* ------------------------------------------------------------------ Pagination */
export function Pagination({
  page,
  pageSize,
  total,
  onChange,
  className = '',
}: {
  page: number
  pageSize: number
  total: number
  onChange: (page: number) => void
  className?: string
}) {
  const pages = Math.max(1, Math.ceil(total / pageSize))
  const safePage = Math.min(Math.max(1, page), pages)
  const start = total === 0 ? 0 : (safePage - 1) * pageSize + 1
  const end = Math.min(total, safePage * pageSize)
  return (
    <div className={cn('flex flex-wrap items-center justify-between gap-3 border-t border-line px-4 py-3 text-xs text-muted', className)}>
      <span className="tabular-nums">
        Showing {start}–{end} of {total}
      </span>
      <div className="flex items-center gap-1.5">
        <button
          type="button"
          onClick={() => onChange(safePage - 1)}
          disabled={safePage <= 1}
          className="inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-lg border border-line bg-surface text-ink transition hover:bg-hover disabled:cursor-not-allowed disabled:opacity-40"
          aria-label="Previous page"
        >
          <ChevronLeft className="h-4 w-4" />
        </button>
        <span className="min-w-[76px] text-center text-xs font-medium text-ink tabular-nums">
          Page {safePage} / {pages}
        </span>
        <button
          type="button"
          onClick={() => onChange(safePage + 1)}
          disabled={safePage >= pages}
          className="inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-lg border border-line bg-surface text-ink transition hover:bg-hover disabled:cursor-not-allowed disabled:opacity-40"
          aria-label="Next page"
        >
          <ChevronRight className="h-4 w-4" />
        </button>
      </div>
    </div>
  )
}

/* ------------------------------------------------------------------ Segmented control */
export function Segmented<T extends string>({
  options,
  value,
  onChange,
  className = '',
  size = 'md',
  ariaLabel,
}: {
  options: { value: T; label: ReactNode }[]
  value: T
  onChange: (value: T) => void
  className?: string
  size?: 'sm' | 'md'
  ariaLabel?: string
}) {
  return (
    <div
      role="tablist"
      aria-label={ariaLabel}
      className={cn('inline-flex max-w-full flex-wrap rounded-lg border border-line bg-panel p-0.5', className)}
    >
      {options.map((opt) => {
        const active = opt.value === value
        return (
          <button
            key={opt.value}
            type="button"
            role="tab"
            aria-selected={active}
            onClick={() => onChange(opt.value)}
            className={cn(
              'cursor-pointer rounded-md font-semibold whitespace-nowrap transition',
              size === 'sm' ? 'px-2.5 py-1 text-[11px]' : 'px-3 py-1.5 text-xs',
              active ? 'bg-brand text-brand-ink shadow-sm' : 'text-muted hover:text-ink',
            )}
          >
            {opt.label}
          </button>
        )
      })}
    </div>
  )
}

/* ------------------------------------------------------------------ Theme toggle */
export function ThemeToggle({ className = '' }: { className?: string }) {
  const { resolvedTheme, toggleTheme } = useTheme()
  const isDark = resolvedTheme === 'dark'
  return (
    <button
      type="button"
      onClick={() => toggleTheme()}
      title={isDark ? 'Switch to light mode' : 'Switch to dark mode'}
      aria-label={isDark ? 'Switch to light mode' : 'Switch to dark mode'}
      className={cn(
        'inline-flex h-10 w-10 cursor-pointer items-center justify-center rounded-lg border border-line bg-surface text-ink transition hover:bg-hover',
        className,
      )}
    >
      {isDark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
    </button>
  )
}

/* ------------------------------------------------------------------ Tooltip */
export function Tooltip({ content, children }: { content: ReactNode; children: ReactNode }) {
  return (
    <span className="group relative inline-flex">
      {children}
      <span
        role="tooltip"
        className="pointer-events-none absolute bottom-full left-1/2 z-50 mb-1.5 -translate-x-1/2 rounded-md border border-line bg-brand px-2 py-1 text-[11px] font-medium whitespace-nowrap text-brand-ink opacity-0 shadow-pop transition group-hover:opacity-100 group-focus-within:opacity-100"
      >
        {content}
      </span>
    </span>
  )
}

/* ------------------------------------------------------------------ Progress */
export function Progress({ value, className = '' }: { value: number; className?: string }) {
  const clamped = Math.max(0, Math.min(100, value))
  return (
    <div className={cn('h-1.5 w-full overflow-hidden rounded-full bg-soft', className)} role="progressbar" aria-valuenow={clamped} aria-valuemin={0} aria-valuemax={100}>
      <div className="h-full rounded-full bg-brand transition-all duration-300" style={{ width: `${clamped}%` }} />
    </div>
  )
}
