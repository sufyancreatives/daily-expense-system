import type { ReactNode } from 'react'
import { Home, LineChart, LockKeyhole, ShieldCheck } from 'lucide-react'
import { ThemeToggle } from '../ui'

export default function AuthLayout({
  variant = 'user',
  title,
  subtitle,
  children,
  footer,
}: {
  variant?: 'user' | 'admin'
  title: string
  subtitle?: ReactNode
  children: ReactNode
  footer?: ReactNode
}) {
  const isAdmin = variant === 'admin'
  const Icon = isAdmin ? ShieldCheck : Home
  const heading = isAdmin ? 'Platform administration, kept separate.' : 'Every rupee,\nclearly accounted for.'
  const blurb = isAdmin
    ? 'A private, audited control room for managing HomeFlow accounts, platform health and support access.'
    : 'One calm, private workspace for your household income, expenses, fixed bills and udhar — in black and white.'

  const points = isAdmin
    ? [
        { icon: ShieldCheck, text: 'Separate admin session, rate limits and audit trail' },
        { icon: LockKeyhole, text: 'No private financial access without user-consented support grants' },
        { icon: LineChart, text: 'Live platform growth, verification and activity reports' },
      ]
    : [
        { icon: LockKeyhole, text: 'Encrypted, isolated household workspace' },
        { icon: LineChart, text: 'Clear monthly income, expense and udhar tracking' },
        { icon: ShieldCheck, text: 'Verified account with secure session controls' },
      ]

  return (
    <div className="flex min-h-screen bg-page text-ink">
      <aside className="relative hidden w-[44%] max-w-[600px] flex-col justify-between overflow-hidden bg-inverse p-10 text-inverse-ink lg:flex xl:p-14">
        <div className="flex items-center gap-3">
          <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-inverse-ink text-inverse">
            <Icon className="h-5 w-5" strokeWidth={2.2} />
          </span>
          <div>
            <div className="text-[17px] leading-none font-extrabold tracking-tight">HomeFlow</div>
            <div className="mt-1 text-[10.5px] font-medium tracking-[0.16em] uppercase opacity-60">
              {isAdmin ? 'Super Admin Panel' : 'Household finance'}
            </div>
          </div>
        </div>

        <div className="max-w-md">
          <h2 className="text-[38px] leading-[1.1] font-bold tracking-tight whitespace-pre-line xl:text-[44px]">{heading}</h2>
          <p className="mt-5 text-sm leading-relaxed opacity-70">{blurb}</p>

          <ul className="mt-9 space-y-4">
            {points.map((p) => (
              <li key={p.text} className="flex items-start gap-3 text-[13px] leading-snug">
                <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-current/20 bg-current/5">
                  <p.icon className="h-3.5 w-3.5" />
                </span>
                <span className="pt-1 opacity-85">{p.text}</span>
              </li>
            ))}
          </ul>
        </div>

        <div className="flex items-center justify-between text-[11px] opacity-50">
          <span>PKR · Rs. · decimal-accurate</span>
          <span>{isAdmin ? 'Restricted access' : 'Private by design'}</span>
        </div>
      </aside>

      <main className="relative flex flex-1 flex-col px-5 py-8 sm:px-8 lg:px-12">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2.5 lg:hidden">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-brand text-brand-ink">
              <Icon className="h-4.5 w-4.5" strokeWidth={2.2} />
            </span>
            <div>
              <div className="text-[15px] leading-none font-extrabold tracking-tight text-ink">HomeFlow</div>
              <div className="mt-1 text-[10px] font-medium tracking-wide text-faint">
                {isAdmin ? 'Super Admin Panel' : 'Household finance'}
              </div>
            </div>
          </div>
          <div className="ml-auto">
            <ThemeToggle />
          </div>
        </div>

        <div className="flex flex-1 items-center justify-center py-10">
          <div className="hf-fade-up w-full max-w-[420px]">
            <h1 className="text-[26px] leading-tight font-bold tracking-tight text-ink sm:text-[30px]">{title}</h1>
            {subtitle && <p className="mt-2 text-sm leading-relaxed text-muted">{subtitle}</p>}
            <div className="mt-7">{children}</div>
            {footer && <div className="mt-7">{footer}</div>}
          </div>
        </div>

        <div className="text-center text-[11px] text-faint">
          © {new Date().getFullYear()} HomeFlow · {isAdmin ? 'Super Admin Panel' : 'Private household workspace'}
        </div>
      </main>
    </div>
  )
}
