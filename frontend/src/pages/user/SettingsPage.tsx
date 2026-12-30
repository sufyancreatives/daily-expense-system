import { useCallback, useEffect, useState } from 'react'
import type { ElementType, FormEvent } from 'react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { useNavigate, useSearchParams } from 'react-router-dom'
import {
  Bell,
  Check,
  Clock,
  ExternalLink,
  Laptop,
  LifeBuoy,
  LockKeyhole,
  Mail,
  Monitor,
  Moon,
  Palette,
  RefreshCw,
  ShieldCheck,
  Smartphone,
  Sun,
  UserRound,
  Wallet,
} from 'lucide-react'
import { api } from '../../api'
import { useAuth } from '../../context/AuthContext'
import { useTheme } from '../../context/ThemeContext'
import type { ThemePreference } from '../../context/ThemeContext'
import { useToast } from '../../context/ToastContext'
import { PasswordInput, PasswordStrength } from '../../components/forms/PasswordInput'
import {
  Badge,
  Button,
  Card,
  Checkbox,
  ConfirmDialog,
  EmptyState,
  ErrorBanner,
  Field,
  InfoBanner,
  Input,
  PageHeader,
  PageSkeleton,
  Select,
  cn,
} from '../../components/ui'
import { changePasswordSchema } from '../../schemas/auth'
import type { ChangePasswordValues } from '../../schemas/auth'
import { formatDate, formatDateTime, initials, money } from '../../utils/format'

interface SettingsData {
  household_name: string
  currency: string
  timezone: string
  theme: ThemePreference
  date_format: string
  opening_balance: string | null
  notify_security: boolean
  notify_monthly_summary: boolean
  support_access_consent: boolean
  support_access_enabled: boolean
  options: {
    currencies: string[]
    timezones: string[]
    date_formats: string[]
    themes: string[]
  }
}

interface SupportGrant {
  id: number
  admin_name: string
  admin_email?: string | null
  reason: string
  created_at?: string
  expires_at: string
  access_count: number
  last_accessed_at: string | null
}

interface SessionRow {
  id: number
  ip_address: string | null
  user_agent: string | null
  remember_me: boolean
  created_at: string
  last_seen_at: string
  expires_at: string
  current: boolean
}

type TabKey = 'profile' | 'financial' | 'appearance' | 'notifications' | 'security' | 'support'

const TABS: { key: TabKey; label: string; icon: ElementType }[] = [
  { key: 'profile', label: 'Profile', icon: UserRound },
  { key: 'security', label: 'Security', icon: ShieldCheck },
  { key: 'financial', label: 'Financial', icon: Wallet },
  { key: 'appearance', label: 'Appearance', icon: Palette },
  { key: 'notifications', label: 'Notifications', icon: Bell },
  { key: 'support', label: 'Support access', icon: LifeBuoy },
]

function Toggle({
  checked,
  onChange,
  label,
  disabled = false,
}: {
  checked: boolean
  onChange: (next: boolean) => void
  label: string
  disabled?: boolean
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={cn(
        'relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full border transition-colors focus-visible:ring-2 focus-visible:ring-brand/25 focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-50',
        checked ? 'border-transparent bg-brand' : 'border-line bg-soft',
      )}
    >
      <span
        className={cn(
          'inline-block h-[18px] w-[18px] rounded-full bg-surface shadow-sm transition-transform',
          checked ? 'translate-x-[22px]' : 'translate-x-[3px]',
        )}
      />
    </button>
  )
}

function describeAgent(agent: string | null): string {
  if (!agent) return 'Unknown device'
  const a = agent.toLowerCase()
  const browser = a.includes('edg') ? 'Edge' : a.includes('chrome') ? 'Chrome' : a.includes('firefox') ? 'Firefox' : a.includes('safari') ? 'Safari' : 'Browser'
  const os = a.includes('windows') ? 'Windows' : a.includes('mac') ? 'macOS' : a.includes('android') ? 'Android' : a.includes('iphone') || a.includes('ipad') ? 'iOS' : a.includes('linux') ? 'Linux' : 'Device'
  const mobile = a.includes('mobile') || a.includes('android') || a.includes('iphone')
  return `${browser} on ${os}`
}

