import { forwardRef, useState } from 'react'
import type { InputHTMLAttributes } from 'react'
import { Eye, EyeOff } from 'lucide-react'
import { cn, Progress } from '../ui'

export const PasswordInput = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(
  function PasswordInput({ className = '', ...props }, ref) {
    const [visible, setVisible] = useState(false)
    return (
      <div className="relative">
        <input
          ref={ref}
          type={visible ? 'text' : 'password'}
          className={cn('input-base h-10 pr-12', className)}
          {...props}
        />
        <button
          type="button"
          onClick={(e) => {
            e.preventDefault()
            e.stopPropagation()
            setVisible((v) => !v)
          }}
          className="absolute top-1/2 right-1.5 inline-flex h-7 w-7 -translate-y-1/2 cursor-pointer items-center justify-center rounded-md text-faint transition hover:bg-soft hover:text-ink"
          aria-label={visible ? 'Hide password' : 'Show password'}
          aria-pressed={visible}
        >
          {visible ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
        </button>
      </div>
    )
  },
)

export function passwordScore(password: string): { score: number; label: string; checks: string[] } {
  const checks = [
    password.length >= 8,
    /[a-z]/.test(password) && /[A-Z]/.test(password),
    /\d/.test(password),
    /[^A-Za-z0-9]/.test(password),
  ]
  const score = checks.filter(Boolean).length
  const labels = ['Too short', 'Weak', 'Fair', 'Good', 'Strong']
  return { score, label: labels[score], checks: [] }
}

export function PasswordStrength({ password }: { password: string }) {
  if (!password) return null
  const { score, label } = passwordScore(password)
  return (
    <div className="mt-2" aria-live="polite">
      <div className="flex items-center justify-between text-[11px]">
        <span className="text-muted">Password strength</span>
        <span className="font-semibold text-ink">{label}</span>
      </div>
      <Progress value={(score / 4) * 100} className="mt-1.5" />
      <ul className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1 text-[11px] text-muted">
        <li className={password.length >= 8 ? 'text-ink' : ''}>8+ characters</li>
        <li className={/[a-z]/.test(password) && /[A-Z]/.test(password) ? 'text-ink' : ''}>Upper & lowercase</li>
        <li className={/\d/.test(password) ? 'text-ink' : ''}>At least one number</li>
        <li className={/[^A-Za-z0-9]/.test(password) ? 'text-ink' : ''}>At least one symbol</li>
      </ul>
    </div>
  )
}
