import { useCallback, useEffect, useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Clock,
  Eye,
  LockKeyhole,
  Plus,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  SlidersHorizontal,
  Users,
  X,
} from 'lucide-react'
import { api } from '../../api'
import { useToast } from '../../context/ToastContext'
import { currentMonth, formatDateTime, money, monthLabel, toNumber } from '../../utils/format'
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
  Pagination,
  SearchInput,
  Select,
  SummaryTile,
  Textarea,
} from '../../components/ui'

interface Grant {
  id: number
  user_id: number
  user_email: string
  user_name: string
  admin_id: number
  admin_name: string
  reason: string
  expires_at: string | null
  revoked_at: string | null
  access_count: number
  last_accessed_at: string | null
  created_at: string
  is_active: boolean
  state: string
  revoked_by?: string | null
}

interface UserOption {
  id: number
  full_name: string
  email: string
  account_status?: string
}

type Json = Record<string, any>

const PAGE_SIZE = 20

function grantStateTone(state: string): 'solid' | 'outline' | 'gray' {
  if (state === 'active') return 'solid'
  if (state === 'expired') return 'outline'
  return 'gray'
}

function grantStateLabel(state: string): string {
  if (!state) return 'Unknown'
  return state.charAt(0).toUpperCase() + state.slice(1)
}

