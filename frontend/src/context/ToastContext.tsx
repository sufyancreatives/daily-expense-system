/* ------------------------------------------------------------------ */
/*  Toast notifications (in-app feedback for every action)             */
/* ------------------------------------------------------------------ */

import { createContext, useCallback, useContext, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { AlertCircle, CheckCircle2, Info, X } from 'lucide-react'

export type ToastTone = 'success' | 'error' | 'info'

export interface ToastOptions {
  title: string
  description?: string
  tone?: ToastTone
}

interface ToastItem extends ToastOptions {
  id: number
}

interface ToastContextValue {
  toast: (options: ToastOptions) => void
  dismiss: (id: number) => void
}

const ToastContext = createContext<ToastContextValue | null>(null)

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([])
  const nextId = useRef(1)

  const dismiss = useCallback((id: number) => {
    setItems((prev) => prev.filter((t) => t.id !== id))
  }, [])

  const toast = useCallback(
    (options: ToastOptions) => {
      const id = nextId.current++
      setItems((prev) => [...prev.slice(-2), { ...options, id }])
      window.setTimeout(() => dismiss(id), options.tone === 'error' ? 6500 : 4200)
    },
    [dismiss],
  )

  const value = useMemo(() => ({ toast, dismiss }), [toast, dismiss])

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div
        className="no-print pointer-events-none fixed inset-x-0 bottom-0 z-[80] flex flex-col items-center gap-2 p-4 sm:inset-x-auto sm:right-0 sm:bottom-0 sm:items-end sm:p-6"
        aria-live="polite"
        aria-atomic="false"
      >
        {items.map((t) => {
          const tone = t.tone || 'info'
          const Icon = tone === 'success' ? CheckCircle2 : tone === 'error' ? AlertCircle : Info
          return (
            <div
              key={t.id}
              role="status"
              className="hf-toast-in pointer-events-auto flex w-full max-w-sm items-start gap-3 rounded-xl border border-line bg-surface px-4 py-3 text-ink shadow-pop"
            >
              <Icon className="mt-0.5 h-4.5 w-4.5 shrink-0 text-ink" strokeWidth={2} />
              <div className="min-w-0 flex-1">
                <div className="text-sm font-semibold">{t.title}</div>
                {t.description && <div className="mt-0.5 text-xs leading-relaxed text-muted">{t.description}</div>}
              </div>
              <button
                type="button"
                onClick={() => dismiss(t.id)}
                className="-mr-1 cursor-pointer rounded-md p-1 text-faint transition hover:bg-soft hover:text-ink"
                aria-label="Dismiss notification"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          )
        })}
      </div>
    </ToastContext.Provider>
  )
}

export function useToast(): ToastContextValue {
  const ctx = useContext(ToastContext)
  if (!ctx) throw new Error('useToast used outside ToastProvider')
  return ctx
}