export default function SettingsPage() {
  const { user, updateProfile, getSessions, revokeSession, revokeOtherSessions } = useAuth()
  const { theme, setTheme, sidebarCollapsed, setSidebarCollapsed } = useTheme()
  const navigate = useNavigate()
  const { toast } = useToast()
  const [searchParams, setSearchParams] = useSearchParams()
  const tabParam = searchParams.get('tab') as TabKey | null
  const tab: TabKey = tabParam && TABS.some((t) => t.key === tabParam) ? tabParam : 'profile'

  const setTab = (next: TabKey) => setSearchParams({ tab: next }, { replace: true })

  const [settings, setSettings] = useState<SettingsData | null>(null)
  const [grants, setGrants] = useState<SupportGrant[]>([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [reloadKey, setReloadKey] = useState(0)

  // Profile state
  const [profileName, setProfileName] = useState('')
  const [profileError, setProfileError] = useState('')
  const [savingProfile, setSavingProfile] = useState(false)

  // Financial form state
  const [financial, setFinancial] = useState({ household_name: '', currency: 'PKR', timezone: '', date_format: 'DD/MM/YYYY', opening_balance: '' })
  const [financialError, setFinancialError] = useState('')
  const [savingFinancial, setSavingFinancial] = useState(false)

  // Notifications state
  const [notify, setNotify] = useState({ notify_security: true, notify_monthly_summary: true })
  const [savingNotify, setSavingNotify] = useState(false)

  // Support state
  const [savingSupport, setSavingSupport] = useState(false)
  const [grantToRevoke, setGrantToRevoke] = useState<SupportGrant | null>(null)
  const [revokingGrant, setRevokingGrant] = useState(false)
  const [confirmWithdraw, setConfirmWithdraw] = useState(false)

  // Security / sessions
  const [sessions, setSessions] = useState<SessionRow[]>([])
  const [sessionsLoading, setSessionsLoading] = useState(false)
  const [sessionsError, setSessionsError] = useState('')
  const [confirmRevokeOthers, setConfirmRevokeOthers] = useState(false)
  const [revokingOthers, setRevokingOthers] = useState(false)

  const {
    register: registerPw,
    handleSubmit: handleSubmitPw,
    watch: watchPw,
    reset: resetPw,
    formState: { errors: pwErrors, isSubmitting: pwSubmitting },
  } = useForm<ChangePasswordValues>({
    resolver: zodResolver(changePasswordSchema),
    defaultValues: { current_password: '', new_password: '', confirm_password: '' },
  })
  const [pwServerError, setPwServerError] = useState('')
  const newPasswordValue = watchPw('new_password') || ''

  const hydrate = useCallback((data: SettingsData) => {
    setSettings(data)
    setFinancial({
      household_name: data.household_name,
      currency: data.currency,
      timezone: data.timezone,
      date_format: data.date_format,
      opening_balance: data.opening_balance ?? '',
    })
    setNotify({ notify_security: data.notify_security, notify_monthly_summary: data.notify_monthly_summary })
  }, [])

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setLoadError('')
    Promise.all([api<SettingsData>('/settings'), api<{ items: SupportGrant[] }>('/support/grants')])
      .then(([data, grantData]) => {
        if (cancelled) return
        hydrate(data)
        if (data.theme) setTheme(data.theme)
        setGrants(grantData.items || [])
        setLoading(false)
      })
      .catch((err) => {
        if (cancelled) return
        setLoadError(err instanceof Error ? err.message : 'Could not load settings.')
        setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [reloadKey, hydrate, setTheme])

  useEffect(() => {
    if (user) setProfileName(user.full_name)
  }, [user])

  const loadSessions = useCallback(async () => {
    setSessionsLoading(true)
    setSessionsError('')
    try {
      const items = (await getSessions()) as SessionRow[]
      setSessions(items || [])
    } catch (err) {
      setSessionsError(err instanceof Error ? err.message : 'Could not load sessions.')
    } finally {
      setSessionsLoading(false)
    }
  }, [getSessions])

  useEffect(() => {
    if (tab === 'security') void loadSessions()
  }, [tab, loadSessions])

  const refreshGrants = async () => {
    try {
      const grantData = await api<{ items: SupportGrant[] }>('/support/grants')
      setGrants(grantData.items || [])
    } catch {
      /* keep previous list */
    }
  }

  const saveProfile = async (e: FormEvent) => {
    e.preventDefault()
    setProfileError('')
    const cleaned = profileName.trim()
    if (cleaned.length < 2) {
      setProfileError('Enter your full name (at least 2 characters).')
      return
    }
    if (cleaned.length > 120) {
      setProfileError('Name must be 120 characters or fewer.')
      return
    }
    setSavingProfile(true)
    try {
      await updateProfile(cleaned)
      toast({ title: 'Profile updated', description: 'Your display name has been saved.', tone: 'success' })
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Could not update your profile.'
      setProfileError(message)
      toast({ title: 'Profile update failed', description: message, tone: 'error' })
    } finally {
      setSavingProfile(false)
    }
  }

  const saveFinancial = async (e: FormEvent) => {
    e.preventDefault()
    if (!settings) return
    setFinancialError('')
    const name = financial.household_name.trim()
    if (!name) {
      setFinancialError('Household name is required.')
      return
    }
    const rawOpening = financial.opening_balance.trim()
    if (rawOpening !== '' && (!/^\d+(\.\d{1,2})?$/.test(rawOpening) || Number(rawOpening) < 0)) {
      setFinancialError('Opening balance must be a non-negative amount with up to 2 decimal places (leave blank to unset).')
      return
    }
    setSavingFinancial(true)
    try {
      const updated = await api<SettingsData>('/settings', {
        method: 'PUT',
        body: {
          household_name: name,
          currency: financial.currency,
          timezone: financial.timezone,
          date_format: financial.date_format,
          opening_balance: rawOpening === '' ? null : rawOpening,
        },
      })
      hydrate(updated)
      toast({
        title: 'Financial settings saved',
        description: `Household name, currency, timezone, date format and opening balance are updated.`,
        tone: 'success',
      })
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Could not save financial settings.'
      setFinancialError(message)
      toast({ title: 'Could not save settings', description: message, tone: 'error' })
    } finally {
      setSavingFinancial(false)
    }
  }

  const clearOpeningBalance = async () => {
    if (!settings) return
    setSavingFinancial(true)
    setFinancialError('')
    try {
      const updated = await api<SettingsData>('/settings', { method: 'PUT', body: { opening_balance: null } })
      hydrate(updated)
      toast({ title: 'Opening balance cleared', description: 'Available balance is now hidden until you set an opening balance again.', tone: 'success' })
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Could not clear the opening balance.'
      setFinancialError(message)
      toast({ title: 'Could not clear opening balance', description: message, tone: 'error' })
    } finally {
      setSavingFinancial(false)
    }
  }

  const saveNotifications = async (e: FormEvent) => {
    e.preventDefault()
    setSavingNotify(true)
    try {
      const updated = await api<SettingsData>('/settings', { method: 'PUT', body: notify })
      hydrate(updated)
      toast({ title: 'Notification preferences saved', tone: 'success' })
    } catch (err) {
      toast({ title: 'Could not save notifications', description: err instanceof Error ? err.message : 'Please try again.', tone: 'error' })
    } finally {
      setSavingNotify(false)
    }
  }

  const changeTheme = async (next: ThemePreference) => {
    // Apply instantly for immediate feedback, then persist to the account.
    setTheme(next)
    if (settings) setSettings({ ...settings, theme: next })
    try {
      const updated = await api<SettingsData>('/settings', { method: 'PUT', body: { theme: next } })
      setSettings(updated)
      toast({
        title: `${next === 'system' ? 'System' : next === 'dark' ? 'Dark' : 'Light'} appearance applied`,
        description: 'Theme preference saved to your account.',
        tone: 'success',
      })
    } catch (err) {
      toast({
        title: 'Theme applied on this device only',
        description: err instanceof Error ? err.message : 'Could not save the theme to your account.',
        tone: 'info',
      })
    }
  }

  const setConsent = async (next: boolean) => {
    if (!next) {
      setConfirmWithdraw(true)
      return
    }
    setSavingSupport(true)
    try {
      const updated = await api<SettingsData>('/settings', { method: 'PUT', body: { support_access_consent: true } })
      hydrate(updated)
      toast({ title: 'Support access consent enabled', description: 'Administrators may now request time-limited, read-only support grants.', tone: 'success' })
    } catch (err) {
      toast({ title: 'Could not update consent', description: err instanceof Error ? err.message : 'Please try again.', tone: 'error' })
    } finally {
      setSavingSupport(false)
    }
  }

  const withdrawConsent = async () => {
    setSavingSupport(true)
    try {
      const updated = await api<SettingsData>('/settings', { method: 'PUT', body: { support_access_consent: false } })
      hydrate(updated)
      setConfirmWithdraw(false)
      await refreshGrants()
      toast({ title: 'Support access consent withdrawn', description: 'Any active support grants were revoked immediately.', tone: 'success' })
    } catch (err) {
      toast({ title: 'Could not withdraw consent', description: err instanceof Error ? err.message : 'Please try again.', tone: 'error' })
    } finally {
      setSavingSupport(false)
    }
  }

  const revokeGrant = async () => {
    if (!grantToRevoke) return
    setRevokingGrant(true)
    try {
      await api(`/support/grants/${grantToRevoke.id}/revoke`, { method: 'POST' })
      toast({ title: 'Support grant revoked', description: 'The administrator can no longer view your workspace.', tone: 'success' })
      setGrantToRevoke(null)
      await refreshGrants()
    } catch (err) {
      toast({ title: 'Could not revoke grant', description: err instanceof Error ? err.message : 'Please try again.', tone: 'error' })
    } finally {
      setRevokingGrant(false)
    }
  }

  const changePassword = async (values: ChangePasswordValues) => {
    setPwServerError('')
    try {
      await api('/auth/change-password', {
        method: 'POST',
        body: {
          current_password: values.current_password,
          new_password: values.new_password,
          confirm_password: values.confirm_password,
        },
      })
      toast({ title: 'Password changed', description: 'All sessions were signed out. Sign in again with your new password.', tone: 'success' })
      navigate('/auth/login', { replace: true, state: { message: 'Password changed. Please sign in again with your new password.' } })
    } catch (err) {
      setPwServerError(err instanceof Error ? err.message : 'Could not change your password.')
    }
  }

  const handleRevokeSession = async (session: SessionRow) => {
    try {
      await revokeSession(session.id)
      toast({ title: 'Session signed out', tone: 'success' })
      await loadSessions()
    } catch (err) {
      toast({ title: 'Could not sign out session', description: err instanceof Error ? err.message : 'Please try again.', tone: 'error' })
    }
  }

  const handleRevokeOthers = async () => {
    setRevokingOthers(true)
    try {
      await revokeOtherSessions()
      toast({ title: 'Other sessions signed out', description: 'All other devices have been signed out.', tone: 'success' })
      setConfirmRevokeOthers(false)
      await loadSessions()
    } catch (err) {
      toast({ title: 'Could not sign out other sessions', description: err instanceof Error ? err.message : 'Please try again.', tone: 'error' })
    } finally {
      setRevokingOthers(false)
    }
  }

  if (loading && !settings) {
    return (
      <div>
        <PageHeader title="Settings" subtitle="Manage your profile, household financial preferences, appearance, notifications and security." />
        <PageSkeleton />
      </div>
    )
  }

  if (!settings) {
    return (
      <div>
        <PageHeader title="Settings" subtitle="Manage your profile, household financial preferences, appearance, notifications and security." />
        <ErrorBanner message={loadError || 'Could not load settings.'} onRetry={() => setReloadKey((k) => k + 1)} />
      </div>
    )
  }

  const otherSessions = sessions.filter((s) => !s.current)

  return (
    <div>
      <PageHeader
        eyebrow="Preferences"
        title="Settings"
        subtitle="Manage your profile, household financial preferences, appearance, notifications and security."
        actions={
          <Button variant="secondary" onClick={() => setReloadKey((k) => k + 1)} loading={loading}>
            {!loading && <RefreshCw className="h-4 w-4" />} Reload
          </Button>
        }
      />

      {loadError && (
        <div className="mb-4">
          <ErrorBanner message={loadError} onRetry={() => setReloadKey((k) => k + 1)} />
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-[220px_minmax(0,1fr)] min-w-0">
        {/* Section nav */}
        <nav aria-label="Settings sections" className="min-w-0 lg:sticky lg:top-24 lg:self-start">
          <div className="scrollbar-none flex gap-1 overflow-x-auto rounded-xl border border-line bg-surface p-1.5 shadow-card lg:flex-col max-w-full">
            {TABS.map((t) => {
              const Icon = t.icon
              const active = tab === t.key
              return (
                <button
                  key={t.key}
                  type="button"
                  onClick={() => setTab(t.key)}
                  aria-current={active ? 'page' : undefined}
                  className={cn(
                    'flex shrink-0 cursor-pointer items-center gap-2.5 rounded-lg px-3 py-2 text-left text-[13px] font-medium transition',
                    active ? 'bg-brand text-brand-ink shadow-sm' : 'text-muted hover:bg-hover hover:text-ink',
                  )}
                >
                  <Icon className="h-4 w-4 shrink-0" />
                  {t.label}
                </button>
              )
            })}
          </div>
          <div className="mt-3 hidden rounded-xl border border-line bg-panel px-4 py-3 text-[11px] leading-relaxed text-muted lg:block">
            Changes are saved to your account and recorded in your security audit trail.
          </div>
        </nav>

        <div className="min-w-0 space-y-5">
          {/* ---------------------------------------------------------- */}
          {/*  PROFILE                                                   */}
          {/* ---------------------------------------------------------- */}
          {tab === 'profile' && (
            <>
              <Card title="Your profile" subtitle="How your name appears across your household workspace.">
                <div className="mb-5 flex flex-wrap items-center gap-4 rounded-xl border border-line bg-panel p-4">
                  <div className="flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl bg-brand text-lg font-bold text-brand-ink">
                    {initials(user?.full_name)}
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-base font-bold text-ink">{user?.full_name}</div>
                    <div className="truncate text-sm text-muted">{user?.email}</div>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      <Badge tone={user?.account_status === 'active' ? 'solid' : 'gray'}>
                        {user?.account_status ? user.account_status.charAt(0).toUpperCase() + user.account_status.slice(1) : 'Active'}
                      </Badge>
                      <Badge tone={user?.email_verified ? 'outline' : 'gray'}>{user?.email_verified ? 'Email verified' : 'Email unverified'}</Badge>
                    </div>
                  </div>
                </div>

                <form onSubmit={saveProfile} className="space-y-4" noValidate>
                  {profileError && <ErrorBanner message={profileError} />}
                  <Field label="Full name" required hint="Shown on your dashboard greeting and in account notifications." error={profileError && profileName.trim().length < 2 ? profileError : undefined}>
                    <Input
                      value={profileName}
                      onChange={(e) => {
                        setProfileName(e.target.value)
                        if (profileError) setProfileError('')
                      }}
                      autoComplete="name"
                      maxLength={120}
                      aria-invalid={!!profileError}
                    />
                  </Field>
                  <Field label="Email address" hint="Email changes require password confirmation and verification of the new address.">
                    <div className="flex flex-wrap items-center gap-2">
                      <Input value={user?.email || ''} readOnly disabled className="flex-1" />
                      <Button type="button" variant="secondary" onClick={() => navigate('/account')}>
                        <Mail className="h-4 w-4" /> Change email
                      </Button>
                    </div>
                  </Field>
                  <div className="flex flex-wrap items-center justify-end gap-2 border-t border-line pt-4">
                    <Button type="button" variant="secondary" onClick={() => { setProfileName(user?.full_name || ''); setProfileError('') }} disabled={savingProfile}>
                      Reset
                    </Button>
                    <Button type="submit" loading={savingProfile}>
                      Save profile
                    </Button>
                  </div>
                </form>
              </Card>

              <Card title="Account & security" subtitle="Sessions, activity log, email verification and account status.">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <p className="max-w-xl text-sm leading-relaxed text-muted">
                    Review where you are signed in, sign out other devices, change your email address and inspect your recent
                    security activity.
                  </p>
                  <Button variant="secondary" onClick={() => navigate('/account')}>
                    Open account & security <ExternalLink className="h-3.5 w-3.5" />
                  </Button>
                </div>
              </Card>
            </>
          )}

          {/* ---------------------------------------------------------- */}
          {/*  SECURITY                                                  */}
          {/* ---------------------------------------------------------- */}
          {tab === 'security' && (
            <>
              <Card title="Change password" subtitle="Choose a strong password you do not use anywhere else.">
                <form onSubmit={handleSubmitPw(changePassword)} className="space-y-4" noValidate>
                  {pwServerError && <ErrorBanner message={pwServerError} />}
                  <Field label="Current password" required error={pwErrors.current_password?.message} htmlFor="settings-current-pw">
                    <PasswordInput
                      id="settings-current-pw"
                      autoComplete="current-password"
                      placeholder="Enter current password"
                      {...registerPw('current_password')}
                    />
                  </Field>
                  <div className="grid gap-4 sm:grid-cols-2">
                    <Field label="New password" required error={pwErrors.new_password?.message} htmlFor="settings-new-pw">
                      <PasswordInput
                        id="settings-new-pw"
                        autoComplete="new-password"
                        placeholder="New strong password"
                        {...registerPw('new_password')}
                      />
                    </Field>
                    <Field label="Confirm new password" required error={pwErrors.confirm_password?.message} htmlFor="settings-confirm-pw">
                      <PasswordInput
                        id="settings-confirm-pw"
                        autoComplete="new-password"
                        placeholder="Re-enter new password"
                        {...registerPw('confirm_password')}
                      />
                    </Field>
                  </div>
                  <PasswordStrength password={newPasswordValue} />
                  <InfoBanner message="Changing your password signs out every active session, including this one. You will need to sign in again with the new password." icon={<LockKeyhole className="h-4 w-4" />} />
                  <div className="flex flex-wrap items-center justify-end gap-2 border-t border-line pt-4">
                    <Button type="button" variant="secondary" onClick={() => { resetPw(); setPwServerError('') }} disabled={pwSubmitting}>
                      Clear
                    </Button>
                    <Button type="submit" loading={pwSubmitting}>
                      Update password
                    </Button>
                  </div>
                </form>
              </Card>

              <Card
                title="Active sessions"
                subtitle="Devices currently signed in to your household account."
                action={
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={otherSessions.length === 0 || sessionsLoading}
                    onClick={() => setConfirmRevokeOthers(true)}
                  >
                    Sign out other sessions
                  </Button>
                }
              >
                {sessionsError && <ErrorBanner message={sessionsError} onRetry={() => void loadSessions()} />}
                {sessionsLoading && sessions.length === 0 ? (
                  <div className="py-6 text-center text-sm text-muted">Loading sessions…</div>
                ) : sessions.length === 0 ? (
                  <EmptyState title="No active sessions found" message="If you are signed in, try reloading this section." />
                ) : (
                  <ul className="divide-y divide-line rounded-lg border border-line">
                    {sessions.map((s) => (
                      <li key={s.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
                        <div className="flex min-w-0 items-start gap-3">
                          <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-line bg-panel text-ink">
                            {/mobile|android|iphone/i.test(s.user_agent || '') ? <Smartphone className="h-4 w-4" /> : <Laptop className="h-4 w-4" />}
                          </span>
                          <div className="min-w-0">
                            <div className="flex flex-wrap items-center gap-2 text-[13px] font-semibold text-ink">
                              {describeAgent(s.user_agent)}
                              {s.current && <Badge tone="solid">This device</Badge>}
                              {s.remember_me && <Badge tone="gray">Remembered</Badge>}
                            </div>
                            <div className="mt-0.5 text-[11px] leading-relaxed text-muted">
                              IP {s.ip_address || 'unknown'} · Last active {formatDateTime(s.last_seen_at)} · Started {formatDateTime(s.created_at)}
                            </div>
                          </div>
                        </div>
                        {!s.current && (
                          <Button size="sm" variant="secondary" onClick={() => void handleRevokeSession(s)}>
                            Sign out
                          </Button>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </Card>

              <Card title="Other security tools" subtitle="Email change, verification status and full activity history live in Account & Security.">
                <Button variant="secondary" onClick={() => navigate('/account')}>
                  Open account & security <ExternalLink className="h-3.5 w-3.5" />
                </Button>
              </Card>
            </>
          )}

          {/* ---------------------------------------------------------- */}
          {/*  FINANCIAL                                                 */}
          {/* ---------------------------------------------------------- */}
          {tab === 'financial' && (
            <Card title="Financial settings" subtitle="Household identity, money display and opening balance used in reports.">
              <form onSubmit={saveFinancial} className="space-y-5" noValidate>
                {financialError && <ErrorBanner message={financialError} />}

                <div className="grid gap-4 sm:grid-cols-2">
                  <Field label="Household name" required hint="Shown on the dashboard and reports." className="sm:col-span-2">
                    <Input
                      value={financial.household_name}
                      onChange={(e) => setFinancial({ ...financial, household_name: e.target.value })}
                      maxLength={100}
                      placeholder="e.g. Muhammad's Household"
                    />
                  </Field>
                  <Field label="Currency" hint="All display amounts in this build use PKR (Rs.).">
                    <Select value={financial.currency} onChange={(e) => setFinancial({ ...financial, currency: e.target.value })}>
                      {(settings.options.currencies.length ? settings.options.currencies : ['PKR']).map((c) => (
                        <option key={c} value={c}>
                          {c}
                        </option>
                      ))}
                    </Select>
                  </Field>
                  <Field label="Date format" hint="Used for dates in reports and exports.">
                    <Select value={financial.date_format} onChange={(e) => setFinancial({ ...financial, date_format: e.target.value })}>
                      {(settings.options.date_formats.length ? settings.options.date_formats : ['DD/MM/YYYY', 'MM/DD/YYYY', 'YYYY-MM-DD']).map((f) => (
                        <option key={f} value={f}>
                          {f}
                        </option>
                      ))}
                    </Select>
                  </Field>
                  <Field label="Timezone" hint="Determines the current month and monthly boundaries." className="sm:col-span-2">
                    <Select value={financial.timezone} onChange={(e) => setFinancial({ ...financial, timezone: e.target.value })}>
                      {(settings.options.timezones.length ? settings.options.timezones : [settings.timezone]).map((tz) => (
                        <option key={tz} value={tz}>
                          {tz}
                        </option>
                      ))}
                    </Select>
                  </Field>
                </div>

                <div className="rounded-xl border border-line bg-panel p-4">
                  <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <div className="text-[13px] font-bold text-ink">Opening balance</div>
                      <p className="mt-0.5 text-xs leading-relaxed text-muted">
                        Starting cash you had before HomeFlow. When configured,{' '}
                        <span className="font-semibold text-ink">Available balance = opening balance + cumulative remaining balance (total income - total expenses)</span>.
                        Leave blank to unset it and use cumulative closing balance only.
                      </p>
                    </div>
                    {settings.opening_balance !== null && (
                      <Button type="button" size="sm" variant="secondary" onClick={() => void clearOpeningBalance()} disabled={savingFinancial}>
                        Clear opening balance
                      </Button>
                    )}
                  </div>
                  <div className="grid gap-4 sm:grid-cols-2">
                    <Field
                      label="Opening balance (PKR)"
                      hint="Non-negative amount, up to 2 decimal places. Current saved value: "
                    >
                      <Input
                        type="number"
                        inputMode="decimal"
                        min={0}
                        step="0.01"
                        value={financial.opening_balance}
                        onChange={(e) => setFinancial({ ...financial, opening_balance: e.target.value })}
                        placeholder="e.g. 50000"
                      />
                    </Field>
                    <div className="rounded-lg border border-line bg-surface px-4 py-3 text-xs leading-relaxed text-muted">
                      <div className="font-semibold text-ink">Currently saved</div>
                      <div className="mt-1 text-lg font-bold text-ink tabular-nums">
                        {settings.opening_balance !== null ? money(settings.opening_balance) : 'Not configured'}
                      </div>
                      <div className="mt-1">
                        {settings.opening_balance !== null
                          ? 'Available balance is shown on reports and the dashboard monthly summary.'
                          : 'Available balance is hidden; cumulative closing balance shows cumulative remaining balance (total income - total expenses).'}
                      </div>
                    </div>
                  </div>
                </div>

                <div className="rounded-lg border border-line px-4 py-3 text-xs leading-relaxed text-muted">
                  <strong className="text-ink">Monthly period:</strong> reports follow full calendar months (1st to the last
                  day). Use the month selector on any page to choose the period you want to review.
                </div>

                <div className="flex flex-wrap items-center justify-end gap-2 border-t border-line pt-4">
                  <Button
                    type="button"
                    variant="secondary"
                    disabled={savingFinancial}
                    onClick={() =>
                      setFinancial({
                        household_name: settings.household_name,
                        currency: settings.currency,
                        timezone: settings.timezone,
                        date_format: settings.date_format,
                        opening_balance: settings.opening_balance ?? '',
                      })
                    }
                  >
                    Reset changes
                  </Button>
                  <Button type="submit" loading={savingFinancial}>
                    Save financial settings
                  </Button>
                </div>
              </form>
            </Card>
          )}

          {/* ---------------------------------------------------------- */}
          {/*  APPEARANCE                                                */}
          {/* ---------------------------------------------------------- */}
          {tab === 'appearance' && (
            <>
              <Card title="Appearance" subtitle="Choose how HomeFlow looks. Applies to every page, chart, table and dialog.">
                <div className="grid gap-3 min-[520px]:grid-cols-3" role="radiogroup" aria-label="Theme">
                  {(
                    [
                      { key: 'light', label: 'Light', description: 'White surfaces, black ink', icon: Sun },
                      { key: 'dark', label: 'Dark', description: 'Near-black surfaces, light ink', icon: Moon },
                      { key: 'system', label: 'System', description: 'Follow device setting', icon: Monitor },
                    ] as const
                  ).map((opt) => {
                    const active = theme === opt.key
                    const Icon = opt.icon
                    return (
                      <button
                        key={opt.key}
                        type="button"
                        role="radio"
                        aria-checked={active}
                        onClick={() => void changeTheme(opt.key)}
                        className={cn(
                          'group cursor-pointer rounded-xl border p-3 text-left transition',
                          active ? 'border-brand ring-2 ring-brand/20' : 'border-line hover:border-faint/70 hover:bg-hover',
                        )}
                      >
                        <div
                          className={cn(
                            'mb-3 h-24 overflow-hidden rounded-lg border p-2',
                            opt.key === 'light' && 'border-neutral-200 bg-white',
                            opt.key === 'dark' && 'border-neutral-800 bg-[#0a0a0a]',
                            opt.key === 'system' && 'border-neutral-300 bg-gradient-to-r from-white from-50% to-[#0a0a0a] to-50%',
                          )}
                        >
                          <div className="flex h-full gap-1.5">
                            <div className={cn('w-1/4 rounded', opt.key === 'dark' ? 'bg-[#1c1c1c]' : 'bg-neutral-100')} />
                            <div className="flex flex-1 flex-col gap-1.5">
                              <div className={cn('h-2 w-2/3 rounded', opt.key === 'dark' ? 'bg-neutral-200' : 'bg-neutral-900')} />
                              <div className="grid flex-1 grid-cols-2 gap-1.5">
                                <div className={cn('rounded border', opt.key === 'dark' ? 'border-neutral-800 bg-[#151515]' : 'border-neutral-200 bg-white')} />
                                <div className={cn('rounded border', opt.key === 'dark' ? 'border-neutral-800 bg-[#151515]' : 'border-neutral-200 bg-neutral-50')} />
                              </div>
                            </div>
                          </div>
                        </div>
                        <div className="flex items-center justify-between gap-2">
                          <span className="flex items-center gap-2 text-[13px] font-bold text-ink">
                            <Icon className="h-4 w-4" /> {opt.label}
                          </span>
                          {active && (
                            <span className="flex h-5 w-5 items-center justify-center rounded-full bg-brand text-brand-ink">
                              <Check className="h-3 w-3" strokeWidth={2.5} />
                            </span>
                          )}
                        </div>
                        <div className="mt-0.5 text-[11px] text-muted">{opt.description}</div>
                      </button>
                    )
                  })}
                </div>
                <div className="mt-4">
                  <InfoBanner
                    message={
                      <>
                        Current selection: <strong className="text-ink">{theme === 'system' ? 'System' : theme === 'dark' ? 'Dark' : 'Light'}</strong>.
                        The quick toggle in the top header switches between light and dark and saves the preference too.
                      </>
                    }
                    icon={<Palette className="h-4 w-4" />}
                  />
                </div>
              </Card>

              <Card title="Layout" subtitle="Density and sidebar preferences for this device.">
                <div className="flex items-start justify-between gap-4 rounded-lg border border-line px-4 py-3.5">
                  <div>
                    <div className="text-[13px] font-semibold text-ink">Collapse sidebar by default</div>
                    <p className="mt-0.5 text-xs leading-relaxed text-muted">
                      Show the compact icon-only sidebar (76px) instead of the full expanded sidebar (250px) on desktop. You can
                      still expand it any time from the sidebar footer.
                    </p>
                  </div>
                  <Toggle
                    checked={sidebarCollapsed}
                    onChange={(next) => {
                      setSidebarCollapsed(next)
                      toast({ title: next ? 'Sidebar collapsed' : 'Sidebar expanded', tone: 'success' })
                    }}
                    label="Collapse sidebar by default"
                  />
                </div>
                <div className="mt-4 flex items-start justify-between gap-4 rounded-lg border border-line px-4 py-3.5">
                  <div>
                    <div className="text-[13px] font-semibold text-ink">Monochrome theme</div>
                    <p className="mt-0.5 text-xs leading-relaxed text-muted">
                      HomeFlow uses a strict black, white and gray palette across light and dark mode for maximum clarity and
                      contrast.
                    </p>
                  </div>
                  <Badge tone="outline">Active</Badge>
                </div>
              </Card>
            </>
          )}

          {/* ---------------------------------------------------------- */}
          {/*  NOTIFICATIONS                                             */}
          {/* ---------------------------------------------------------- */}
          {tab === 'notifications' && (
            <Card title="Notifications" subtitle="Choose which account alerts you receive in-app and by email (when email delivery is configured).">
              <form onSubmit={saveNotifications} className="space-y-4" noValidate>
                <div className="divide-y divide-line rounded-xl border border-line">
                  <div className="flex items-start justify-between gap-4 px-4 py-4">
                    <div>
                      <div className="text-[13px] font-semibold text-ink">Security alerts</div>
                      <p className="mt-0.5 text-xs leading-relaxed text-muted">
                        New sign-ins, password or email changes, account status changes and support-access activity.
                      </p>
                    </div>
                    <Checkbox
                      checked={notify.notify_security}
                      onChange={(e) => setNotify({ ...notify, notify_security: e.target.checked })}
                      aria-label="Security alerts"
                    />
                  </div>
                  <div className="flex items-start justify-between gap-4 px-4 py-4">
                    <div>
                      <div className="text-[13px] font-semibold text-ink">Monthly summary</div>
                      <p className="mt-0.5 text-xs leading-relaxed text-muted">
                        A monthly wrap-up reminder with income, expenses, remaining balance and outstanding udhar.
                      </p>
                    </div>
                    <Checkbox
                      checked={notify.notify_monthly_summary}
                      onChange={(e) => setNotify({ ...notify, notify_monthly_summary: e.target.checked })}
                      aria-label="Monthly summary"
                    />
                  </div>
                </div>
                <InfoBanner
                  message="Security notifications about critical account events may still be delivered even if optional alerts are turned off, so you can always act on suspicious activity."
                  icon={<ShieldCheck className="h-4 w-4" />}
                />
                <div className="flex flex-wrap items-center justify-end gap-2 border-t border-line pt-4">
                  <Button
                    type="button"
                    variant="secondary"
                    disabled={savingNotify}
                    onClick={() => setNotify({ notify_security: settings.notify_security, notify_monthly_summary: settings.notify_monthly_summary })}
                  >
                    Reset
                  </Button>
                  <Button type="submit" loading={savingNotify}>
                    Save notification preferences
                  </Button>
                </div>
              </form>
            </Card>
          )}

          {/* ---------------------------------------------------------- */}
          {/*  SUPPORT ACCESS                                            */}
          {/* ---------------------------------------------------------- */}
          {tab === 'support' && (
            <>
              <Card title="Support access consent" subtitle="Exceptional, consent-gated, read-only access for troubleshooting.">
                <div className="flex flex-wrap items-start justify-between gap-4 rounded-xl border border-line bg-panel p-4">
                  <div className="max-w-2xl">
                    <div className="text-[13px] font-bold text-ink">Allow administrators to request support access</div>
                    <p className="mt-1 text-xs leading-relaxed text-muted">
                      Support access is off by default. When you allow it, an administrator can request a time-limited,
                      read-only view of your workspace for support purposes. You can revoke an active grant at any time, and
                      every access is recorded in the audit log. Administrators can never see passwords or session tokens.
                    </p>
                    {!settings.support_access_enabled && (
                      <p className="mt-2 text-xs font-medium text-ink">
                        Support access is currently disabled globally by the platform administrator.
                      </p>
                    )}
                  </div>
                  <div className="flex items-center gap-2.5">
                    <span className="text-xs font-semibold text-ink">{settings.support_access_consent ? 'Allowed' : 'Off'}</span>
                    <Toggle
                      checked={settings.support_access_consent}
                      onChange={(next) => void setConsent(next)}
                      disabled={savingSupport || (!settings.support_access_enabled && !settings.support_access_consent)}
                      label="Allow support access"
                    />
                  </div>
                </div>
                <div className="mt-4">
                  <InfoBanner
                    message="Withdrawing consent immediately revokes every active support-access grant. Access is always read-only and limited to the grant's expiry time."
                    icon={<LifeBuoy className="h-4 w-4" />}
                  />
                </div>
              </Card>

              <Card
                title="Active support grants"
                subtitle={grants.length === 0 ? 'No administrator currently has access to your workspace.' : `${grants.length} active ${grants.length === 1 ? 'grant' : 'grants'}`}
                action={
                  <Button size="sm" variant="secondary" onClick={() => void refreshGrants()}>
                    <RefreshCw className="h-3.5 w-3.5" /> Refresh
                  </Button>
                }
              >
                {grants.length === 0 ? (
                  <EmptyState title="No active support grants" message="If you contact support, you can allow access here. Every grant is time-limited and audited." icon={<LifeBuoy className="h-5 w-5" />} />
                ) : (
                  <ul className="divide-y divide-line rounded-lg border border-line">
                    {grants.map((g) => (
                      <li key={g.id} className="flex flex-wrap items-start justify-between gap-3 px-4 py-3.5">
                        <div className="min-w-0">
                          <div className="text-[13px] font-semibold text-ink">
                            {g.admin_name}
                            {g.admin_email && <span className="ml-2 text-xs font-normal text-muted">{g.admin_email}</span>}
                          </div>
                          <p className="mt-1 text-xs leading-relaxed text-muted">Reason: {g.reason}</p>
                          <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-faint">
                            <span className="inline-flex items-center gap-1">
                              <Clock className="h-3 w-3" /> Expires {formatDateTime(g.expires_at)}
                            </span>
                            <span>Accessed {g.access_count} {g.access_count === 1 ? 'time' : 'times'}</span>
                            {g.last_accessed_at && <span>Last: {formatDateTime(g.last_accessed_at)}</span>}
                            {g.created_at && <span>Granted {formatDate(g.created_at)}</span>}
                          </div>
                        </div>
                        <Button size="sm" variant="secondary" onClick={() => setGrantToRevoke(g)}>
                          Revoke
                        </Button>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
            </>
          )}
        </div>
      </div>

      <ConfirmDialog
        open={grantToRevoke !== null}
        title="Revoke support access?"
        message={
          grantToRevoke ? (
            <>
              Revoke <strong className="text-ink">{grantToRevoke.admin_name}</strong>&apos;s read-only access to your workspace?
              They will need a new grant and your consent to access it again.
            </>
          ) : (
            ''
          )
        }
        confirmLabel="Revoke access"
        loading={revokingGrant}
        onConfirm={() => void revokeGrant()}
        onCancel={() => {
          if (!revokingGrant) setGrantToRevoke(null)
        }}
      />

      <ConfirmDialog
        open={confirmWithdraw}
        title="Withdraw support access consent?"
        message="All active support grants will be revoked immediately and administrators will not be able to request access until you turn consent back on."
        confirmLabel="Withdraw consent"
        loading={savingSupport}
        onConfirm={() => void withdrawConsent()}
        onCancel={() => {
          if (!savingSupport) setConfirmWithdraw(false)
        }}
      />

      <ConfirmDialog
        open={confirmRevokeOthers}
        title="Sign out other sessions?"
        message="Every other device signed in to your account will be signed out immediately. This device stays signed in."
        confirmLabel="Sign out other sessions"
        loading={revokingOthers}
        onConfirm={() => void handleRevokeOthers()}
        onCancel={() => {
          if (!revokingOthers) setConfirmRevokeOthers(false)
        }}
      />
    </div>
  )
}
