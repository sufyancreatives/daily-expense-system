import { useCallback, useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Ban, KeyRound, RefreshCw, RotateCcw, SlidersHorizontal, Trash2, UserCheck, UserX, Users, X } from 'lucide-react'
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
  Input,
  Modal,
  PageHeader,
  Pagination,
  SearchInput,
  Select,
  Textarea,
} from '../../components/ui'

interface UserRow {
  id: number
  full_name: string
  email: string
  email_verified: boolean
  is_active: boolean
  account_status: string
  last_login_at: string | null
  is_locked: boolean
  created_at: string
}

type SimpleAction = 'activate' | 'deactivate' | 'reactivate' | 'reset-access'

const SIMPLE_ACTIONS: Record<SimpleAction, { title: string; message: (u: UserRow) => string; confirmLabel: string; done: string }> = {
  activate: {
    title: 'Activate account',
    message: (u) =>
      `Activate ${u.full_name} (${u.email})? They will be able to sign in immediately, and any email-verification requirement will be marked as satisfied.`,
    confirmLabel: 'Activate account',
    done: 'Account activated.',
  },
  deactivate: {
    title: 'Deactivate account',
    message: (u) =>
      `Deactivate ${u.full_name} (${u.email})? All of their active sessions will be signed out immediately. Their household data is kept intact and they can be reactivated later.`,
    confirmLabel: 'Deactivate account',
    done: 'Account deactivated and all sessions were signed out.',
  },
  reactivate: {
    title: 'Reactivate account',
    message: (u) =>
      `Reactivate ${u.full_name} (${u.email})? If they have not verified their email yet, the account will return to pending until they verify.`,
    confirmLabel: 'Reactivate account',
    done: 'Account reactivated.',
  },
  'reset-access': {
    title: 'Reset access',
    message: (u) =>
      `Sign out all sessions for ${u.full_name} (${u.email}), clear any lockout, and email them a single-use password-reset link?`,
    confirmLabel: 'Send reset link',
    done: 'Password reset link sent and all sessions were signed out.',
  },
}

const STATUS_LABELS: Record<string, string> = {
  active: 'Active',
  inactive: 'Inactive',
  suspended: 'Suspended',
  pending: 'Pending verification',
}

function statusLabel(status: string): string {
  return STATUS_LABELS[status] || status.replace('_', ' ')
}

function statusBadgeTone(status: string): 'solid' | 'outline' | 'gray' {
  if (status === 'active') return 'solid'
  if (status === 'pending' || status === 'suspended') return 'outline'
  return 'gray'
}

const PAGE_SIZE = 10
const VALID_STATUSES = ['active', 'inactive', 'suspended', 'pending']

