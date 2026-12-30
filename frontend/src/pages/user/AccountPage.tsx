import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { Bell, Check, Laptop, Mail, Settings, ShieldCheck, UserRound } from 'lucide-react'
import { api } from '../../api'
import { useAuth } from '../../context/AuthContext'
import { useToast } from '../../context/ToastContext'
import { formatDateTime, initials } from '../../utils/format'
import { PasswordInput } from '../../components/forms/PasswordInput'
import {
  Badge,
  Button,
  Card,
  ConfirmDialog,
  EmptyState,
  ErrorBanner,
  Field,
  Input,
  PageHeader,
  PageSkeleton,
  SuccessBanner,
} from '../../components/ui'

interface NotificationRow {
  id: number
  title: string
  message: string
  category: string
  created_at: string
  read_at: string | null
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

interface ActivityRow {
  id: number
  action: string
  entity_type: string | null
  created_at: string
  ip_address: string | null
}

function humanAction(action: string): string {
  return action
    .replace(/[._]/g, ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase())
}

export default function AccountPage() {
  const { user, updateProfile, changeEmail } = useAuth()
  const { toast } = useToast()
  const navigate = useNavigate()

  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const [notifications, setNotifications] = useState<NotificationRow[]>([])
  const [unread, setUnread] = useState(0)
  const [sessions, setSessions] = useState<SessionRow[]>([])
  const [activity, setActivity] = useState<ActivityRow[]>([])
  const [notifBusy, setNotifBusy] = useState<number | 'all' | null>(null)

  const [fullName, setFullName] = useState(user?.full_name || '')
  const [savingName, setSavingName] = useState(false)
  const [newEmail, setNewEmail] = useState('')
  const [emailPassword, setEmailPassword] = useState('')
  const [sendingEmail, setSendingEmail] = useState(false)
  const [emailError, setEmailError] = useState('')
  const [devEmailUrl, setDevEmailUrl] = useState<string | null>(null)

  const [revokeSessionId, setRevokeSessionId] = useState<number | null>(null)
  const [revokeOthersOpen, setRevokeOthersOpen] = useState(false)
  const [working, setWorking] = useState(false)

  const load = useCallback(async (quiet = false) => {
    try {
      const [n, s, a] = await Promise.all([
        api<{ items: NotificationRow[]; unread_count: number }>('/notifications?limit=50'),
        api<{ items: SessionRow[] }>('/auth/sessions'),
        api<{ items: ActivityRow[] }>('/auth/activity?limit=30'),
      ])
      setNotifications(n.items || [])
      setUnread(n.unread_count || 0)
      setSessions(s.items || [])
      setActivity(a.items || [])
      setError('')
    } catch (err) {
      if (!quiet) setError(err instanceof Error ? err.message : 'Could not load account details.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  useEffect(() => {
    setFullName(user?.full_name || '')
  }, [user?.full_name])

  const saveName = async (e: FormEvent) => {
    e.preventDefault()
    setError('')
    setNotice('')
    const name = fullName.trim()
    if (name.length < 2) {
      setError('Please enter your full name (at least 2 characters).')
      return
    }
    setSavingName(true)
    try {
      await updateProfile(name)
      setNotice('Profile updated.')
      toast({ title: 'Profile updated', description: 'Your name was saved.', tone: 'success' })
      await load(true)
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Could not update profile.'
      setError(message)
      toast({ title: 'Could not update profile', description: message, tone: 'error' })
    } finally {
      setSavingName(false)
    }
  }

  const requestEmailChange = async (e: FormEvent) => {
    e.preventDefault()
    setEmailError('')
    setDevEmailUrl(null)
    if (!newEmail.trim()) {
      setEmailError('Enter the new email address.')
      return
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(newEmail.trim())) {
      setEmailError('Enter a valid email address.')
      return
    }
    if (!emailPassword) {
      setEmailError('Enter your current password to confirm this change.')
      return
    }
    setSendingEmail(true)
    try {
      const res = await changeEmail(newEmail.trim(), emailPassword)
      setNotice(`Confirmation link sent to ${res.pending_email}. Your email stays unchanged until you confirm it.`)
      setDevEmailUrl(res.dev_verification_url || null)
      setNewEmail('')
      setEmailPassword('')
      toast({
        title: 'Confirmation link sent',
        description: `Check ${res.pending_email} and open the link to finish changing your email.`,
        tone: 'success',
      })
      await load(true)
    } catch (err) {
      setEmailError(err instanceof Error ? err.message : 'Could not request email change.')
    } finally {
      setSendingEmail(false)
    }
  }

  const markRead = async (id: number) => {
    setNotifBusy(id)
    try {
      await api(`/notifications/${id}/read`, { method: 'POST' })
      await load(true)
    } catch (err) {
      toast({ title: 'Could not update notification', description: err instanceof Error ? err.message : 'Please try again.', tone: 'error' })
    } finally {
      setNotifBusy(null)
    }
  }

  const markAllRead = async () => {
    setNotifBusy('all')
    try {
      await api('/notifications/read-all', { method: 'POST' })
      toast({ title: 'All notifications marked read', tone: 'success' })
      await load(true)
    } catch (err) {
      toast({ title: 'Could not update notifications', description: err instanceof Error ? err.message : 'Please try again.', tone: 'error' })
    } finally {
      setNotifBusy(null)
    }
  }

  const revokeSession = async () => {
    if (revokeSessionId == null) return
    const target = sessions.find((s) => s.id === revokeSessionId)
    setWorking(true)
    setError('')
    try {
      await api(`/auth/sessions/${revokeSessionId}`, { method: 'DELETE' })
      setRevokeSessionId(null)
      setNotice(target?.current ? 'You have been signed out on this device.' : 'Session signed out.')
      if (target?.current) {
        window.location.assign('/login')
        return
      }
      await load(true)
      toast({ title: 'Session signed out', description: 'That device will need to sign in again.', tone: 'success' })
    } catch (err) {
      setRevokeSessionId(null)
      const message = err instanceof Error ? err.message : 'Could not revoke session.'
      setError(message)
      toast({ title: 'Could not sign out session', description: message, tone: 'error' })
    } finally {
      setWorking(false)
    }
  }

  const revokeOthers = async () => {
    setWorking(true)
    setError('')
    try {
      const res = await api<{ message: string }>('/auth/sessions/revoke-others', { method: 'POST' })
      setRevokeOthersOpen(false)
      setNotice(res.message || 'Other sessions signed out.')
      toast({ title: 'Other sessions signed out', description: res.message || 'All other devices were signed out.', tone: 'success' })
      await load(true)
    } catch (err) {
      setRevokeOthersOpen(false)
      const message = err instanceof Error ? err.message : 'Could not revoke other sessions.'
      setError(message)
      toast({ title: 'Could not sign out other sessions', description: message, tone: 'error' })
    } finally {
      setWorking(false)
    }
  }

  const revokeTarget = revokeSessionId != null ? sessions.find((s) => s.id === revokeSessionId) : null

  if (loading) {
    return (
      <div>
        <PageHeader eyebrow="Account" title="Account & Security" subtitle="Profile, email address, notifications, active sessions and recent activity." />
        <PageSkeleton />
      </div>
    )
  }

  return (
    <div>
      <PageHeader
        eyebrow="Account"
        title="Account & Security"
        subtitle="Manage your identity, email address, notifications, active sessions and review recent account activity."
        actions={
          <Button variant="secondary" onClick={() => navigate('/settings')}>
            <Settings className="h-4 w-4" /> Open settings
          </Button>
        }
      />

      {error && (
        <div className="mb-5">
          <ErrorBanner message={error} />
        </div>
      )}
      {notice && (
        <div className="mb-5">
          <SuccessBanner message={notice} />
        </div>
      )}

      <div className="mb-5 grid gap-5 lg:grid-cols-2 min-w-0">
        <Card title="Profile" subtitle="Your name as shown across your household workspace">
          <div className="mb-5 flex items-center gap-3.5">
            <div className="flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl bg-brand text-base font-bold text-brand-ink">
              {initials(user?.full_name)}
            </div>
            <div className="min-w-0">
              <div className="truncate text-base font-bold tracking-tight text-ink">{user?.full_name}</div>
              <div className="mt-0.5 flex flex-wrap items-center gap-1.5">
                <Badge tone={user?.email_verified ? 'solid' : 'outline'}>
                  {user?.email_verified ? 'Email verified' : 'Email not verified'}
                </Badge>
                {user?.account_status && (
                  <Badge tone="gray" dot={false}>
                    Account {user.account_status}
                  </Badge>
                )}
              </div>
            </div>
          </div>
          <form onSubmit={saveName} className="space-y-4" noValidate>
            <Field label="Full name" required>
              <Input value={fullName} onChange={(e) => setFullName(e.target.value)} maxLength={120} autoComplete="name" placeholder="Your full name" />
            </Field>
            <Field label="Account email" hint="Use the change-email form to update your sign-in address.">
              <div className="flex h-10 items-center gap-2 rounded-lg border border-line bg-panel px-3.5 text-sm text-muted">
                <Mail className="h-4 w-4 shrink-0 text-faint" />
                <span className="truncate">{user?.email}</span>
              </div>
            </Field>
            <div className="flex justify-end">
              <Button type="submit" loading={savingName} disabled={fullName.trim() === (user?.full_name || '')}>
                Save profile
              </Button>
            </div>
          </form>
        </Card>

        <Card
          title="Change email address"
          subtitle="We send a confirmation link to the new address. The change takes effect only after you open that link."
        >
          <form onSubmit={requestEmailChange} className="space-y-4" noValidate>
            {emailError && <ErrorBanner message={emailError} />}
            <Field label="New email address" required>
              <Input
                type="email"
                value={newEmail}
                onChange={(e) => setNewEmail(e.target.value)}
                placeholder="new.address@example.com"
                autoComplete="email"
              />
            </Field>
            <Field label="Current password" required hint="Required to confirm it is really you requesting this change.">
              <PasswordInput
                value={emailPassword}
                onChange={(e) => setEmailPassword(e.target.value)}
                autoComplete="current-password"
                placeholder="Enter your current password"
              />
            </Field>
            {devEmailUrl && (
              <div className="rounded-xl border border-dashed border-line bg-panel px-4 py-3 text-xs">
                <div className="mb-1 font-semibold text-ink">Development mode — confirmation link only (no SMTP configured):</div>
                <a href={devEmailUrl} className="break-all font-medium text-ink underline underline-offset-2">
                  {devEmailUrl}
                </a>
              </div>
            )}
            <div className="flex flex-wrap items-center justify-between gap-2 min-w-0">
              <span className="text-[11px] text-faint truncate min-w-0">Current address: {user?.email}</span>
              <Button type="submit" variant="secondary" loading={sendingEmail}>
                Send confirmation link
              </Button>
            </div>
          </form>
        </Card>
      </div>

      <Card
        className="mb-5"
        title={
          <span className="inline-flex items-center gap-2">
            <Bell className="h-4 w-4 text-ink" /> Notifications
          </span>
        }
        subtitle={unread > 0 ? `${unread} unread notification${unread === 1 ? '' : 's'}` : 'You are all caught up.'}
        action={
          unread > 0 ? (
            <Button size="sm" variant="secondary" onClick={() => void markAllRead()} loading={notifBusy === 'all'} disabled={notifBusy !== null}>
              <Check className="h-3.5 w-3.5" /> Mark all read
            </Button>
          ) : undefined
        }
      >
        {notifications.length === 0 ? (
          <EmptyState
            icon={<Bell className="h-5 w-5" />}
            title="No notifications yet"
            message="Bill reminders, security alerts and account updates will appear here."
            className="py-8"
          />
        ) : (
          <ul className="space-y-2.5">
            {notifications.map((n) => (
              <li
                key={n.id}
                className={`flex flex-wrap items-start justify-between gap-3 rounded-xl border p-3.5 transition ${
                  n.read_at ? 'border-line bg-surface' : 'border-brand/25 bg-panel'
                }`}
              >
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-semibold text-ink">{n.title}</span>
                    <Badge tone="gray" dot={false}>
                      {n.category}
                    </Badge>
                    {!n.read_at && <Badge tone="solid">New</Badge>}
                  </div>
                  <p className="mt-1 text-sm leading-relaxed text-muted">{n.message}</p>
                  <div className="mt-1 text-[11px] text-faint">{formatDateTime(n.created_at)}</div>
                </div>
                {!n.read_at && (
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => void markRead(n.id)}
                    loading={notifBusy === n.id}
                    disabled={notifBusy !== null}
                  >
                    {notifBusy !== n.id && <Check className="h-3.5 w-3.5" />} Mark read
                  </Button>
                )}
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card
        className="mb-5"
        title={
          <span className="inline-flex items-center gap-2">
            <Laptop className="h-4 w-4 text-ink" /> Active sessions
          </span>
        }
        subtitle="Devices currently signed in to your account. Revoke any session you do not recognise."
        action={
          <Button
            size="sm"
            variant="secondary"
            onClick={() => setRevokeOthersOpen(true)}
            disabled={sessions.length <= 1}
            title={sessions.length <= 1 ? 'No other active sessions' : undefined}
          >
            Sign out other sessions
          </Button>
        }
        padded={false}
      >
        {sessions.length === 0 ? (
          <EmptyState
            icon={<Laptop className="h-5 w-5" />}
            title="No active sessions"
            message="Your active sign-in sessions will appear here."
            className="py-8"
          />
        ) : (
          <>
            <div className="divide-y divide-line md:hidden">
              {sessions.map((s) => (
                <article key={s.id} className="min-w-0 p-4">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <p className="min-w-0 flex-1 text-sm break-words text-ink">{s.user_agent || 'Unknown device'}</p>
                    <div className="flex flex-wrap gap-1.5">
                      {s.current && <Badge tone="solid">This device</Badge>}
                      {s.remember_me && (
                        <Badge tone="gray" dot={false}>
                          Remembered
                        </Badge>
                      )}
                    </div>
                  </div>
                  <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-[11px]">
                    <div className="min-w-0">
                      <dt className="text-muted">IP address</dt>
                      <dd className="mt-0.5 break-words text-ink">{s.ip_address || '—'}</dd>
                    </div>
                    <div className="min-w-0">
                      <dt className="text-muted">Expires</dt>
                      <dd className="mt-0.5 break-words text-ink">{formatDateTime(s.expires_at)}</dd>
                    </div>
                    <div className="min-w-0">
                      <dt className="text-muted">Signed in</dt>
                      <dd className="mt-0.5 break-words text-ink">{formatDateTime(s.created_at)}</dd>
                    </div>
                    <div className="min-w-0">
                      <dt className="text-muted">Last active</dt>
                      <dd className="mt-0.5 break-words text-ink">{formatDateTime(s.last_seen_at)}</dd>
                    </div>
                  </dl>
                  <div className="mt-3 flex justify-end border-t border-line pt-3">
                    <Button size="sm" variant="secondary" onClick={() => setRevokeSessionId(s.id)}>
                      {s.current ? 'Sign out' : 'Revoke'}
                    </Button>
                  </div>
                </article>
              ))}
            </div>
            <div className="table-scroll hidden max-w-full min-w-0 md:block">
              <table className="table-base min-w-[880px]">
                <thead>
                  <tr>
                    <th>Device</th>
                    <th>IP address</th>
                    <th>Signed in</th>
                    <th>Last active</th>
                    <th>Expires</th>
                    <th className="text-right">Action</th>
                  </tr>
                </thead>
              <tbody>
                {sessions.map((s) => (
                  <tr key={s.id}>
                    <td className="max-w-[300px]">
                      <div className="truncate text-sm text-ink" title={s.user_agent || ''}>
                        {s.user_agent || 'Unknown device'}
                      </div>
                      <div className="mt-1 flex flex-wrap gap-1.5">
                        {s.current && <Badge tone="solid">This device</Badge>}
                        {s.remember_me && (
                          <Badge tone="gray" dot={false}>
                            Remembered
                          </Badge>
                        )}
                      </div>
                    </td>
                    <td className="text-xs whitespace-nowrap text-muted">{s.ip_address || '—'}</td>
                    <td className="text-xs whitespace-nowrap text-muted">{formatDateTime(s.created_at)}</td>
                    <td className="text-xs whitespace-nowrap text-muted">{formatDateTime(s.last_seen_at)}</td>
                    <td className="text-xs whitespace-nowrap text-muted">{formatDateTime(s.expires_at)}</td>
                    <td className="text-right">
                      <Button size="sm" variant="secondary" onClick={() => setRevokeSessionId(s.id)}>
                        {s.current ? 'Sign out' : 'Revoke'}
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            </div>
          </>
        )}
      </Card>

      <Card
        title={
          <span className="inline-flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-ink" /> Recent account activity
          </span>
        }
        subtitle="The latest security-relevant events recorded for your account"
        padded={false}
      >
        {activity.length === 0 ? (
          <EmptyState
            icon={<ShieldCheck className="h-5 w-5" />}
            title="No activity recorded yet"
            message="Sign-ins, profile changes and security events will appear here."
            className="py-8"
          />
        ) : (
          <>
            <div className="divide-y divide-line md:hidden">
              {activity.map((a) => (
                <article key={a.id} className="min-w-0 p-4">
                  <div className="flex items-start justify-between gap-3">
                    <h3 className="min-w-0 font-medium break-words text-ink">{humanAction(a.action)}</h3>
                    <span className="shrink-0 text-[11px] text-muted">{a.ip_address || '—'}</span>
                  </div>
                  <div className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-muted">
                    <Badge tone="outline" dot={false}>
                      {a.entity_type || 'account'}
                    </Badge>
                    <span>{formatDateTime(a.created_at)}</span>
                  </div>
                </article>
              ))}
            </div>
            <div className="table-scroll hidden max-w-full min-w-0 md:block">
              <table className="table-base min-w-[640px]">
                <thead>
                  <tr>
                    <th>Event</th>
                    <th>Entity</th>
                    <th>When</th>
                    <th>IP address</th>
                  </tr>
                </thead>
              <tbody>
                {activity.map((a) => (
                  <tr key={a.id}>
                    <td className="font-medium text-ink">{humanAction(a.action)}</td>
                    <td className="text-xs text-muted">{a.entity_type || '—'}</td>
                    <td className="text-xs whitespace-nowrap text-muted">{formatDateTime(a.created_at)}</td>
                    <td className="text-xs whitespace-nowrap text-muted">{a.ip_address || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            </div>
          </>
        )}
      </Card>

      <div className="mt-4 flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
        <span className="inline-flex items-center gap-2">
          <UserRound className="h-3.5 w-3.5" /> Need to change your password, theme or financial preferences?
        </span>
        <Button size="sm" variant="ghost" onClick={() => navigate('/settings')}>
          Go to Settings
        </Button>
      </div>

      <ConfirmDialog
        open={revokeSessionId !== null}
        title={revokeTarget?.current ? 'Sign out this device?' : 'Revoke this session?'}
        message={
          revokeTarget?.current
            ? 'This is the device you are using now. Signing it out will return you to the login page.'
            : 'That device will need to sign in again with your email and password.'
        }
        confirmLabel={revokeTarget?.current ? 'Sign out this device' : 'Revoke session'}
        loading={working}
        onConfirm={() => void revokeSession()}
        onCancel={() => {
          if (!working) setRevokeSessionId(null)
        }}
      />
      <ConfirmDialog
        open={revokeOthersOpen}
        title="Sign out other sessions?"
        message="All devices except this one will be signed out immediately."
        confirmLabel="Sign out others"
        loading={working}
        onConfirm={() => void revokeOthers()}
        onCancel={() => {
          if (!working) setRevokeOthersOpen(false)
        }}
      />
    </div>
  )
}
