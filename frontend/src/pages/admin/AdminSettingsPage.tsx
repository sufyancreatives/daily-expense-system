import { useCallback, useEffect, useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import {
  Bell,
  Building2,
  Clock,
  KeyRound,
  Mail,
  RefreshCw,
  Save,
  ShieldAlert,
  ShieldCheck,
  Wrench,
} from 'lucide-react'
import { api } from '../../api'
import { useToast } from '../../context/ToastContext'
import {
  Badge,
  Button,
  Card,
  Checkbox,
  ConfirmDialog,
  ErrorBanner,
  Field,
  InfoBanner,
  Input,
  PageHeader,
  PageSkeleton,
  Textarea,
} from '../../components/ui'

interface SettingsMeta {
  email_configured: boolean
  email_transport: string
  environment: string
  is_production: boolean
  is_dev: boolean
  frontend_url: string
}

interface Settings {
  platform_name: string
  platform_logo_url: string
  registration_enabled: boolean
  require_email_verification: boolean
  maintenance_mode: boolean
  announcement: string
  password_min_length: number
  password_require_upper: boolean
  password_require_lower: boolean
  password_require_digit: boolean
  password_require_symbol: boolean
  session_idle_minutes: number
  session_absolute_hours: number
  remember_me_days: number
  remember_me_idle_days: number
  max_failed_logins: number
  lockout_minutes: number
  support_access_enabled: boolean
  meta: SettingsMeta
}

interface FormState {
  platform_name: string
  platform_logo_url: string
  announcement: string
  registration_enabled: boolean
  require_email_verification: boolean
  maintenance_mode: boolean
  support_access_enabled: boolean
  password_min_length: string
  password_require_upper: boolean
  password_require_lower: boolean
  password_require_digit: boolean
  password_require_symbol: boolean
  session_idle_minutes: string
  session_absolute_hours: string
  remember_me_days: string
  remember_me_idle_days: string
  max_failed_logins: string
  lockout_minutes: string
}

function toForm(s: Settings): FormState {
  return {
    platform_name: s.platform_name || '',
    platform_logo_url: s.platform_logo_url || '',
    announcement: s.announcement || '',
    registration_enabled: Boolean(s.registration_enabled),
    require_email_verification: Boolean(s.require_email_verification),
    maintenance_mode: Boolean(s.maintenance_mode),
    support_access_enabled: Boolean(s.support_access_enabled),
    password_min_length: String(s.password_min_length),
    password_require_upper: Boolean(s.password_require_upper),
    password_require_lower: Boolean(s.password_require_lower),
    password_require_digit: Boolean(s.password_require_digit),
    password_require_symbol: Boolean(s.password_require_symbol),
    session_idle_minutes: String(s.session_idle_minutes),
    session_absolute_hours: String(s.session_absolute_hours),
    remember_me_days: String(s.remember_me_days),
    remember_me_idle_days: String(s.remember_me_idle_days),
    max_failed_logins: String(s.max_failed_logins),
    lockout_minutes: String(s.lockout_minutes),
  }
}

function validate(form: FormState): string {
  if (!form.platform_name.trim()) return 'Platform name is required.'
  if (form.platform_name.trim().length > 80) return 'Platform name must be 80 characters or fewer.'
  const logo = form.platform_logo_url.trim()
  if (logo && !/^(https?:\/\/|\/)/i.test(logo)) return 'Logo URL must start with https://, http:// or /.'
  if (form.announcement.length > 1000) return 'Announcement must be 1000 characters or fewer.'
  if (!(form.password_require_upper || form.password_require_lower || form.password_require_digit || form.password_require_symbol)) {
    return 'Enable at least one password character requirement.'
  }
  const num = (v: string) => Number(v)
  const checks: Array<[boolean, string]> = [
    [Number.isInteger(num(form.password_min_length)) && num(form.password_min_length) >= 8 && num(form.password_min_length) <= 64, 'Password minimum length must be between 8 and 64.'],
    [Number.isInteger(num(form.session_idle_minutes)) && num(form.session_idle_minutes) >= 5 && num(form.session_idle_minutes) <= 1440, 'Idle timeout must be between 5 and 1440 minutes.'],
    [Number.isInteger(num(form.session_absolute_hours)) && num(form.session_absolute_hours) >= 1 && num(form.session_absolute_hours) <= 168, 'Absolute session length must be between 1 and 168 hours.'],
    [Number.isInteger(num(form.remember_me_days)) && num(form.remember_me_days) >= 1 && num(form.remember_me_days) <= 90, 'Remember-me length must be between 1 and 90 days.'],
    [Number.isInteger(num(form.remember_me_idle_days)) && num(form.remember_me_idle_days) >= 1 && num(form.remember_me_idle_days) <= 30, 'Remember-me idle limit must be between 1 and 30 days.'],
    [Number.isInteger(num(form.max_failed_logins)) && num(form.max_failed_logins) >= 3 && num(form.max_failed_logins) <= 20, 'Max failed logins must be between 3 and 20.'],
    [Number.isInteger(num(form.lockout_minutes)) && num(form.lockout_minutes) >= 1 && num(form.lockout_minutes) <= 120, 'Lockout duration must be between 1 and 120 minutes.'],
  ]
  for (const [ok, message] of checks) if (!ok) return message
  if (num(form.remember_me_idle_days) > num(form.remember_me_days)) {
    return 'Remember-me idle days cannot exceed the remember-me session length.'
  }
  return ''
}

export default function AdminSettingsPage() {
  const { toast } = useToast()
  const [settings, setSettings] = useState<Settings | null>(null)
  const [form, setForm] = useState<FormState | null>(null)
  const [initialJson, setInitialJson] = useState('')
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState('')
  const [formError, setFormError] = useState('')
  const [saving, setSaving] = useState(false)
  const [confirmMaintenance, setConfirmMaintenance] = useState(false)

  const load = useCallback(
    async (quiet = false) => {
      if (quiet) setRefreshing(true)
      else setLoading(true)
      try {
        const data = await api<Settings>('/admin/settings', { admin: true })
        const next = toForm(data)
        setSettings(data)
        setForm(next)
        setInitialJson(JSON.stringify(next))
        setError('')
        setFormError('')
      } catch (err) {
        const message = err instanceof Error ? err.message : 'Could not load platform settings.'
        setError(message)
        if (quiet) toast({ title: 'Refresh failed', description: message, tone: 'error' })
      } finally {
        setLoading(false)
        setRefreshing(false)
      }
    },
    [toast],
  )

  useEffect(() => {
    void load()
  }, [load])

  const dirty = useMemo(() => Boolean(form && JSON.stringify(form) !== initialJson), [form, initialJson])
  const meta = settings?.meta

  const patch = <K extends keyof FormState>(key: K, value: FormState[K]) => {
    setForm((prev) => (prev ? { ...prev, [key]: value } : prev))
    setFormError('')
  }

  const performSave = async () => {
    if (!form) return
    setSaving(true)
    setFormError('')
    try {
      const body: Record<string, unknown> = {
        platform_name: form.platform_name.trim(),
        platform_logo_url: form.platform_logo_url.trim(),
        announcement: form.announcement.trim(),
        registration_enabled: form.registration_enabled,
        require_email_verification: form.require_email_verification,
        maintenance_mode: form.maintenance_mode,
        support_access_enabled: form.support_access_enabled,
        password_min_length: Number(form.password_min_length),
        password_require_upper: form.password_require_upper,
        password_require_lower: form.password_require_lower,
        password_require_digit: form.password_require_digit,
        password_require_symbol: form.password_require_symbol,
        session_idle_minutes: Number(form.session_idle_minutes),
        session_absolute_hours: Number(form.session_absolute_hours),
        remember_me_days: Number(form.remember_me_days),
        remember_me_idle_days: Number(form.remember_me_idle_days),
        max_failed_logins: Number(form.max_failed_logins),
        lockout_minutes: Number(form.lockout_minutes),
      }
      const updated = await api<Settings>('/admin/settings', { admin: true, method: 'PUT', body })
      const next = toForm(updated)
      setSettings(updated)
      setForm(next)
      setInitialJson(JSON.stringify(next))
      setConfirmMaintenance(false)
      setError('')
      toast({
        title: 'Platform settings saved',
        description: 'Changes apply immediately to new requests and sessions.',
        tone: 'success',
      })
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Could not save platform settings.'
      setFormError(message)
      setConfirmMaintenance(false)
    } finally {
      setSaving(false)
    }
  }

  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (!form || saving) return
    const validation = validate(form)
    if (validation) {
      setFormError(validation)
      return
    }
    if (form.maintenance_mode && !settings?.maintenance_mode) {
      setConfirmMaintenance(true)
      return
    }
    void performSave()
  }

  const revert = () => {
    if (!settings) return
    setForm(toForm(settings))
    setFormError('')
    toast({ title: 'Changes reverted', description: 'All unsaved edits were discarded.', tone: 'info' })
  }

  if (loading) {
    return (
      <div>
        <PageHeader
          eyebrow="Super Admin"
          title="Platform Settings"
          subtitle="Registration, verification, maintenance, password, session and support-access policy for the entire platform."
        />
        <PageSkeleton />
      </div>
    )
  }

  if (error && (!settings || !form)) {
    return (
      <div>
        <PageHeader eyebrow="Super Admin" title="Platform Settings" subtitle="Platform-wide configuration." />
        <ErrorBanner message={error} onRetry={() => void load()} />
      </div>
    )
  }

  if (!settings || !form) return null

  return (
    <div>
      <PageHeader
        eyebrow="Super Admin"
        title="Platform Settings"
        subtitle="Configure platform-wide policy. Changes affect every user workspace and are recorded in the platform audit log."
        actions={
          <>
            <Button variant="secondary" onClick={() => void load(true)} loading={refreshing} disabled={saving}>
              {!refreshing && <RefreshCw className="h-4 w-4" />} Refresh
            </Button>
            <Button variant="secondary" onClick={revert} disabled={!dirty || saving}>
              Revert changes
            </Button>
            <Button type="submit" form="platform-settings-form" loading={saving} disabled={!dirty}>
              {!saving && <Save className="h-4 w-4" />} Save settings
            </Button>
          </>
        }
      />

      {error && (
        <div className="mb-5">
          <ErrorBanner message={error} onRetry={() => void load()} />
        </div>
      )}

      {dirty && (
        <div className="mb-5">
          <InfoBanner
            message={
              <>
                <strong className="text-ink">You have unsaved changes.</strong> Save to apply them platform-wide. Use Revert changes to
                discard them.
              </>
            }
          />
        </div>
      )}

      <form id="platform-settings-form" onSubmit={submit} className="space-y-5" noValidate>
        {formError && <ErrorBanner message={formError} />}

        <div className="grid gap-5 xl:grid-cols-2">
          <Card
            title={
              <span className="inline-flex items-center gap-2">
                <Building2 className="h-4 w-4 text-ink" /> General &amp; branding
              </span>
            }
            subtitle="Platform identity and registration rules shown to users."
          >
            <div className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label="Platform name" required hint="Shown in emails, headers and the sign-in screen.">
                  <Input
                    value={form.platform_name}
                    onChange={(e) => patch('platform_name', e.target.value)}
                    maxLength={80}
                    placeholder="HomeFlow"
                  />
                </Field>
                <Field label="Logo URL" hint="Optional. https://, http:// or a site-relative path such as /logo.svg.">
                  <Input
                    value={form.platform_logo_url}
                    onChange={(e) => patch('platform_logo_url', e.target.value)}
                    maxLength={500}
                    placeholder="https://example.com/logo.svg"
                  />
                </Field>
              </div>
              <Field
                label="Announcement banner"
                hint={`${form.announcement.length}/1000 characters. Shown to signed-in users when non-empty. Manage from Announcements too.`}
              >
                <Textarea
                  value={form.announcement}
                  onChange={(e) => patch('announcement', e.target.value)}
                  maxLength={1000}
                  rows={3}
                  placeholder="Optional platform-wide message, e.g. scheduled maintenance on Sunday 02:00–03:00 UTC."
                />
              </Field>
              <div className="grid gap-3 sm:grid-cols-2">
                <Checkbox
                  label="Registration enabled"
                  description="Allow new people to create HomeFlow accounts."
                  checked={form.registration_enabled}
                  onChange={(e) => patch('registration_enabled', e.target.checked)}
                />
                <Checkbox
                  label="Require email verification"
                  description="New users must confirm their email before signing in."
                  checked={form.require_email_verification}
                  onChange={(e) => patch('require_email_verification', e.target.checked)}
                />
              </div>
              {!form.registration_enabled && (
                <div className="rounded-lg border border-line bg-panel px-3.5 py-2.5 text-[11px] leading-relaxed text-muted">
                  New registrations are currently closed. Existing users can still sign in.
                </div>
              )}
            </div>
          </Card>

          <Card
            title={
              <span className="inline-flex items-center gap-2">
                <ShieldAlert className="h-4 w-4 text-ink" /> Operations &amp; access
              </span>
            }
            subtitle="High-impact switches. Every change is written to the platform audit log."
          >
            <div className="space-y-4">
              <Checkbox
                label="Maintenance mode"
                description="Temporarily block all user APIs with a maintenance response while administrators keep access. Users cannot sign in or use the app while enabled."
                checked={form.maintenance_mode}
                onChange={(e) => patch('maintenance_mode', e.target.checked)}
              />
              {form.maintenance_mode && (
                <div className="rounded-lg border border-line bg-panel px-3.5 py-2.5 text-[11px] leading-relaxed text-muted">
                  <strong className="text-ink">Maintenance mode will be active after saving.</strong> Regular users will receive a maintenance
                  response from the API until you turn this off.
                </div>
              )}
              <Checkbox
                label="Support access enabled"
                description="Allow exceptional, consented, time-limited, read-only support grants. Even when enabled, a grant requires the account owner's explicit consent."
                checked={form.support_access_enabled}
                onChange={(e) => patch('support_access_enabled', e.target.checked)}
              />
              {!form.support_access_enabled && (
                <div className="rounded-lg border border-line bg-panel px-3.5 py-2.5 text-[11px] leading-relaxed text-muted">
                  Support-access grants are disabled platform-wide. Existing grants cannot be used to view workspaces.
                </div>
              )}
              <div className="rounded-xl border border-line bg-panel p-3.5 text-[11px] leading-relaxed text-muted">
                <strong className="text-ink">Admin privacy boundary:</strong> administrators can see account metadata and counts, never
                passwords, raw tokens, or private household financial records. Support access is read-only, consented, time-limited and fully
                audit-logged — every view under a grant is recorded.
              </div>
            </div>
          </Card>

          <Card
            title={
              <span className="inline-flex items-center gap-2">
                <KeyRound className="h-4 w-4 text-ink" /> Password policy
              </span>
            }
            subtitle="Rules applied when users register, reset passwords or change passwords."
          >
            <div className="space-y-4">
              <Field label="Minimum password length" required hint="Whole number from 8 to 64 characters.">
                <Input
                  type="number"
                  min={8}
                  max={64}
                  step={1}
                  value={form.password_min_length}
                  onChange={(e) => patch('password_min_length', e.target.value)}
                  className="max-w-[180px]"
                />
              </Field>
              <div className="grid gap-3 sm:grid-cols-2">
                <Checkbox
                  label="Require uppercase letter"
                  description="At least one A–Z character."
                  checked={form.password_require_upper}
                  onChange={(e) => patch('password_require_upper', e.target.checked)}
                />
                <Checkbox
                  label="Require lowercase letter"
                  description="At least one a–z character."
                  checked={form.password_require_lower}
                  onChange={(e) => patch('password_require_lower', e.target.checked)}
                />
                <Checkbox
                  label="Require digit"
                  description="At least one number 0–9."
                  checked={form.password_require_digit}
                  onChange={(e) => patch('password_require_digit', e.target.checked)}
                />
                <Checkbox
                  label="Require symbol"
                  description="At least one special character."
                  checked={form.password_require_symbol}
                  onChange={(e) => patch('password_require_symbol', e.target.checked)}
                />
              </div>
              {(form.password_require_upper || form.password_require_lower || form.password_require_digit || form.password_require_symbol) && (
                <div className="rounded-lg border border-line bg-panel px-3.5 py-2.5 text-[11px] leading-relaxed text-muted">
                  Passwords must be at least <strong className="text-ink">{form.password_min_length || '?'}</strong> characters and include{' '}
                  {[
                    form.password_require_upper && 'an uppercase letter',
                    form.password_require_lower && 'a lowercase letter',
                    form.password_require_digit && 'a digit',
                    form.password_require_symbol && 'a symbol',
                  ]
                    .filter(Boolean)
                    .join(', ')}
                  .
                </div>
              )}
            </div>
          </Card>

          <Card
            title={
              <span className="inline-flex items-center gap-2">
                <Clock className="h-4 w-4 text-ink" /> Sessions &amp; lockout
              </span>
            }
            subtitle="Idle and absolute expiry for signed-in sessions, plus brute-force protection."
          >
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Idle timeout (minutes)" required hint="5 to 1440 minutes.">
                <Input
                  type="number"
                  min={5}
                  max={1440}
                  step={1}
                  value={form.session_idle_minutes}
                  onChange={(e) => patch('session_idle_minutes', e.target.value)}
                />
              </Field>
              <Field label="Absolute session length (hours)" required hint="1 to 168 hours.">
                <Input
                  type="number"
                  min={1}
                  max={168}
                  step={1}
                  value={form.session_absolute_hours}
                  onChange={(e) => patch('session_absolute_hours', e.target.value)}
                />
              </Field>
              <Field label="Remember-me length (days)" required hint="1 to 90 days.">
                <Input
                  type="number"
                  min={1}
                  max={90}
                  step={1}
                  value={form.remember_me_days}
                  onChange={(e) => patch('remember_me_days', e.target.value)}
                />
              </Field>
              <Field label="Remember-me idle limit (days)" required hint="1 to 30 days and cannot exceed remember-me length.">
                <Input
                  type="number"
                  min={1}
                  max={30}
                  step={1}
                  value={form.remember_me_idle_days}
                  onChange={(e) => patch('remember_me_idle_days', e.target.value)}
                />
              </Field>
              <Field label="Max failed sign-in attempts" required hint="3 to 20 before temporary lockout.">
                <Input
                  type="number"
                  min={3}
                  max={20}
                  step={1}
                  value={form.max_failed_logins}
                  onChange={(e) => patch('max_failed_logins', e.target.value)}
                />
              </Field>
              <Field label="Lockout duration (minutes)" required hint="1 to 120 minutes.">
                <Input
                  type="number"
                  min={1}
                  max={120}
                  step={1}
                  value={form.lockout_minutes}
                  onChange={(e) => patch('lockout_minutes', e.target.value)}
                />
              </Field>
            </div>
          </Card>
        </div>

        <div className="grid gap-5 xl:grid-cols-2">
          <Card
            title={
              <span className="inline-flex items-center gap-2">
                <Mail className="h-4 w-4 text-ink" /> Email delivery
              </span>
            }
            subtitle="Verification, password reset, email change and security alerts."
          >
            <dl className="space-y-3 text-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <dt className="text-muted">Transport</dt>
                <dd className="flex items-center gap-2">
                  <span className="font-semibold text-ink">{meta?.email_transport || '—'}</span>
                  {meta?.email_configured ? <Badge tone="solid">Configured</Badge> : <Badge tone="outline">Not configured</Badge>}
                </dd>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <dt className="text-muted">Environment</dt>
                <dd className="flex items-center gap-1.5">
                  <Badge tone={meta?.is_production ? 'solid' : 'gray'} dot={false}>
                    {meta?.environment || '—'}
                  </Badge>
                  {meta?.is_dev && (
                    <Badge tone="outline" dot={false}>
                      Development
                    </Badge>
                  )}
                </dd>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <dt className="text-muted">Frontend URL</dt>
                <dd className="max-w-[280px] truncate text-xs font-medium text-ink" title={meta?.frontend_url || ''}>
                  {meta?.frontend_url || '—'}
                </dd>
              </div>
            </dl>
            {meta && !meta.email_configured && (
              <div className="mt-4">
                <InfoBanner
                  icon={<ShieldAlert className="h-4 w-4" />}
                  message={
                    <>
                      <strong className="text-ink">Email is not configured.</strong> Verification and password-reset links are returned in API
                      responses for development only. Set the <code className="font-mono text-[11px]">SMTP_*</code> environment variables and
                      restart the backend to deliver real email.
                    </>
                  }
                />
              </div>
            )}
          </Card>

          <Card
            title={
              <span className="inline-flex items-center gap-2">
                <Bell className="h-4 w-4 text-ink" /> Current platform status
              </span>
            }
            subtitle="A readable summary of what is saved right now (unsaved edits are not reflected here)."
          >
            <dl className="grid gap-x-6 gap-y-3 text-xs sm:grid-cols-2">
              {[
                ['Registration', settings.registration_enabled ? 'Open to new users' : 'Closed'],
                ['Email verification', settings.require_email_verification ? 'Required before sign-in' : 'Not required'],
                ['Maintenance mode', settings.maintenance_mode ? 'Active — user APIs blocked' : 'Off'],
                ['Support access', settings.support_access_enabled ? 'Available with user consent' : 'Disabled platform-wide'],
                ['Password length', `${settings.password_min_length} characters minimum`],
                ['Password rules', [
                  settings.password_require_upper && 'uppercase',
                  settings.password_require_lower && 'lowercase',
                  settings.password_require_digit && 'digit',
                  settings.password_require_symbol && 'symbol',
                ].filter(Boolean).join(', ') || 'None'],
                ['Session idle timeout', `${settings.session_idle_minutes} minutes`],
                ['Session absolute limit', `${settings.session_absolute_hours} hours`],
                ['Remember-me', `${settings.remember_me_days} days (idle ${settings.remember_me_idle_days} days)`],
                ['Lockout after failures', `${settings.max_failed_logins} attempts → ${settings.lockout_minutes} minutes`],
              ].map(([label, value]) => (
                <div key={label} className="flex flex-col gap-0.5 border-b border-line pb-2">
                  <dt className="text-[10px] font-semibold tracking-wide text-faint uppercase">{label}</dt>
                  <dd className="font-medium text-ink">{value}</dd>
                </div>
              ))}
            </dl>
          </Card>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-surface px-4 py-3.5 shadow-card sm:px-5">
          <div className="flex items-center gap-2 text-xs text-muted">
            {dirty ? (
              <>
                <span className="h-2 w-2 rounded-full bg-ink" />
                Unsaved changes — save to apply platform-wide.
              </>
            ) : (
              <>
                <ShieldCheck className="h-4 w-4 text-muted" />
                All platform settings are saved and up to date.
              </>
            )}
          </div>
          <div className="flex flex-wrap gap-2">
            <Button type="button" variant="secondary" onClick={revert} disabled={!dirty || saving}>
              Revert
            </Button>
            <Button type="submit" loading={saving} disabled={!dirty}>
              {!saving && <Save className="h-4 w-4" />} Save settings
            </Button>
          </div>
        </div>
      </form>

      <ConfirmDialog
        open={confirmMaintenance}
        title="Enable maintenance mode?"
        message={
          <>
            This will block all regular user API access across the platform right after saving. Users will see a maintenance response and no
            one except administrators can use HomeFlow until you disable it. Continue?
          </>
        }
        tone="danger"
        confirmLabel="Enable maintenance mode"
        loading={saving}
        onConfirm={() => void performSave()}
        onCancel={() => {
          if (!saving) setConfirmMaintenance(false)
        }}
      />
    </div>
  )
}