export default function AdminUsersPage() {
  const navigate = useNavigate()
  const { toast } = useToast()
  const [searchParams] = useSearchParams()

  const initialStatus = searchParams.get('status') || ''
  const initialSearch = searchParams.get('search') || ''

  const [users, setUsers] = useState<UserRow[]>([])
  const [total, setTotal] = useState(0)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)

  const [searchInput, setSearchInput] = useState(initialSearch)
  const [search, setSearch] = useState(initialSearch)
  const [statusFilter, setStatusFilter] = useState(VALID_STATUSES.includes(initialStatus) ? initialStatus : '')
  const [verifiedFilter, setVerifiedFilter] = useState('')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [page, setPage] = useState(1)

  const [acting, setActing] = useState(false)
  const [simpleAction, setSimpleAction] = useState<{ type: SimpleAction; user: UserRow } | null>(null)
  const [suspendUser, setSuspendUser] = useState<UserRow | null>(null)
  const [suspendReason, setSuspendReason] = useState('')
  const [deleteUser, setDeleteUser] = useState<UserRow | null>(null)
  const [deleteEmail, setDeleteEmail] = useState('')
  const [deleteReason, setDeleteReason] = useState('')
  const [modalError, setModalError] = useState('')
  const [filtersOpen, setFiltersOpen] = useState(false)

  // Debounce the search box so the API is not hit on every keystroke.
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setSearch(searchInput.trim())
      setPage(1)
    }, 350)
    return () => window.clearTimeout(timer)
  }, [searchInput])

  useEffect(() => {
    setPage(1)
  }, [statusFilter, verifiedFilter, dateFrom, dateTo])

  const load = useCallback(
    async (quiet = false) => {
      if (quiet) setRefreshing(true)
      else setLoading(true)
      const qs = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) })
      if (search) qs.set('search', search)
      if (statusFilter) qs.set('status', statusFilter)
      if (verifiedFilter) qs.set('verified', verifiedFilter)
      if (dateFrom) qs.set('date_from', dateFrom)
      if (dateTo) qs.set('date_to', dateTo)
      try {
        const data = await api<{ items: UserRow[]; total: number; page: number; pages: number }>(
          `/admin/users?${qs.toString()}`,
          { admin: true },
        )
        setUsers(data.items || [])
        setTotal(data.total || 0)
        if (data.pages && page > data.pages) {
          setPage(data.pages)
        }
        setError('')
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Could not load users.')
      } finally {
        setLoading(false)
        setRefreshing(false)
      }
    },
    [page, search, statusFilter, verifiedFilter, dateFrom, dateTo],
  )

  useEffect(() => {
    void load()
  }, [load])

  const filtersActive = Boolean(search || statusFilter || verifiedFilter || dateFrom || dateTo)

  const clearFilters = () => {
    setSearchInput('')
    setSearch('')
    setStatusFilter('')
    setVerifiedFilter('')
    setDateFrom('')
    setDateTo('')
    setPage(1)
  }

  const runSimpleAction = async () => {
    if (!simpleAction) return
    const { type, user } = simpleAction
    setActing(true)
    setError('')
    try {
      const res = await api<{ message?: string }>(`/admin/users/${user.id}/${type}`, { admin: true, method: 'POST' })
      const message = res?.message || SIMPLE_ACTIONS[type].done
      setSimpleAction(null)
      toast({ title: SIMPLE_ACTIONS[type].done, description: message, tone: 'success' })
      await load(true)
    } catch (err) {
      const message = err instanceof Error ? err.message : `Could not ${type.replace('-', ' ')} user.`
      setSimpleAction(null)
      setError(message)
      toast({ title: 'Action failed', description: message, tone: 'error' })
    } finally {
      setActing(false)
    }
  }

  const openSuspend = (u: UserRow) => {
    setSuspendUser(u)
    setSuspendReason('')
    setModalError('')
  }

  const submitSuspend = async () => {
    if (!suspendUser) return
    if (suspendReason.trim().length < 3) {
      setModalError('Please provide a reason for suspending this account (at least 3 characters).')
      return
    }
    setActing(true)
    setModalError('')
    try {
      const res = await api<{ message?: string }>(`/admin/users/${suspendUser.id}/suspend`, {
        admin: true,
        method: 'POST',
        body: { reason: suspendReason.trim() },
      })
      const message = res?.message || 'User suspended and active sessions revoked.'
      setSuspendUser(null)
      setSuspendReason('')
      toast({ title: 'Account suspended', description: message, tone: 'success' })
      await load(true)
    } catch (err) {
      setModalError(err instanceof Error ? err.message : 'Could not suspend user.')
    } finally {
      setActing(false)
    }
  }

  const openDelete = (u: UserRow) => {
    setDeleteUser(u)
    setDeleteEmail('')
    setDeleteReason('')
    setModalError('')
  }

  const deleteEmailMatches = Boolean(
    deleteUser && deleteEmail.trim().toLowerCase() === deleteUser.email.trim().toLowerCase(),
  )

  const submitDelete = async () => {
    if (!deleteUser) return
    if (!deleteEmailMatches) {
      setModalError('Type the user’s exact email address to confirm permanent deletion.')
      return
    }
    setActing(true)
    setModalError('')
    try {
      const res = await api<{ message?: string }>(`/admin/users/${deleteUser.id}`, {
        admin: true,
        method: 'DELETE',
        body: { confirm_email: deleteEmail.trim(), reason: deleteReason.trim() || undefined },
      })
      const message = res?.message || 'User permanently deleted.'
      const name = deleteUser.full_name
      setDeleteUser(null)
      setDeleteEmail('')
      setDeleteReason('')
      toast({ title: 'Account permanently deleted', description: `${name} · ${message}`, tone: 'success' })
      await load(true)
    } catch (err) {
      setModalError(err instanceof Error ? err.message : 'Could not delete user.')
    } finally {
      setActing(false)
    }
  }

  return (
    <div>
      <PageHeader
        eyebrow="User management"
        title="Users"
        subtitle={`${total} registered account${total === 1 ? '' : 's'} matching your filters. Account-level information only — private household financial records are never shown here.`}
        actions={
          <>
            <Button variant="secondary" onClick={() => void load(true)} loading={refreshing}>
              {!refreshing && <RefreshCw className="h-4 w-4" />} Refresh
            </Button>
          </>
        }
      />

      {error && (
        <div className="mb-5">
          <ErrorBanner message={error} onRetry={() => void load()} />
        </div>
      )}

      <Card padded={false}>
        <div className="space-y-3 border-b border-line px-4 py-4 sm:px-5">
          <div className="flex flex-wrap items-center gap-2.5">
            <SearchInput
              value={searchInput}
              onChange={setSearchInput}
              placeholder="Search name or email…"
              className="w-full sm:w-72"
            />
            <Button
              type="button"
              size="sm"
              variant="secondary"
              className="w-full sm:w-auto md:hidden"
              onClick={() => setFiltersOpen((v) => !v)}
              aria-expanded={filtersOpen}
              aria-controls="admin-user-advanced-filters"
            >
              <SlidersHorizontal className="h-3.5 w-3.5" /> Filters{filtersActive ? ' (active)' : ''}
            </Button>
            <div
              id="admin-user-advanced-filters"
              className={`w-full flex-col gap-2.5 sm:flex-row sm:flex-wrap sm:items-center md:flex md:w-auto md:flex-row ${
                filtersOpen ? 'flex' : 'hidden'
              }`}
            >
              <Select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                aria-label="Filter by account status"
                className="h-10 w-full text-xs sm:w-auto sm:min-w-[160px]"
              >
                <option value="">All statuses</option>
                <option value="active">Active</option>
                <option value="inactive">Inactive</option>
                <option value="suspended">Suspended</option>
                <option value="pending">Pending verification</option>
              </Select>
              <Select
                value={verifiedFilter}
                onChange={(e) => setVerifiedFilter(e.target.value)}
                aria-label="Filter by email verification"
                className="h-10 w-full text-xs sm:w-auto sm:min-w-[150px]"
              >
                <option value="">All verification</option>
                <option value="true">Verified only</option>
                <option value="false">Unverified only</option>
              </Select>
              {filtersActive && (
                <Button size="sm" variant="ghost" onClick={clearFilters} className="w-full sm:w-auto">
                  <X className="h-3.5 w-3.5" /> Clear filters
                </Button>
              )}
            </div>
            <div className="ml-auto text-xs text-muted">{refreshing ? 'Refreshing…' : `${users.length} shown on this page`}</div>
          </div>
          <div
            className={`w-full flex-col gap-2.5 sm:flex-row sm:flex-wrap sm:items-center md:flex ${
              filtersOpen ? 'flex' : 'hidden'
            }`}
          >
            <span className="text-[11px] font-semibold tracking-wide text-faint uppercase">Joined between</span>
            <Input
              type="date"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
              aria-label="Joined from date"
              className="h-11 w-full text-xs sm:w-auto sm:min-w-[150px]"
            />
            <span className="hidden text-xs text-faint sm:inline">and</span>
            <Input
              type="date"
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
              aria-label="Joined to date"
              className="h-11 w-full text-xs sm:w-auto sm:min-w-[150px]"
            />
            {dateFrom && dateTo && dateFrom > dateTo && (
              <span className="text-[11px] font-medium text-ink">Start date is after end date — no results will match.</span>
            )}
          </div>
        </div>

        {loading ? (
          <div className="space-y-2 p-5" role="status" aria-label="Loading users">
            {Array.from({ length: 6 }).map((_, i) => (
              <div key={i} className="flex items-center gap-4">
                <div className="hf-skeleton h-9 w-9 rounded-full" />
                <div className="hf-skeleton h-4 flex-1 rounded" />
                <div className="hf-skeleton h-4 w-24 rounded" />
                <div className="hf-skeleton h-8 w-28 rounded-lg" />
              </div>
            ))}
          </div>
        ) : users.length === 0 ? (
          <EmptyState
            icon={<Users className="h-5 w-5" />}
            title={filtersActive ? 'No users match these filters' : 'No registered users yet'}
            message={
              filtersActive
                ? 'Try a different name, email, status, verification or date range.'
                : 'New registrations will appear here as people create HomeFlow accounts.'
            }
            action={
              filtersActive ? (
                <Button variant="secondary" onClick={clearFilters}>
                  Clear all filters
                </Button>
              ) : undefined
            }
          />
        ) : (
          <>
            <div className="divide-y divide-line md:hidden">
              {users.map((u) => {
                const deletable = u.account_status === 'inactive' || u.account_status === 'suspended'
                return (
                  <article key={u.id} className="min-w-0 p-4">
                    <div className="flex items-start gap-3">
                      <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-line bg-panel text-[11px] font-bold text-ink">
                        {initials(u.full_name)}
                      </span>
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <h3 className="min-w-0 font-semibold break-words text-ink">{u.full_name}</h3>
                          {u.is_locked && (
                            <Badge tone="gray" dot={false}>
                              Locked
                            </Badge>
                          )}
                        </div>
                        <p className="mt-0.5 text-[11px] break-all text-muted">{u.email}</p>
                        <div className="mt-2 flex flex-wrap gap-1.5">
                          <Badge tone={statusBadgeTone(u.account_status)} dot={false}>
                            {statusLabel(u.account_status)}
                          </Badge>
                          {u.email_verified ? (
                            <Badge tone="outline" dot={false}>
                              Verified
                            </Badge>
                          ) : (
                            <Badge tone="gray" dot={false}>
                              Unverified
                            </Badge>
                          )}
                        </div>
                      </div>
                    </div>
                    <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-[11px]">
                      <div className="min-w-0">
                        <dt className="text-muted">Joined</dt>
                        <dd className="mt-0.5 break-words text-ink">{formatDate(u.created_at)}</dd>
                      </div>
                      <div className="min-w-0">
                        <dt className="text-muted">Last sign-in</dt>
                        <dd className="mt-0.5 break-words text-ink">{u.last_login_at ? formatDateTime(u.last_login_at) : 'Never'}</dd>
                      </div>
                    </dl>
                    <div className="mt-3 flex flex-wrap items-center justify-end gap-2 border-t border-line pt-3">
                      <Button size="sm" variant="secondary" onClick={() => navigate(`/admin/users/${u.id}`)}>
                        View
                      </Button>
                      {u.account_status === 'active' && (
                        <>
                          <Button
                            size="sm"
                            variant="secondary"
                            onClick={() => setSimpleAction({ type: 'deactivate', user: u })}
                            disabled={acting}
                          >
                            <UserX className="h-3.5 w-3.5" /> Deactivate
                          </Button>
                          <Button size="sm" variant="secondary" onClick={() => openSuspend(u)} disabled={acting}>
                            <Ban className="h-3.5 w-3.5" /> Suspend
                          </Button>
                        </>
                      )}
                      {u.account_status === 'pending' && (
                        <Button
                          size="sm"
                          variant="secondary"
                          onClick={() => setSimpleAction({ type: 'activate', user: u })}
                          disabled={acting}
                        >
                          <UserCheck className="h-3.5 w-3.5" /> Activate
                        </Button>
                      )}
                      {(u.account_status === 'inactive' || u.account_status === 'suspended') && (
                        <Button
                          size="sm"
                          variant="secondary"
                          onClick={() => setSimpleAction({ type: 'reactivate', user: u })}
                          disabled={acting}
                        >
                          <RotateCcw className="h-3.5 w-3.5" /> Reactivate
                        </Button>
                      )}
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => setSimpleAction({ type: 'reset-access', user: u })}
                        disabled={acting}
                        title="Sign out all sessions, clear lockout and send a password reset link"
                      >
                        <KeyRound className="h-3.5 w-3.5" /> Reset access
                      </Button>
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => openDelete(u)}
                        disabled={acting || !deletable}
                        title={
                          deletable
                            ? 'Permanently delete this account and all of its workspace data'
                            : 'Deactivate or suspend the account before deleting it'
                        }
                        aria-label={`Delete ${u.full_name}`}
                      >
                        <Trash2 className="h-3.5 w-3.5" /> Delete
                      </Button>
                    </div>
                  </article>
                )
              })}
            </div>
            <div className="table-scroll hidden md:block">
              <table className="table-base min-w-[960px]">
                <thead>
                  <tr>
                    <th>User</th>
                    <th>Status</th>
                    <th>Verified</th>
                    <th>Last sign-in</th>
                    <th>Joined</th>
                    <th className="text-right">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {users.map((u) => {
                    const deletable = u.account_status === 'inactive' || u.account_status === 'suspended'
                    return (
                      <tr key={u.id}>
                        <td>
                          <div className="flex items-center gap-3">
                            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-line bg-panel text-[11px] font-bold text-ink">
                              {initials(u.full_name)}
                            </span>
                            <div className="min-w-0">
                              <div className="flex items-center gap-1.5">
                                <span className="max-w-[200px] truncate text-sm font-semibold text-ink">{u.full_name}</span>
                                {u.is_locked && (
                                  <Badge tone="gray" dot={false}>
                                    Locked
                                  </Badge>
                                )}
                              </div>
                              <div className="max-w-[240px] truncate text-[11px] text-muted">{u.email}</div>
                            </div>
                          </div>
                        </td>
                        <td>
                          <Badge tone={statusBadgeTone(u.account_status)} dot={false}>
                            {statusLabel(u.account_status)}
                          </Badge>
                        </td>
                        <td>
                          {u.email_verified ? (
                            <Badge tone="outline" dot={false}>
                              Verified
                            </Badge>
                          ) : (
                            <Badge tone="gray" dot={false}>
                              Unverified
                            </Badge>
                          )}
                        </td>
                        <td className="text-xs whitespace-nowrap text-muted">
                          {u.last_login_at ? formatDateTime(u.last_login_at) : 'Never'}
                        </td>
                        <td className="text-xs whitespace-nowrap text-muted">{formatDate(u.created_at)}</td>
                        <td>
                          <div className="flex flex-wrap items-center justify-end gap-1.5">
                            <Button size="sm" variant="secondary" onClick={() => navigate(`/admin/users/${u.id}`)}>
                              View
                            </Button>
                            {u.account_status === 'active' && (
                              <>
                                <Button
                                  size="sm"
                                  variant="secondary"
                                  onClick={() => setSimpleAction({ type: 'deactivate', user: u })}
                                  disabled={acting}
                                >
                                  <UserX className="h-3.5 w-3.5" /> Deactivate
                                </Button>
                                <Button size="sm" variant="secondary" onClick={() => openSuspend(u)} disabled={acting}>
                                  <Ban className="h-3.5 w-3.5" /> Suspend
                                </Button>
                              </>
                            )}
                            {u.account_status === 'pending' && (
                              <Button
                                size="sm"
                                variant="secondary"
                                onClick={() => setSimpleAction({ type: 'activate', user: u })}
                                disabled={acting}
                              >
                                <UserCheck className="h-3.5 w-3.5" /> Activate
                              </Button>
                            )}
                            {(u.account_status === 'inactive' || u.account_status === 'suspended') && (
                              <Button
                                size="sm"
                                variant="secondary"
                                onClick={() => setSimpleAction({ type: 'reactivate', user: u })}
                                disabled={acting}
                              >
                                <RotateCcw className="h-3.5 w-3.5" /> Reactivate
                              </Button>
                            )}
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() => setSimpleAction({ type: 'reset-access', user: u })}
                              disabled={acting}
                              title="Sign out all sessions, clear lockout and send a password reset link"
                            >
                              <KeyRound className="h-3.5 w-3.5" /> Reset access
                            </Button>
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() => openDelete(u)}
                              disabled={acting || !deletable}
                              title={
                                deletable
                                  ? 'Permanently delete this account and all of its workspace data'
                                  : 'Deactivate or suspend the account before deleting it'
                              }
                              aria-label={`Delete ${u.full_name}`}
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </Button>
                          </div>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
            <Pagination page={page} pageSize={PAGE_SIZE} total={total} onChange={setPage} />
          </>
        )}
      </Card>

      <p className="mt-4 text-[11px] leading-relaxed text-faint">
        Administrative actions are recorded in the platform audit log. Deleting an account is permanent and only available after the account
        has been deactivated or suspended. Passwords, raw tokens and private financial records are never visible to administrators.
      </p>

      <ConfirmDialog
        open={simpleAction != null}
        title={simpleAction ? SIMPLE_ACTIONS[simpleAction.type].title : ''}
        message={simpleAction ? SIMPLE_ACTIONS[simpleAction.type].message(simpleAction.user) : ''}
        confirmLabel={simpleAction ? SIMPLE_ACTIONS[simpleAction.type].confirmLabel : 'Confirm'}
        tone={simpleAction?.type === 'deactivate' ? 'danger' : 'primary'}
        loading={acting}
        onConfirm={() => void runSimpleAction()}
        onCancel={() => {
          if (!acting) setSimpleAction(null)
        }}
      />

      <Modal
        open={suspendUser !== null}
        onClose={() => {
          if (!acting) setSuspendUser(null)
        }}
        title={`Suspend ${suspendUser?.full_name || 'user'}`}
        subtitle="All active sessions will be revoked immediately. The user is notified by email and in-app."
        size="sm"
      >
        <div className="space-y-4">
          {modalError && <ErrorBanner message={modalError} />}
          <div className="rounded-lg border border-line bg-panel px-3.5 py-2.5 text-xs text-muted">
            Account: <strong className="text-ink">{suspendUser?.email}</strong>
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
            <Button variant="secondary" onClick={() => setSuspendUser(null)} disabled={acting}>
              Cancel
            </Button>
            <Button variant="danger" onClick={() => void submitSuspend()} loading={acting}>
              Suspend account
            </Button>
          </div>
        </div>
      </Modal>

      <Modal
        open={deleteUser !== null}
        onClose={() => {
          if (!acting) setDeleteUser(null)
        }}
        title={`Permanently delete ${deleteUser?.full_name || 'user'}`}
        subtitle="This cannot be undone. All of this user's workspace data, sessions, backups and notifications are erased."
        size="sm"
      >
        <div className="space-y-4">
          {modalError && <ErrorBanner message={modalError} />}
          <div className="rounded-xl border border-line bg-panel px-3.5 py-3 text-xs leading-relaxed text-muted">
            <strong className="text-ink">Warning:</strong> this permanently erases the account and all household records owned by it. The action
            is written to the audit log and cannot be reversed.
          </div>
          <Field label="Type the user's email to confirm" required hint={deleteUser?.email}>
            <Input
              value={deleteEmail}
              onChange={(e) => setDeleteEmail(e.target.value)}
              autoComplete="off"
              placeholder={deleteUser?.email}
              aria-label="Confirm user email"
            />
          </Field>
          <Field label="Reason (optional)" hint="Stored in the platform audit log.">
            <Textarea value={deleteReason} onChange={(e) => setDeleteReason(e.target.value)} maxLength={500} />
          </Field>
          <div className="flex justify-end gap-2 border-t border-line pt-4">
            <Button variant="secondary" onClick={() => setDeleteUser(null)} disabled={acting}>
              Cancel
            </Button>
            <Button variant="danger" onClick={() => void submitDelete()} loading={acting} disabled={!deleteEmailMatches}>
              Delete permanently
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  )
}