export default function AdminSupportAccessPage() {
  const navigate = useNavigate()
  const { toast } = useToast()

  const [activeOnly, setActiveOnly] = useState(true)
  const [grants, setGrants] = useState<Grant[]>([])
  const [total, setTotal] = useState(0)
  const [activeCount, setActiveCount] = useState(0)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState('')
  const [search, setSearch] = useState('')
  const [filtersOpen, setFiltersOpen] = useState(false)

  const [users, setUsers] = useState<UserOption[]>([])
  const [usersTotal, setUsersTotal] = useState(0)
  const [usersError, setUsersError] = useState('')

  const [createOpen, setCreateOpen] = useState(false)
  const [form, setForm] = useState({ user_id: '', reason: '', duration_minutes: '30' })
  const [formError, setFormError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const [revokeTarget, setRevokeTarget] = useState<Grant | null>(null)
  const [revoking, setRevoking] = useState(false)

  const [workspaceGrant, setWorkspaceGrant] = useState<Grant | null>(null)
  const [workspaceMonth, setWorkspaceMonth] = useState(currentMonth())
  const [workspace, setWorkspace] = useState<Json | null>(null)
  const [workspaceLoading, setWorkspaceLoading] = useState(false)
  const [workspaceError, setWorkspaceError] = useState('')

  useEffect(() => {
    setPage(1)
  }, [activeOnly])

  const load = useCallback(
    async (quiet = false) => {
      if (quiet) setRefreshing(true)
      else setLoading(true)
      const qs = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) })
      if (activeOnly) qs.set('active_only', 'true')
      try {
        const data = await api<{
          items: Grant[]
          total: number
          page: number
          page_size: number
          pages: number
          active_count: number
        }>(`/admin/support-access?${qs.toString()}`, { admin: true })
        setGrants(data.items || [])
        setTotal(data.total || 0)
        setActiveCount(data.active_count || 0)
        if (data.pages && page > data.pages) setPage(data.pages)
        setError('')
      } catch (err) {
        const message = err instanceof Error ? err.message : 'Could not load support-access grants.'
        setError(message)
        if (quiet) toast({ title: 'Refresh failed', description: message, tone: 'error' })
      } finally {
        setLoading(false)
        setRefreshing(false)
      }
    },
    [activeOnly, page, toast],
  )

  useEffect(() => {
    void load()
  }, [load])

  useEffect(() => {
    api<{ items: UserOption[]; total: number }>('/admin/users?page_size=100', { admin: true })
      .then((d) => {
        setUsers(d.items || [])
        setUsersTotal(d.total || 0)
        setUsersError('')
      })
      .catch((err) => setUsersError(err instanceof Error ? err.message : 'Could not load users for the picker.'))
  }, [])

  const filteredGrants = useMemo(() => {
    const q = search.trim().toLowerCase()
    if (!q) return grants
    return grants.filter((g) =>
      `${g.user_name} ${g.user_email} ${g.admin_name} ${g.reason} ${g.state}`.toLowerCase().includes(q),
    )
  }, [grants, search])

  const accessSum = useMemo(() => grants.reduce((sum, g) => sum + Number(g.access_count || 0), 0), [grants])

  const openCreate = () => {
    setForm({ user_id: '', reason: '', duration_minutes: '30' })
    setFormError('')
    setCreateOpen(true)
  }

  const createGrant = async (e: FormEvent) => {
    e.preventDefault()
    setFormError('')
    if (!form.user_id) {
      setFormError('Select the user who needs support.')
      return
    }
    const reason = form.reason.trim()
    if (reason.length < 10) {
      setFormError('Enter a clear reason of at least 10 characters (it is recorded in the audit log and shared with the user).')
      return
    }
    const duration = Number(form.duration_minutes)
    if (!Number.isInteger(duration) || duration < 5 || duration > 60) {
      setFormError('Duration must be a whole number of minutes between 5 and 60.')
      return
    }
    setSubmitting(true)
    try {
      await api('/admin/support-access', {
        admin: true,
        method: 'POST',
        body: { user_id: Number(form.user_id), reason, duration_minutes: duration },
      })
      setCreateOpen(false)
      setForm({ user_id: '', reason: '', duration_minutes: '30' })
      toast({
        title: 'Read-only support access granted',
        description: `The user was notified. Access expires after ${duration} minutes and every view is audit logged.`,
        tone: 'success',
      })
      if (page !== 1) setPage(1)
      else await load(true)
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Could not grant support access.')
    } finally {
      setSubmitting(false)
    }
  }

  const confirmRevoke = async () => {
    if (!revokeTarget) return
    const target = revokeTarget
    setRevoking(true)
    try {
      await api(`/admin/support-access/${target.id}/revoke`, { admin: true, method: 'POST' })
      setRevokeTarget(null)
      toast({
        title: 'Support access revoked',
        description: `${target.user_name} · access ended immediately and the revocation was audit logged.`,
        tone: 'success',
      })
      await load(true)
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Could not revoke support access.'
      setRevokeTarget(null)
      setError(message)
      toast({ title: 'Could not revoke grant', description: message, tone: 'error' })
    } finally {
      setRevoking(false)
    }
  }

  const fetchWorkspace = async (grant: Grant, month: string) => {
    setWorkspaceLoading(true)
    setWorkspaceError('')
    try {
      const data = await api<Json>(
        `/admin/support-access/${grant.id}/workspace?month=${encodeURIComponent(month)}`,
        { admin: true },
      )
      setWorkspace(data)
    } catch (err) {
      setWorkspace(null)
      setWorkspaceError(err instanceof Error ? err.message : 'Could not open the read-only workspace snapshot.')
    } finally {
      setWorkspaceLoading(false)
    }
  }

  const openWorkspace = (grant: Grant) => {
    const month = currentMonth()
    setWorkspaceGrant(grant)
    setWorkspaceMonth(month)
    setWorkspace(null)
    setWorkspaceError('')
    void fetchWorkspace(grant, month)
  }

  const closeWorkspace = () => {
    setWorkspaceGrant(null)
    setWorkspace(null)
    setWorkspaceError('')
    void load(true)
  }

  const wsSummary: Json = workspace?.dashboard?.summary || {}
  const wsReport: Json = workspace?.report || {}
  const wsIncome: Json[] = wsReport.income?.items || []
  const wsFixed: Json[] = wsReport.fixed_expenses?.items || []
  const wsDaily: Json[] = wsReport.daily_expenses?.items || []

  return (
    <div>
      <PageHeader
        eyebrow="Super Admin"
        title="Support Access"
        subtitle="Exceptional, time-limited, read-only access to a user's workspace. Every grant requires the account owner's explicit consent, notifies them, and is fully recorded in the audit log."
        actions={
          <>
            <Button variant="secondary" onClick={() => void load(true)} loading={refreshing} disabled={loading}>
              {!refreshing && <RefreshCw className="h-4 w-4" />} Refresh
            </Button>
            <Button onClick={openCreate}>
              <Plus className="h-4 w-4" /> Grant access
            </Button>
          </>
        }
      />

      {error && (
        <div className="mb-5">
          <ErrorBanner message={error} onRetry={() => void load()} />
        </div>
      )}

      <div className="mb-5">
        <InfoBanner
          icon={<ShieldAlert className="h-4 w-4" />}
          message={
            <>
              <strong className="text-ink">Consent is required before access.</strong> A grant can only be opened when the user has enabled{' '}
              <em>Allow read-only support access</em> in Settings → Support &amp; privacy. Only one active grant per user is allowed, access
              is read-only, and every workspace view is logged. Never ask a user for their password.
            </>
          }
        />
      </div>

      <section className="mb-5 grid gap-3 min-[520px]:grid-cols-2 lg:grid-cols-4" aria-label="Support access summary">
        <SummaryTile
          label="Active grants"
          value={activeCount}
          hint="Unexpired grants platform-wide"
          icon={<ShieldCheck className="h-4 w-4" />}
        />
        <SummaryTile
          label={activeOnly ? 'Active grants listed' : 'Total grants listed'}
          value={total}
          hint={activeOnly ? 'Filtered to active grants only' : 'Includes expired and revoked grants'}
          icon={<Clock className="h-4 w-4" />}
        />
        <SummaryTile
          label="Workspace views (this page)"
          value={accessSum}
          hint="Read-only snapshots opened under these grants"
          icon={<Eye className="h-4 w-4" />}
        />
        <SummaryTile
          label="Registered users"
          value={usersTotal}
          hint={usersTotal > users.length ? `User picker shows the newest ${users.length}` : 'Available in the grant picker'}
          icon={<Users className="h-4 w-4" />}
        />
      </section>

      <Card padded={false}>
        <div className="flex flex-wrap items-center gap-2.5 border-b border-line px-4 py-4 sm:px-5">
          <SearchInput
            value={search}
            onChange={setSearch}
            placeholder="Filter this page by user, admin or reason…"
            className="w-full sm:w-72"
          />
          <Button
            type="button"
            size="sm"
            variant="secondary"
            className="w-full sm:w-auto md:hidden"
            onClick={() => setFiltersOpen((v) => !v)}
            aria-expanded={filtersOpen}
            aria-controls="admin-support-advanced-filters"
          >
            <SlidersHorizontal className="h-3.5 w-3.5" /> Filters{!activeOnly ? ' (all)' : ''}
          </Button>
          <div
            id="admin-support-advanced-filters"
            className={`w-full flex-col gap-2.5 sm:flex-row sm:flex-wrap sm:items-center md:flex md:w-auto md:flex-row ${
              filtersOpen ? 'flex' : 'hidden'
            }`}
          >
            <Select
              value={activeOnly ? 'active' : 'all'}
              onChange={(e) => setActiveOnly(e.target.value === 'active')}
              aria-label="Filter grants by state"
              className="h-10 w-full text-xs sm:w-auto sm:min-w-[170px]"
            >
              <option value="active">Active grants only</option>
              <option value="all">All grants (history)</option>
            </Select>
            {search && (
              <Button size="sm" variant="ghost" onClick={() => setSearch('')} className="w-full sm:w-auto">
                <X className="h-3.5 w-3.5" /> Clear search
              </Button>
            )}
          </div>
          <div className="ml-auto text-xs text-muted">
            {loading ? 'Loading…' : `${filteredGrants.length} of ${grants.length} on this page`}
          </div>
        </div>

        {loading ? (
          <div className="space-y-2 p-5" role="status" aria-label="Loading support grants">
            {Array.from({ length: 6 }).map((_, i) => (
              <div key={i} className="flex items-center gap-4">
                <div className="hf-skeleton h-4 w-40 rounded" />
                <div className="hf-skeleton h-4 flex-1 rounded" />
                <div className="hf-skeleton h-4 w-32 rounded" />
                <div className="hf-skeleton h-8 w-24 rounded-lg" />
              </div>
            ))}
          </div>
        ) : grants.length === 0 ? (
          <EmptyState
            icon={<ShieldCheck className="h-5 w-5" />}
            title={activeOnly ? 'No active support grants' : 'No support grants recorded yet'}
            message={
              activeOnly
                ? 'Support access is opened only when a consented user needs help. Grant time-limited read-only access from here or from a user’s detail page.'
                : 'Every support-access grant ever opened will be listed here with its reason, expiry and view count.'
            }
            action={
              activeOnly ? (
                <Button onClick={openCreate}>
                  <Plus className="h-4 w-4" /> Grant access
                </Button>
              ) : undefined
            }
          />
        ) : filteredGrants.length === 0 ? (
          <EmptyState
            icon={<Users className="h-5 w-5" />}
            title="No grants on this page match your filter"
            message="Your search only filters the grants loaded on this page. Clear the filter or change pages to see other grants."
            action={
              <Button variant="secondary" onClick={() => setSearch('')}>
                Clear filter
              </Button>
            }
          />
        ) : (
          <>
            <div className="divide-y divide-line md:hidden">
              {filteredGrants.map((g) => {
                const isActive = g.state === 'active'
                return (
                  <article key={g.id} className="min-w-0 p-4">
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0 flex-1">
                        <h3 className="font-semibold break-words text-ink">{g.user_name}</h3>
                        <p className="mt-0.5 text-[11px] break-all text-muted">{g.user_email}</p>
                      </div>
                      <Badge tone={grantStateTone(g.state)} dot={false}>
                        {grantStateLabel(g.state)}
                      </Badge>
                    </div>
                    <div className="mt-3 rounded-lg border border-line bg-panel p-3 text-xs">
                      <div className="text-[10px] font-semibold tracking-wide text-faint uppercase">Reason</div>
                      <p className="mt-1 break-words text-ink">{g.reason}</p>
                    </div>
                    <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-[11px]">
                      <div className="min-w-0">
                        <dt className="text-muted">Granted by</dt>
                        <dd className="mt-0.5 break-words text-ink">{g.admin_name}</dd>
                      </div>
                      <div className="min-w-0">
                        <dt className="text-muted">Views</dt>
                        <dd className="mt-0.5 text-ink tabular-nums">{g.access_count}</dd>
                      </div>
                      <div className="min-w-0">
                        <dt className="text-muted">Granted</dt>
                        <dd className="mt-0.5 break-words text-ink">{formatDateTime(g.created_at)}</dd>
                      </div>
                      <div className="min-w-0">
                        <dt className="text-muted">Expires</dt>
                        <dd className="mt-0.5 break-words text-ink">{g.expires_at ? formatDateTime(g.expires_at) : '—'}</dd>
                      </div>
                      {g.revoked_at && (
                        <div className="min-w-0">
                          <dt className="text-muted">Revoked</dt>
                          <dd className="mt-0.5 break-words text-ink">{formatDateTime(g.revoked_at)}</dd>
                        </div>
                      )}
                    </dl>
                    <div className="mt-3 flex flex-wrap justify-end gap-2 border-t border-line pt-3">
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => openWorkspace(g)}
                        disabled={!isActive || revoking}
                        title={isActive ? 'Open a read-only snapshot (recorded in the audit log)' : 'Only active grants can be used'}
                      >
                        <Eye className="h-3.5 w-3.5" /> View workspace
                      </Button>
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => setRevokeTarget(g)}
                        disabled={!isActive || revoking}
                        title={isActive ? 'End this grant immediately' : 'Grant is no longer active'}
                      >
                        Revoke
                      </Button>
                    </div>
                  </article>
                )
              })}
            </div>
            <div className="table-scroll hidden md:block">
              <table className="table-base min-w-[1000px]">
                <thead>
                  <tr>
                    <th>User</th>
                    <th>Granted by</th>
                    <th>Reason</th>
                    <th>Expires</th>
                    <th>State</th>
                    <th className="text-right">Views</th>
                    <th className="text-right">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredGrants.map((g) => {
                    const isActive = g.state === 'active'
                    return (
                      <tr key={g.id}>
                        <td>
                          <div className="max-w-[200px] truncate font-semibold text-ink">{g.user_name}</div>
                          <div className="max-w-[200px] truncate text-[11px] text-muted">{g.user_email}</div>
                        </td>
                        <td className="text-xs text-muted">{g.admin_name}</td>
                        <td className="max-w-[260px]">
                          <div className="truncate text-xs text-ink" title={g.reason}>
                            {g.reason}
                          </div>
                          <div className="mt-0.5 text-[11px] text-faint">Granted {formatDateTime(g.created_at)}</div>
                        </td>
                        <td className="text-xs whitespace-nowrap text-muted">
                          {g.expires_at ? formatDateTime(g.expires_at) : '—'}
                          {g.revoked_at && (
                            <div className="mt-0.5 text-[11px] text-faint">Revoked {formatDateTime(g.revoked_at)}</div>
                          )}
                        </td>
                        <td>
                          <Badge tone={grantStateTone(g.state)} dot={false}>
                            {grantStateLabel(g.state)}
                          </Badge>
                        </td>
                        <td className="text-right text-xs tabular-nums text-ink">{g.access_count}</td>
                        <td>
                          <div className="flex flex-wrap items-center justify-end gap-1.5">
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() => openWorkspace(g)}
                              disabled={!isActive || revoking}
                              title={isActive ? 'Open a read-only snapshot (recorded in the audit log)' : 'Only active grants can be used'}
                            >
                              <Eye className="h-3.5 w-3.5" /> View workspace
                            </Button>
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() => setRevokeTarget(g)}
                              disabled={!isActive || revoking}
                              title={isActive ? 'End this grant immediately' : 'Grant is no longer active'}
                            >
                              Revoke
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
        Support access is read-only, expires automatically after 5–60 minutes, can be revoked at any time by the user or an administrator, and
        works only while platform support access is enabled in Platform Settings. Only the administrator who opened a grant can use it.
      </p>

      {/* Create grant modal */}
      <Modal
        open={createOpen}
        onClose={() => {
          if (!submitting) setCreateOpen(false)
        }}
        title="Grant read-only support access"
        subtitle="The user must have explicitly enabled support-access consent in Settings before a grant can be opened."
        size="md"
      >
        <form onSubmit={createGrant} className="space-y-4" noValidate>
          {formError && <ErrorBanner message={formError} />}
          {usersError && <ErrorBanner message={usersError} />}
          <Field
            label="User"
            required
            hint={
              usersTotal > users.length
                ? `Showing the newest ${users.length} of ${usersTotal} users. For other accounts, open Users and grant from the user detail page.`
                : 'Only users who enabled support-access consent will be accepted by the server.'
            }
          >
            <Select value={form.user_id} onChange={(e) => setForm({ ...form, user_id: e.target.value })}>
              <option value="">Select a user</option>
              {users.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.full_name} &lt;{u.email}&gt;
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Reason for access" required hint="Minimum 10 characters. Shared with the user and written to the audit log.">
            <Textarea
              value={form.reason}
              onChange={(e) => setForm({ ...form, reason: e.target.value })}
              maxLength={500}
              placeholder="e.g. Investigating a reported report-total issue at the user's request (ticket #1234)"
            />
          </Field>
          <Field label="Access duration" required hint="Access expires automatically. Maximum 60 minutes.">
            <Select value={form.duration_minutes} onChange={(e) => setForm({ ...form, duration_minutes: e.target.value })}>
              <option value="15">15 minutes</option>
              <option value="30">30 minutes</option>
              <option value="45">45 minutes</option>
              <option value="60">60 minutes</option>
            </Select>
          </Field>
          <div className="rounded-xl border border-line bg-panel px-3.5 py-3 text-[11px] leading-relaxed text-muted">
            The user is notified by email (when configured) and in-app notification with your name, reason and expiry time. They can revoke
            the grant or withdraw consent at any time. Every workspace view increments the view counter and writes an audit entry.
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line pt-4">
            <Button type="button" variant="ghost" size="sm" onClick={() => setCreateOpen(false)} disabled={submitting}>
              Cancel
            </Button>
            <div className="flex items-center gap-2">
              <Button type="button" variant="secondary" onClick={() => navigate('/admin/users')} disabled={submitting}>
                Open users
              </Button>
              <Button type="submit" loading={submitting}>
                Grant read-only access
              </Button>
            </div>
          </div>
        </form>
      </Modal>

      {/* Read-only workspace snapshot modal */}
      <Modal
        open={workspaceGrant !== null}
        onClose={closeWorkspace}
        title={`Read-only workspace — ${workspaceGrant?.user_name || ''}`}
        subtitle={workspaceGrant ? `Grant #${workspaceGrant.id} · ${workspaceGrant.user_email} · opened by ${workspaceGrant.admin_name}` : undefined}
        size="2xl"
      >
        {workspaceGrant && (
          <div className="space-y-5">
            <div className="flex flex-wrap items-start justify-between gap-3 rounded-xl border border-line bg-panel px-4 py-3">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone="solid">Read-only</Badge>
                  <span className="inline-flex items-center gap-1 text-[11px] text-muted">
                    <Clock className="h-3.5 w-3.5" /> Expires {formatDateTime(workspaceGrant.expires_at)}
                  </span>
                </div>
                <p className="mt-1.5 max-w-xl text-xs leading-relaxed text-muted">
                  <strong className="text-ink">Reason:</strong> {workspaceGrant.reason}
                </p>
                <p className="mt-1 text-[11px] text-faint">
                  {workspaceGrant.admin_name} · no edits, deletions or exports are possible from this view. Every month you open or refresh is
                  recorded as a separate audited view.
                </p>
              </div>
              <div className="flex flex-wrap items-end gap-2">
                <div>
                  <label htmlFor="workspace-month" className="mb-1 block text-[10px] font-semibold tracking-wide text-faint uppercase">
                    Snapshot month
                  </label>
                  <Input
                    id="workspace-month"
                    type="month"
                    value={workspaceMonth}
                    onChange={(e) => {
                      const next = e.target.value
                      setWorkspaceMonth(next)
                      if (/^\d{4}-\d{2}$/.test(next)) void fetchWorkspace(workspaceGrant, next)
                    }}
                    className="h-9 w-[160px] text-xs"
                  />
                </div>
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => void fetchWorkspace(workspaceGrant, workspaceMonth)}
                  loading={workspaceLoading}
                  disabled={!workspaceMonth}
                >
                  {!workspaceLoading && <RefreshCw className="h-3.5 w-3.5" />} Refresh snapshot
                </Button>
              </div>
            </div>

            {workspaceLoading && !workspace ? (
              <div className="space-y-2.5" role="status" aria-label="Loading read-only workspace snapshot">
                <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                  {Array.from({ length: 4 }).map((_, i) => (
                    <div key={i} className="hf-skeleton h-24 rounded-xl" />
                  ))}
                </div>
                <div className="hf-skeleton h-44 rounded-xl" />
              </div>
            ) : workspaceError ? (
              <ErrorBanner
                message={workspaceError}
                onRetry={() => void fetchWorkspace(workspaceGrant, workspaceMonth)}
              />
            ) : workspace ? (
              <>
                <div>
                  <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                    <h3 className="text-sm font-bold text-ink">{monthLabel(workspaceMonth)} snapshot</h3>
                    <span className="text-[11px] text-muted">
                      {workspace?.settings?.household_name ? `${workspace.settings.household_name} · ` : ''}
                      {workspace?.settings?.currency || 'PKR'} · {workspace?.settings?.timezone || '—'}
                    </span>
                  </div>
                  <div className="grid gap-3 min-[520px]:grid-cols-2 lg:grid-cols-4">
                    <SummaryTile
                      label="Total income"
                      value={money(wsSummary.total_income)}
                      hint={`Regular + extra + lent money (${money(wsSummary.lent_money)})`}
                    />
                    <SummaryTile
                      label="Total expenses"
                      value={money(wsSummary.total_expenses)}
                      hint={`Daily + fixed bills (${money(wsSummary.fixed_expenses_billed)}) + borrowed money (${money(wsSummary.borrowed_money)})`}
                    />
                    <SummaryTile
                      label="Remaining balance"
                      value={money(wsSummary.remaining_balance ?? (toNumber(wsSummary.total_income) - toNumber(wsSummary.total_expenses)))}
                      hint="Total income - total expenses"
                    />
                    <SummaryTile
                      label="Available balance"
                      value={money(wsSummary.available_balance ?? wsSummary.closing_cash_balance)}
                      hint={
                        wsSummary.opening_balance_configured
                          ? 'Opening balance + cumulative remaining balance'
                          : 'Opening balance not configured - cumulative closing balance shown'
                      }
                    />
                  </div>
                  <div className="mt-3 flex flex-wrap gap-2 text-[11px] text-muted">
                    <span className="rounded-md border border-line bg-panel px-2.5 py-1">
                      Regular income <strong className="text-ink tabular-nums">{money(wsSummary.regular_income)}</strong>
                    </span>
                    <span className="rounded-md border border-line bg-panel px-2.5 py-1">
                      Extra income <strong className="text-ink tabular-nums">{money(wsSummary.extra_income)}</strong>
                    </span>
                    <span className="rounded-md border border-line bg-panel px-2.5 py-1">
                      Lent money <strong className="text-ink tabular-nums">{money(wsSummary.lent_money)}</strong>
                    </span>
                    <span className="rounded-md border border-line bg-panel px-2.5 py-1">
                      Fixed expenses (bills) <strong className="text-ink tabular-nums">{money(wsSummary.fixed_expenses_billed)}</strong>
                    </span>
                    <span className="rounded-md border border-line bg-panel px-2.5 py-1">
                      Fixed paid <strong className="text-ink tabular-nums">{money(wsSummary.fixed_expenses_paid)}</strong>
                    </span>
                    <span className="rounded-md border border-line bg-panel px-2.5 py-1">
                      Unpaid fixed bills <strong className="text-ink tabular-nums">{money(wsSummary.unpaid_fixed_bills)}</strong>
                    </span>
                    <span className="rounded-md border border-line bg-panel px-2.5 py-1">
                      Daily expenses <strong className="text-ink tabular-nums">{money(wsSummary.daily_expenses)}</strong>
                    </span>
                    <span className="rounded-md border border-line bg-panel px-2.5 py-1">
                      Borrowed money <strong className="text-ink tabular-nums">{money(wsSummary.borrowed_money)}</strong>
                    </span>
                    <span className="rounded-md border border-line bg-panel px-2.5 py-1">
                      Borrowed repaid (separate) <strong className="text-ink tabular-nums">{money(wsSummary.borrowing_repayments_made)}</strong>
                    </span>
                    <span className="rounded-md border border-line bg-panel px-2.5 py-1">
                      Lent returns (separate) <strong className="text-ink tabular-nums">{money(wsSummary.lending_receipts_received)}</strong>
                    </span>
                    <span className="rounded-md border border-line bg-panel px-2.5 py-1">
                      Borrowed outstanding <strong className="text-ink tabular-nums">{money(wsSummary.borrowed_total_outstanding)}</strong>
                    </span>
                    <span className="rounded-md border border-line bg-panel px-2.5 py-1">
                      Lent outstanding <strong className="text-ink tabular-nums">{money(wsSummary.lent_total_outstanding)}</strong>
                    </span>
                  </div>
                </div>

                <div className="grid gap-4 lg:grid-cols-3">
                  <Card title={`Income (${wsIncome.length})`} subtitle={`Regular + extra records listed - total income including lent ${money(wsSummary.total_income)}`}>
                    {wsIncome.length === 0 ? (
                      <p className="text-xs text-muted">No income recorded for this month.</p>
                    ) : (
                      <ul className="space-y-2">
                        {wsIncome.map((it) => (
                          <li key={it.id} className="flex items-start justify-between gap-3 text-xs">
                            <div className="min-w-0">
                              <div className="truncate font-medium text-ink">{it.title}</div>
                              <div className="text-[11px] text-faint">
                                {it.category_name || 'Uncategorised'} · {it.income_type === 'extra' ? 'Extra' : 'Regular'}
                              </div>
                            </div>
                            <span className="shrink-0 font-semibold text-ink tabular-nums">{money(it.amount)}</span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </Card>

                  <Card
                    title={`Fixed bills (${wsFixed.length})`}
                    subtitle={`Billed ${money(wsSummary.fixed_expenses_billed)} - Paid ${money(wsSummary.fixed_expenses_paid)} · unpaid ${money(wsSummary.unpaid_fixed_bills)}`}
                  >
                    {wsFixed.length === 0 ? (
                      <p className="text-xs text-muted">No fixed bills for this month.</p>
                    ) : (
                      <ul className="space-y-2">
                        {wsFixed.map((b) => (
                          <li key={b.id} className="flex items-start justify-between gap-3 text-xs">
                            <div className="min-w-0">
                              <div className="truncate font-medium text-ink">{b.title}</div>
                              <div className="text-[11px] text-faint">
                                {b.category_name || 'Uncategorised'} ·{' '}
                                {b.status === 'paid' ? 'Paid' : b.status === 'partially_paid' ? 'Partially paid' : 'Unpaid'}
                              </div>
                            </div>
                            <span className="shrink-0 text-right text-[11px] font-semibold whitespace-nowrap text-ink tabular-nums">
                              {money(b.paid_amount)}
                              <span className="font-normal text-faint"> / {money(b.amount)}</span>
                            </span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </Card>

                  <Card title={`Daily expenses (${wsDaily.length})`} subtitle={`Total ${money(wsReport.daily_expenses?.totals?.total ?? wsSummary.daily_expenses)}`}>
                    {wsDaily.length === 0 ? (
                      <p className="text-xs text-muted">No daily expenses recorded for this month.</p>
                    ) : (
                      <ul className="space-y-2">
                        {wsDaily.map((it) => (
                          <li key={it.id} className="flex items-start justify-between gap-3 text-xs">
                            <div className="min-w-0">
                              <div className="truncate font-medium text-ink">{it.title}</div>
                              <div className="text-[11px] text-faint">
                                {it.category_name || 'Uncategorised'} · {it.expense_date}
                              </div>
                            </div>
                            <span className="shrink-0 font-semibold text-ink tabular-nums">{money(it.amount)}</span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </Card>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line pt-4">
                  <span className="inline-flex items-center gap-1.5 text-[11px] text-faint">
                    <LockKeyhole className="h-3.5 w-3.5" /> Read-only snapshot. No changes can be made from this dialog.
                  </span>
                  <Button variant="secondary" onClick={closeWorkspace}>
                    Close snapshot
                  </Button>
                </div>
              </>
            ) : null}
          </div>
        )}
      </Modal>

      <ConfirmDialog
        open={revokeTarget !== null}
        title="Revoke support access?"
        message={
          revokeTarget ? (
            <>
              Revoke the read-only grant for <strong className="text-ink">{revokeTarget.user_name}</strong> ({revokeTarget.user_email})? Access
              ends immediately, the user is not able to be viewed under this grant, and the revocation is recorded in the audit log.
            </>
          ) : (
            ''
          )
        }
        confirmLabel="Revoke grant"
        loading={revoking}
        onConfirm={() => void confirmRevoke()}
        onCancel={() => {
          if (!revoking) setRevokeTarget(null)
        }}
      />
    </div>
  )
}
