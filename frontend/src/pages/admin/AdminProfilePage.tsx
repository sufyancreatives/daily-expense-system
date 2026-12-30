import { useNavigate } from 'react-router-dom'
import { KeyRound, LockKeyhole, Mail, Palette, ShieldCheck, UserRound } from 'lucide-react'
import { useAdminAuth } from '../../context/AdminAuthContext'
import { useTheme } from '../../context/ThemeContext'
import { Badge, Button, Card, InfoBanner, PageHeader } from '../../components/ui'
import { formatDateTime, initials } from '../../utils/format'

export default function AdminProfilePage() {
  const { admin } = useAdminAuth()
  const { theme, setTheme } = useTheme()
  const navigate = useNavigate()

  if (!admin) return null

  return (
    <div>
      <PageHeader
        eyebrow="Super Admin"
        title="Admin Profile"
        subtitle="Your administrator identity, role, access scope and session security."
        actions={<Badge tone={admin.is_active ? 'solid' : 'gray'}>{admin.is_active ? 'Active administrator' : 'Inactive'}</Badge>}
      />

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_360px]">
        <div className="space-y-5">
          <Card title="Identity" subtitle="Administrator account details">
            <div className="flex flex-wrap items-center gap-4">
              <div className="flex h-16 w-16 shrink-0 items-center justify-center rounded-2xl bg-brand text-xl font-bold text-brand-ink">
                {initials(admin.full_name)}
              </div>
              <div className="min-w-0 flex-1">
                <div className="truncate text-lg font-bold tracking-tight text-ink">{admin.full_name}</div>
                <div className="mt-0.5 flex items-center gap-1.5 text-sm text-muted">
                  <Mail className="h-3.5 w-3.5" /> {admin.email}
                </div>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  <Badge tone="outline">{admin.role === 'super_admin' ? 'Super Administrator' : admin.role}</Badge>
                  <Badge tone="gray">Admin ID #{admin.id}</Badge>
                </div>
              </div>
            </div>

            <dl className="mt-6 grid gap-x-8 gap-y-4 border-t border-line pt-5 text-sm sm:grid-cols-2">
              <div className="flex justify-between gap-3">
                <dt className="text-muted">Last admin sign-in</dt>
                <dd className="text-right font-medium text-ink">{admin.last_login_at ? formatDateTime(admin.last_login_at) : 'This is your first session'}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-muted">Administrator since</dt>
                <dd className="text-right font-medium text-ink">{formatDateTime(admin.created_at)}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-muted">Session separation</dt>
                <dd className="text-right font-medium text-ink">Dedicated admin cookie</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-muted">Account status</dt>
                <dd className="text-right">
                  <Badge tone={admin.is_active ? 'solid' : 'gray'}>{admin.is_active ? 'Active' : 'Disabled'}</Badge>
                </dd>
              </div>
            </dl>
          </Card>

          <Card title="Access & privacy boundaries" subtitle="What you can and cannot do as an administrator">
            <ul className="space-y-3 text-sm leading-relaxed text-muted">
              <li className="flex items-start gap-2.5">
                <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-ink" />
                <span>
                  <strong className="text-ink">No private financial data by default.</strong> You can manage accounts, statuses and
                  platform settings, but user income, expenses, reports and backups are not viewable from this panel.
                </span>
              </li>
              <li className="flex items-start gap-2.5">
                <LockKeyhole className="mt-0.5 h-4 w-4 shrink-0 text-ink" />
                <span>
                  <strong className="text-ink">Consent-gated support access.</strong> A user&apos;s workspace can only be opened through a
                  time-limited, read-only grant the user has consented to and every access is written to the audit log.
                </span>
              </li>
              <li className="flex items-start gap-2.5">
                <KeyRound className="mt-0.5 h-4 w-4 shrink-0 text-ink" />
                <span>
                  <strong className="text-ink">No password or token visibility.</strong> Passwords are stored as Argon2id hashes and
                  session/reset tokens are hashed in the database. They are never exposed in this panel.
                </span>
              </li>
            </ul>
            <div className="mt-5">
              <InfoBanner message="Administrator credentials are provisioned from server configuration. Password rotation is handled operationally via the backend environment, not through a browser form." />
            </div>
          </Card>
        </div>

        <div className="space-y-5">
          <Card title="Appearance" subtitle="Theme preference on this admin browser">
            <div className="flex items-center gap-2 text-sm font-semibold text-ink">
              <Palette className="h-4 w-4" /> Theme
            </div>
            <div className="mt-3 grid grid-cols-3 gap-2" role="radiogroup" aria-label="Admin theme">
              {(['light', 'dark', 'system'] as const).map((t) => (
                <button
                  key={t}
                  type="button"
                  role="radio"
                  aria-checked={theme === t}
                  onClick={() => setTheme(t)}
                  className={`h-10 cursor-pointer rounded-lg border text-xs font-semibold capitalize transition ${
                    theme === t ? 'border-brand bg-brand text-brand-ink' : 'border-line bg-surface text-muted hover:bg-hover hover:text-ink'
                  }`}
                >
                  {t}
                </button>
              ))}
            </div>
            <p className="mt-3 text-xs leading-relaxed text-muted">
              The shared theme toggle in the admin header switches light and dark instantly. Admin theme preference is stored on
              this browser.
            </p>
          </Card>

          <Card title="Quick links" subtitle="Common administrative tasks">
            <div className="flex flex-col gap-2">
              <Button variant="secondary" className="justify-start" onClick={() => navigate('/admin/settings')}>
                Platform settings
              </Button>
              <Button variant="secondary" className="justify-start" onClick={() => navigate('/admin/audit-logs')}>
                Audit logs
              </Button>
              <Button variant="secondary" className="justify-start" onClick={() => navigate('/admin/support-access')}>
                Support access grants
              </Button>
              <Button variant="secondary" className="justify-start" onClick={() => navigate('/admin/users')}>
                <UserRound className="h-4 w-4" /> Manage users
              </Button>
            </div>
          </Card>
        </div>
      </div>
    </div>
  )
}
