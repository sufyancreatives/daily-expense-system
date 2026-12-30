import { useCallback, useEffect, useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import {
  Activity,
  ArrowLeft,
  Ban,
  CalendarClock,
  KeyRound,
  Receipt,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  Trash2,
  UserCheck,
  UserX,
  Wallet,
} from 'lucide-react'
import { api } from '../../api'
import { useToast } from '../../context/ToastContext'
import { formatDate, formatDateTime, initials } from '../../utils/format'
import {
  Badge,
  Button,
  Card,
  ConfirmDialog,
  EmptyState,
  ErrorBanner,
  Field,
  InfoBanner,
  Input,
  Modal,
  PageHeader,
  PageSkeleton,
  Select,
  SummaryTile,
  Textarea,
} from '../../components/ui'

type Json = Record<string, any>

interface GrantRow {
  id: number
  admin_name?: string
  reason?: string
  created_at?: string
  expires_at?: string
}

type SimpleAction = 'activate' | 'deactivate' | 'reactivate' | 'reset-access'

const SIMPLE_ACTIONS: Record<
  SimpleAction,
  { title: string; confirmLabel: string; done: string; message: (name: string, email: string) => string }
> = {
  activate: {
    title: 'Activate account',
    confirmLabel: 'Activate account',
    done: 'Account activated',
    message: (name, email) =>
      `Activate ${name} (${email})? They will be able to sign in immediately, and any email-verification requirement will be marked as satisfied.`,
  },
  deactivate: {
    title: 'Deactivate account',
    confirmLabel: 'Deactivate account',
    done: 'Account deactivated',
    message: (name, email) =>
      `Deactivate ${name} (${email})? All active sessions will be signed out immediately. Household data is kept and the account can be reactivated later.`,
  },
  reactivate: {
    title: 'Reactivate account',
    confirmLabel: 'Reactivate account',
    done: 'Account reactivated',
    message: (name, email) =>
      `Reactivate ${name} (${email})? If their email is still unverified, the account will return to pending until verification.`,
  },
  'reset-access': {
    title: 'Reset account access',
    confirmLabel: 'Send reset link',
    done: 'Password reset link sent',
    message: (name, email) =>
      `Sign out all sessions for ${name} (${email}), clear any lockout, and email them a single-use password-reset link?`,
  },
}

function statusLabel(status: string): string {
  if (status === 'active') return 'Active'
  if (status === 'inactive') return 'Inactive'
  if (status === 'suspended') return 'Suspended'
  if (status === 'pending') return 'Pending verification'
  return status
}

function statusTone(status: string): 'solid' | 'outline' | 'gray' {
  if (status === 'active') return 'solid'
  if (status === 'pending' || status === 'suspended') return 'outline'
  return 'gray'
}

function humanAction(action: string): string {
  return action
    .replace(/[._]/g, ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase())
}

export default function AdminUserDetailPage() {
  const { userId } = useParams<{ userId: string }>()
  const navigate = useNavigate()
  const { toast } = useToast()

  const [user, setUser] = useState<Json | null>(null)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState('')

  const [acting, setActing] = useState<string | null>(null)
  const [confirmAction, setConfirmAction] = useState<SimpleAction | null>(null)
  const [suspendOpen, setSuspendOpen] = useState(false)
  const [suspendReason, setSuspendReason] = useState('')
  const [deleteOpen, setDeleteOpen] = useState(false)
  const [deleteEmail, setDeleteEmail] = useState('')
  const [deleteReason, setDeleteReason] = useState('')

  const [grantOpen, setGrantOpen] = useState(false)
  const [grantReason, setGrantReason] = useState('')
  const [grantDuration, setGrantDuration] = useState('30')
  const [revokeTarget, setRevokeTarget] = useState<GrantRow | null>(null)

  const [modalError, setModalError] = useState('')

  const load = useCallback(
    async (quiet = false) => {
      if (!userId) return
      if (quiet) setRefreshing(true)
      else setLoading(true)
      try {
        const d = await api<Json>(`/admin/users/${userId}`, { admin: true })
        setUser(d)
        setError('')
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Could not load this user.')
      } finally {
        setLoading(false)
        setRefreshing(false)
      }
    },
    [userId],
  )

  useEffect(() => {
    void load()
  }, [load])

  const counts = useMemo<Record<string, number>>(() => user?.counts || {}, [user])
  const activeGrants: GrantRow[] = useMemo(() => user?.support_access?.active_grants || [], [user])
  const consentEnabled = Boolean(user?.support_access?.consent_enabled)

  const runSimpleAction = async () => {
    if (!confirmAction || !user) return
    const action = confirmAction
    setActing(action)
    setError('')
    try {
      const res = await api<{ message?: string }>(`/admin/users/${user.id}/${action}`, { admin: true, method: 'POST' })
      setConfirmAction(null)
      toast({
        title: SIMPLE_ACTIONS[action].done,
        description: res?.message || `${user.full_name} · ${user.email}`,
        tone: 'success',
      })
      await load(true)
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Action failed.'
      setConfirmAction(null)
      setError(message)
      toast({ title: 'Action failed', description: message, tone: 'error' })
    } finally {
      setActing(null)
    }
  }

  const openSuspend = () => {
    setSuspendReason('')
    setModalError('')
    setSuspendOpen(true)
  }

  const submitSuspend = async () => {
    if (!user) return
    if (suspendReason.trim().length < 3) {
      setModalError('Please provide a reason for suspending this account (at least 3 characters).')
      return
    }
    setActing('suspend')
    setModalError('')
    try {
      const res = await api<{ message?: string }>(`/admin/users/${user.id}/suspend`, {
        admin: true,
        method: 'POST',
        body: { reason: suspendReason.trim() },
      })
      setSuspendOpen(false)
      setSuspendReason('')
      toast({
        title: 'Account suspended',
        description: res?.message || 'All active sessions were revoked and the user was notified.',
        tone: 'success',
      })
      await load(true)
    } catch (err) {
      setModalError(err instanceof Error ? err.message : 'Could not suspend user.')
    } finally {
      setActing(null)
    }
  }

  const openDelete = () => {
    setDeleteEmail('')
    setDeleteReason('')
    setModalError('')
    setDeleteOpen(true)
  }

  const deleteEmailMatches = Boolean(
    user && deleteEmail.trim().toLowerCase() === String(user.email || '').trim().toLowerCase(),
  )

  const submitDelete = async () => {
    if (!user) return
    if (!deleteEmailMatches) {
      setModalError('Type the user’s exact email address to confirm permanent deletion.')
      return
    }
    setActing('delete')
    setModalError('')
    try {
      const res = await api<{ message?: string }>(`/admin/users/${user.id}`, {
        admin: true,
        method: 'DELETE',
        body: { confirm_email: deleteEmail.trim(), reason: deleteReason.trim() || undefined },
      })
      toast({
        title: 'Account permanently deleted',
        description: res?.message || `${user.full_name} and all workspace data were erased.`,
        tone: 'success',
      })
      navigate('/admin/users', { replace: true })
    } catch (err) {
      setModalError(err instanceof Error ? err.message : 'Could not delete user.')
    } finally {
      setActing(null)
    }
  }

  const openGrant = () => {
    setGrantReason('')
    setGrantDuration('30')
    setModalError('')
    setGrantOpen(true)
  }

  const submitGrant = async (e: FormEvent) => {
    e.preventDefault()
    if (!user) return
    const reason = grantReason.trim()
    if (reason.length < 10) {
      setModalError('Enter a clear reason of at least 10 characters (recorded in the audit log and shared with the user).')
      return
    }
    const duration = Number(grantDuration)
    if (!Number.isInteger(duration) || duration < 5 || duration > 60) {
      setModalError('Duration must be a whole number between 5 and 60 minutes.')
      return
    }
    setActing('grant')
    setModalError('')
    try {
      await api('/admin/support-access', {
        admin: true,
        method: 'POST',
        body: { user_id: Number(user.id), reason, duration_minutes: duration },
      })
      setGrantOpen(false)
      setGrantReason('')
      toast({
        title: 'Read-only support access granted',
        description: `The user was notified. Access expires after ${duration} minutes and every access is audit logged.`,
        tone: 'success',
      })
      await load(true)
    } catch (err) {
      setModalError(err instanceof Error ? err.message : 'Could not grant support access.')
    } finally {
      setActing(null)
    }
  }

  const confirmRevoke = async () => {
    if (!revokeTarget) return
    setActing('revoke')
    setModalError('')
    try {
      await api(`/admin/support-access/${revokeTarget.id}/revoke`, { admin: true, method: 'POST' })
      setRevokeTarget(null)
      toast({ title: 'Support access revoked', description: 'The grant was ended immediately and the action was audit logged.', tone: 'success' })
      await load(true)
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Could not revoke support access.'
      setRevokeTarget(null)
      setError(message)
      toast({ title: 'Could not revoke grant', description: message, tone: 'error' })
    } finally {
      setActing(null)
    }
  }

  if (loading) {
    return (
      <div>
        <PageHeader eyebrow="User detail" title="Loading user…" subtitle="Account-level information and audit history." />
        <PageSkeleton />
      </div>
    )
  }

  if (!user) {
    return (
      <div>
        <PageHeader
          eyebrow="User detail"
          title="User not available"
          actions={
            <Button variant="secondary" onClick={() => navigate('/admin/users')}>
              <ArrowLeft className="h-4 w-4" /> Back to users
            </Button>
          }
        />
        <ErrorBanner message={error || 'This user could not be found.'} onRetry={() => void load()} />
      </div>
    )
  }

  const deletable = user.account_status === 'inactive' || user.account_status === 'suspended'
  const recentActions: Json[] = user.activity_summary?.recent_actions || []

  return (
    <div>
      <button
        type="button"
        onClick={() => navigate('/admin/users')}
        className="mb-3 inline-flex cursor-pointer items-center gap-1.5 text-xs font-semibold text-muted transition hover:text-ink"
      >
        <ArrowLeft className="h-3.5 w-3.5" /> Back to users
      </button>

      <PageHeader
        eyebrow="User detail"
        title={
          <span className="flex flex-wrap items-center gap-3">
            <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-brand text-sm font-bold text-brand-ink">
              {initials(user.full_name)}
            </span>
            {user.full_name}
          </span>
        }
        subtitle={`${user.email} · Account-level information only. Private household amounts, notes and records are never shown here.`}
        actions={
          <>
            <Button variant="secondary" onClick={() => void load(true)} loading={refreshing}>
              {!refreshing && <RefreshCw className="h-4 w-4" />} Refresh
            </Button>
            {user.account_status === 'active' && (
              <>
                <Button variant="secondary" onClick={() => setConfirmAction('deactivate')} disabled={acting !== null}>
                  <UserX className="h-4 w-4" /> Deactivate
                </Button>
                <Button variant="secondary" onClick={openSuspend} disabled={acting !== null}>
                  <Ban className="h-4 w-4" /> Suspend
                </Button>
              </>
            )}
            {user.account_status === 'pending' && (
              <Button variant="secondary" onClick={() => setConfirmAction('activate')} disabled={acting !== null}>
                <UserCheck className="h-4 w-4" /> Activate
              </Button>
            )}
            {(user.account_status === 'inactive' || user.account_status === 'suspended') && (
              <Button variant="secondary" onClick={() => setConfirmAction('reactivate')} disabled={acting !== null}>
                <RotateCcw className="h-4 w-4" /> Reactivate
              </Button>
            )}
            <Button variant="secondary" onClick={() => setConfirmAction('reset-access')} disabled={acting !== null}>
              <KeyRound className="h-4 w-4" /> Reset access
            </Button>
            <Button
              variant="secondary"
              onClick={openDelete}
              disabled={acting !== null || !deletable}
              title={
                deletable
                  ? 'Permanently delete this account and all of its workspace data'
                  : 'Deactivate or suspend the account before deleting it'
              }
            >
              <Trash2 className="h-4 w-4" /> Delete
            </Button>
          </>
        }
      />

      {error && (
        <div className="mb-5">
          <ErrorBanner message={error} onRetry={() => void load()} />
        </div>
      )}

      <div className="mb-5 grid gap-3 min-[520px]:grid-cols-2 lg:grid-cols-4" aria-label="Account overview">
        <SummaryTile label="Active sessions" value={counts.active_sessions ?? 0} hint="Devices currently signed in" icon={<Activity className="h-4 w-4" />} />
        <SummaryTile label="Income records" value={counts.income_records ?? 0} hint="Record count only — no amounts" icon={<Wallet className="h-4 w-4" />} />
        <SummaryTile label="Fixed bills" value={counts.fixed_expenses ?? 0} hint="Recurring / fixed bills created" icon={<Receipt className="h-4 w-4" />} />
        <SummaryTile label="Daily expenses" value={counts.daily_expenses ?? 0} hint="Everyday expense records" icon={<Receipt className="h-4 w-4" />} />
        <SummaryTile label="Bill payments" value={counts.expense_payments ?? 0} hint="Recorded fixed-bill payments" icon={<CalendarClock className="h-4 w-4" />} />
        <SummaryTile label="Borrowed loans" value={counts.borrowings ?? 0} hint="Borrowed (liability) records" icon={<Wallet className="h-4 w-4" />} />
        <SummaryTile label="Lent loans" value={counts.lending ?? 0} hint="Lent (receivable) records" icon={<Wallet className="h-4 w-4" />} />
        <SummaryTile label="Loan transactions" value={counts.loan_transactions ?? 0} hint="Repayments and receipts recorded" icon={<Activity className="h-4 w-4" />} />
      </div>

      <div className="mb-5">
        <InfoBanner
          message={
            <>
              <strong className="text-ink">Counts only, never contents.</strong> This view shows account metadata and activity counts. To
              inspect a workspace for support, the account owner must first enable support-access consent in their Settings, and you must open a
              time-limited, read-only, audit-logged grant below.
            </>
          }
        />
      </div>

      <div className="grid gap-5 xl:grid-cols-2">
        <Card title="Account details" subtitle="Registration, verification and security state">
          <dl className="space-y-3 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <dt className="text-muted">Account status</dt>
              <dd>
                <Badge tone={statusTone(user.account_status)} dot={false}>
                  {statusLabel(user.account_status)}
                </Badge>
              </dd>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <dt className="text-muted">Email verification</dt>
              <dd>
                {user.email_verified ? (
                  <Badge tone="outline" dot={false}>
                    Verified
                  </Badge>
                ) : (
                  <Badge tone="gray" dot={false}>
                    Unverified
                  </Badge>
                )}
              </dd>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <dt className="text-muted">Pending email change</dt>
              <dd className="font-medium text-ink">{user.has_pending_email_change ? 'Yes — awaiting confirmation' : 'No'}</dd>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <dt className="text-muted">Locked until</dt>
              <dd className="font-medium text-ink">{user.locked_until ? formatDateTime(user.locked_until) : 'Not locked'}</dd>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <dt className="text-muted">Last sign-in</dt>
              <dd className="font-medium text-ink">{user.last_login_at ? formatDateTime(user.last_login_at) : 'Never'}</dd>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <dt className="text-muted">Registered</dt>
              <dd className="font-medium text-ink">{formatDate(user.created_at)}</dd>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <dt className="text-muted">Terms accepted</dt>
              <dd className="font-medium text-ink">{user.terms_accepted_at ? formatDateTime(user.terms_accepted_at) : '—'}</dd>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3">
              <dt className="text-muted">User ID</dt>
              <dd className="font-mono text-xs text-ink">#{user.id}</dd>
            </div>
          </dl>
        </Card>

        <Card
          title="Activity & security summary"
          subtitle="Account-level event counts and the most recent actions"
          action={
            <Button size="sm" variant="secondary" onClick={() => navigate('/admin/activity')}>
              User activity
            </Button>
          }
        >
          <div className="grid grid-cols-2 gap-3">
            <div className="rounded-xl border border-line bg-panel p-3.5">
              <div className="text-[10px] font-semibold tracking-wide text-faint uppercase">Successful sign-ins</div>
              <div className="mt-1 text-xl font-bold text-ink tabular-nums">{user.activity_summary?.login_count ?? 0}</div>
            </div>
            <div className="rounded-xl border border-line bg-panel p-3.5">
              <div className="text-[10px] font-semibold tracking-wide text-faint uppercase">Failed / locked attempts</div>
              <div className="mt-1 text-xl font-bold text-ink tabular-nums">{user.activity_summary?.failed_login_count ?? 0}</div>
            </div>
          </div>
          <div className="mt-4">
            <div className="mb-2 text-[11px] font-semibold tracking-wide text-faint uppercase">Recent account actions</div>
            {recentActions.length === 0 ? (
              <p className="text-xs text-muted">No account activity recorded yet.</p>
            ) : (
              <ul className="divide-y divide-line rounded-xl border border-line">
                {recentActions.map((a, i) => (
                  <li key={i} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-xs">
                    <span className="font-medium text-ink">{humanAction(String(a.action || ''))}</span>
                    <span className="flex items-center gap-2 text-muted">
                      {a.entity_type && (
                        <Badge tone="gray" dot={false}>
                          {String(a.entity_type).replace(/_/g, ' ')}
                        </Badge>
                      )}
                      <span className="whitespace-nowrap">{formatDateTime(a.created_at)}</span>
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </Card>
      </div>

      <Card
        className="mt-5"
        title="Support access"
        subtitle="Exceptional, time-limited, read-only access. Requires the user's explicit consent and is fully audit logged."
        action={
          consentEnabled && activeGrants.length === 0 ? (
            <Button size="sm" onClick={openGrant} disabled={acting !== null}>
              <ShieldAlert className="h-3.5 w-3.5" /> Grant read-only access
            </Button>
          ) : undefined
        }
      >
        <div className="mb-4 flex flex-wrap items-center gap-2 text-xs">
          <span className="text-muted">User consent:</span>
          {consentEnabled ? (
            <Badge tone="solid">Consent enabled</Badge>
          ) : (
            <Badge tone="gray" dot={false}>
              Consent not enabled
            </Badge>
          )}
          <span className="text-muted">·</span>
          <span className="text-muted">
            Active grants: <strong className="text-ink tabular-nums">{activeGrants.length}</strong>
          </span>
        </div>

        {!consentEnabled && (
          <div className="rounded-xl border border-line bg-panel p-4 text-xs leading-relaxed text-muted">
            This user has not enabled support-access consent. A grant cannot be opened until the account owner enables{' '}
            <strong className="text-ink">Allow read-only support access</strong> in their Settings → Support &amp; privacy section. Do not ask
            the user for their password — they can grant consent themselves at any time.
          </div>
        )}

        {consentEnabled && activeGrants.length === 0 && (
          <div className="rounded-xl border border-dashed border-line bg-panel p-4 text-xs leading-relaxed text-muted">
            No active support grant. Opening a grant notifies the user by email and in-app notification, records the reason in the audit log,
            limits access to read-only for up to 60 minutes, and can be revoked by the user or by you at any time.
          </div>
        )}

        {activeGrants.length > 0 && (
          <div className="space-y-2.5">
            {activeGrants.map((g) => (
              <div
                key={g.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-panel px-4 py-3"
              >
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-semibold text-ink">{g.admin_name || 'Platform administrator'}</span>
                    <Badge tone="outline" dot={false}>
                      Read-only
                    </Badge>
                  </div>
                  <div className="mt-1 text-xs leading-relaxed text-muted">{g.reason || 'No reason recorded'}</div>
                  <div className="mt-1 text-[11px] text-faint">
                    Granted {formatDateTime(g.created_at)} · Expires {formatDateTime(g.expires_at)}
                  </div>
                </div>
                <Button size="sm" variant="secondary" onClick={() => setRevokeTarget(g)} disabled={acting !== null}>
                  Revoke grant
                </Button>
              </div>
            ))}
            <p className="text-[11px] leading-relaxed text-faint">
              An active grant already exists for this user. Revoke it before opening a new one — only one read-only support grant can be active
              at a time.
            </p>
          </div>
        )}

        <div className="mt-4 grid gap-2 border-t border-line pt-4 text-[11px] leading-relaxed text-faint sm:grid-cols-3">
          <div>
            <strong className="text-muted">Read-only:</strong> support access never allows editing, deleting or exporting the user&apos;s
            financial records.
          </div>
          <div>
            <strong className="text-muted">Audited:</strong> every grant, revocation and workspace view is written to the platform audit log.
          </div>
          <div>
            <strong className="text-muted">Consent-first:</strong> the user can withdraw consent at any time, which immediately invalidates
            access.
          </div>
        </div>
      </Card>

      {/* Simple action confirmation */}
      <ConfirmDialog
        open={confirmAction !== null}
        title={confirmAction ? SIMPLE_ACTIONS[confirmAction].title : ''}
        message={confirmAction ? SIMPLE_ACTIONS[confirmAction].message(user.full_name, user.email) : ''}
        confirmLabel={confirmAction ? SIMPLE_ACTIONS[confirmAction].confirmLabel : 'Confirm'}
        tone={confirmAction === 'deactivate' ? 'danger' : 'primary'}
        loading={acting !== null && acting === confirmAction}
        onConfirm={() => void runSimpleAction()}
        onCancel={() => {
          if (acting === null) setConfirmAction(null)
        }}
      />

      {/* Suspend modal */}
      <Modal
        open={suspendOpen}
        onClose={() => {
          if (acting === null) setSuspendOpen(false)
        }}
        title={`Suspend ${user.full_name}`}
        subtitle="All active sessions will be revoked immediately. The user is notified by email and in-app."
        size="sm"
      >
        <div className="space-y-4">
          {modalError && <ErrorBanner message={modalError} />}
          <div className="rounded-lg border border-line bg-panel px-3.5 py-2.5 text-xs text-muted">
            Account: <strong className="text-ink">{user.email}</strong>
          </div>
          <Field label="Reason for suspension" required hint="Recorded in the platform audit log and shared with the user.">
            <Textarea
              value={suspendReason}
              onChange={(e) => setSuspendReason(e.target.value)}
              maxLength={500}
              placeholder="e.g. Confirmed policy violation"
              autoFocus
            />
          </Field>
          <div className="flex justify-end gap-2 border-t border-line pt-4">
            <Button variant="secondary" onClick={() => setSuspendOpen(false)} disabled={acting !== null}>
              Cancel
            </Button>
            <Button variant="danger" onClick={() => void submitSuspend()} loading={acting === 'suspend'}>
              Suspend account
            </Button>
          </div>
        </div>
      </Modal>

      {/* Delete modal */}
      <Modal
        open={deleteOpen}
        onClose={() => {
          if (acting === null) setDeleteOpen(false)
        }}
        title={`Permanently delete ${user.full_name}`}
        subtitle="This cannot be undone. All workspace data, sessions, backups and notifications owned by this account are erased."
        size="sm"
      >
        <div className="space-y-4">
          {modalError && <ErrorBanner message={modalError} />}
          <div className="rounded-xl border border-line bg-panel px-3.5 py-3 text-xs leading-relaxed text-muted">
            <strong className="text-ink">Warning:</strong> this permanently erases the account and every household record owned by it. The
            action is written to the audit log and cannot be reversed.
          </div>
          <Field label="Type the user's email to confirm" required hint={user.email}>
            <Input
              value={deleteEmail}
              onChange={(e) => setDeleteEmail(e.target.value)}
              autoComplete="off"
              placeholder={user.email}
              aria-label="Confirm user email"
            />
          </Field>
          <Field label="Reason (optional)" hint="Stored in the platform audit log.">
            <Textarea value={deleteReason} onChange={(e) => setDeleteReason(e.target.value)} maxLength={500} />
          </Field>
          <div className="flex justify-end gap-2 border-t border-line pt-4">
            <Button variant="secondary" onClick={() => setDeleteOpen(false)} disabled={acting !== null}>
              Cancel
            </Button>
            <Button variant="danger" onClick={() => void submitDelete()} loading={acting === 'delete'} disabled={!deleteEmailMatches}>
              Delete permanently
            </Button>
          </div>
        </div>
      </Modal>

      {/* Grant support access modal */}
      <Modal
        open={grantOpen}
        onClose={() => {
          if (acting === null) setGrantOpen(false)
        }}
        title="Grant read-only support access"
        subtitle={`${user.full_name} · ${user.email}`}
        size="md"
      >
        <form onSubmit={submitGrant} className="space-y-4" noValidate>
          {modalError && <ErrorBanner message={modalError} />}
          <div className="rounded-xl border border-line bg-panel px-3.5 py-3 text-xs leading-relaxed text-muted">
            The account owner has enabled consent for read-only support access. The user will be notified with your reason and the expiry
            time, and every view is written to the audit log. Access is read-only and cannot modify or export financial records.
          </div>
          <Field label="Reason for access" required hint="Minimum 10 characters. Shared with the user and recorded in the audit log.">
            <Textarea
              value={grantReason}
              onChange={(e) => setGrantReason(e.target.value)}
              maxLength={500}
              placeholder="e.g. Investigating a reported report-total issue at the user's request (ticket #1234)"
              autoFocus
            />
          </Field>
          <Field label="Access duration" required hint="Access expires automatically after this time. Maximum 60 minutes.">
            <Select value={grantDuration} onChange={(e) => setGrantDuration(e.target.value)}>
              <option value="15">15 minutes</option>
              <option value="30">30 minutes</option>
              <option value="45">45 minutes</option>
              <option value="60">60 minutes</option>
            </Select>
          </Field>
          <div className="flex justify-end gap-2 border-t border-line pt-4">
            <Button type="button" variant="secondary" onClick={() => setGrantOpen(false)} disabled={acting !== null}>
              Cancel
            </Button>
            <Button type="submit" loading={acting === 'grant'}>
              Grant read-only access
            </Button>
          </div>
        </form>
      </Modal>

      <ConfirmDialog
        open={revokeTarget !== null}
        title="Revoke support access?"
        message={
          revokeTarget ? (
            <>
              Revoke the read-only support grant for <strong className="text-ink">{user.full_name}</strong>? Access ends immediately and the
              revocation is recorded in the audit log.
            </>
          ) : (
            ''
          )
        }
        confirmLabel="Revoke grant"
        loading={acting === 'revoke'}
        onConfirm={() => void confirmRevoke()}
        onCancel={() => {
          if (acting === null) setRevokeTarget(null)
        }}
      />
    </div>
  )
}
