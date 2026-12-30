import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Activity, ArrowRight, CalendarDays, Search, UserPlus, Users } from 'lucide-react'
import { api } from '../../api'
import { AdminDailyBarChart, ChartCard, RegistrationGrowthChart } from '../../components/charts'
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  Input,
  PageHeader,
  PageSkeleton,
  SearchInput,
  SummaryTile,
} from '../../components/ui'
import { formatDateTime } from '../../utils/format'

interface ActivityUserRow {
  id: number
  full_name: string
  email: string
  email_verified: boolean
  account_status: string
  last_login_at: string | null
  created_at: string
}

interface AdminDashboardData {
  cards: {
    total_users: number
    active_users: number
    inactive_users: number
    suspended_users: number
    pending_users: number
    verified_users: number
    unverified_users: number
    new_this_month: number
    new_today: number
  }
  recent_registrations: ActivityUserRow[]
  charts: {
    monthly_active_users: Array<{ month: string; label: string; count: number }>
    daily_registrations: Array<{ date: string; label: string; count: number }>
  }
}

export default function AdminActivityPage() {
  const navigate = useNavigate()
  const [data, setData] = useState<AdminDashboardData | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [reloadKey, setReloadKey] = useState(0)

  const [query, setQuery] = useState('')
  const [searching, setSearching] = useState(false)
  const [results, setResults] = useState<ActivityUserRow[] | null>(null)
  const [searchError, setSearchError] = useState('')

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError('')
    api<AdminDashboardData>('/admin/dashboard', { admin: true })
      .then((d) => {
        if (!cancelled) {
          setData(d)
          setLoading(false)
        }
      })
      .catch((err) => {
        if (cancelled) return
        setError(err instanceof Error ? err.message : 'Could not load user activity.')
        setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [reloadKey])

  const runSearch = useCallback(async () => {
    const q = query.trim()
    if (!q) {
      setResults(null)
      setSearchError('')
      return
    }
    setSearching(true)
    setSearchError('')
    try {
      const res = await api<{ items: ActivityUserRow[] }>(`/admin/users?search=${encodeURIComponent(q)}&page=1&page_size=8`, { admin: true })
      setResults(res.items || [])
    } catch (err) {
      setSearchError(err instanceof Error ? err.message : 'Could not search users.')
      setResults([])
    } finally {
      setSearching(false)
    }
  }, [query])

  const activeSeries = useMemo(
    () => (data?.charts.monthly_active_users || []).map((p) => ({ label: p.label.slice(0, 3) + ' ' + p.month.slice(2, 4), count: p.count })),
    [data],
  )
  const dailySeries = useMemo(
    () => (data?.charts.daily_registrations || []).map((p) => ({ label: p.label, count: p.count })),
    [data],
  )

  if (loading && !data) {
    return (
      <div>
        <PageHeader eyebrow="Super Admin" title="User Activity" subtitle="Registrations, active users and account activity across HomeFlow." />
        <PageSkeleton />
      </div>
    )
  }

  if (!data) {
    return (
      <div>
        <PageHeader eyebrow="Super Admin" title="User Activity" subtitle="Registrations, active users and account activity across HomeFlow." />
        <ErrorBanner message={error || 'Could not load user activity.'} onRetry={() => setReloadKey((k) => k + 1)} />
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Super Admin"
        title="User Activity"
        subtitle="Registrations, active users and per-user activity lookup. Private financial records are never shown here."
        actions={
          <Button variant="secondary" onClick={() => setReloadKey((k) => k + 1)} loading={loading}>
            Refresh
          </Button>
        }
      />

      {error && <ErrorBanner message={error} onRetry={() => setReloadKey((k) => k + 1)} />}

      <section className="grid gap-3 min-[520px]:grid-cols-2 lg:grid-cols-4">
        <SummaryTile label="New today" value={data.cards.new_today} hint="Accounts created today" icon={<UserPlus className="h-4 w-4" />} />
        <SummaryTile label="New this month" value={data.cards.new_this_month} hint="Accounts created this calendar month" icon={<CalendarDays className="h-4 w-4" />} />
        <SummaryTile label="Active accounts" value={data.cards.active_users} hint={`of ${data.cards.total_users} registered users`} icon={<Users className="h-4 w-4" />} />
        <SummaryTile label="Locked / pending" value={data.cards.pending_users} hint="Pending verification accounts" icon={<Activity className="h-4 w-4" />} />
      </section>

      <section className="grid gap-4 xl:grid-cols-2">
        <ChartCard
          title="Monthly active users"
          subtitle="Distinct users who signed in successfully per month (last 12 months)"
          empty={activeSeries.every((p) => p.count === 0)}
          emptyText="No successful user sign-ins recorded yet."
          minHeight={300}
        >
          <RegistrationGrowthChart data={activeSeries} height={250} />
        </ChartCard>
        <ChartCard
          title="Daily registrations"
          subtitle="New user accounts created over the last 14 days"
          empty={dailySeries.every((p) => p.count === 0)}
          emptyText="No new registrations in the last 14 days."
          minHeight={300}
        >
          <AdminDailyBarChart data={dailySeries} height={250} />
        </ChartCard>
      </section>

      <Card title="Find a user's activity" subtitle="Search by name or email to open an account's activity log and session summary.">
        <form
          onSubmit={(e) => {
            e.preventDefault()
            void runSearch()
          }}
          className="flex flex-col gap-2 sm:flex-row"
        >
          <SearchInput value={query} onChange={setQuery} placeholder="Search users by name or email…" className="flex-1" />
          <Button type="submit" loading={searching} className="sm:w-auto">
            <Search className="h-4 w-4" /> Search
          </Button>
        </form>
        {searchError && (
          <div className="mt-3">
            <ErrorBanner message={searchError} />
          </div>
        )}
        {results !== null && (
          <div className="mt-4 overflow-hidden rounded-lg border border-line">
            {results.length === 0 ? (
              <EmptyState title="No matching users" message="Try a different name or email address." className="py-8" />
            ) : (
              <>
                <div className="divide-y divide-line md:hidden">
                  {results.map((u) => (
                    <article key={u.id} className="min-w-0 p-4">
                      <div className="flex items-start justify-between gap-3">
                        <div className="min-w-0 flex-1">
                          <h3 className="font-semibold break-words text-ink">{u.full_name}</h3>
                          <p className="mt-0.5 text-[11px] break-all text-muted">{u.email}</p>
                        </div>
                        <Badge tone={u.account_status === 'active' ? 'solid' : 'gray'}>
                          {u.account_status.charAt(0).toUpperCase() + u.account_status.slice(1)}
                        </Badge>
                      </div>
                      <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-muted">
                        <Badge tone={u.email_verified ? 'outline' : 'gray'} dot={false}>
                          {u.email_verified ? 'Verified' : 'Unverified'}
                        </Badge>
                        <span>Last login: {u.last_login_at ? formatDateTime(u.last_login_at) : 'Never'}</span>
                      </div>
                      <div className="mt-3 flex justify-end border-t border-line pt-3">
                        <Button size="sm" variant="secondary" onClick={() => navigate(`/admin/users/${u.id}`)}>
                          View activity <ArrowRight className="h-3.5 w-3.5" />
                        </Button>
                      </div>
                    </article>
                  ))}
                </div>
                <div className="table-scroll hidden md:block">
                  <table className="table-base min-w-[760px]">
                    <thead>
                      <tr>
                        <th>User</th>
                        <th>Status</th>
                        <th>Verified</th>
                        <th>Last login</th>
                        <th className="text-right">Activity</th>
                      </tr>
                    </thead>
                    <tbody>
                      {results.map((u) => (
                        <tr key={u.id}>
                          <td>
                            <div className="break-words font-semibold text-ink">{u.full_name}</div>
                            <div className="break-all text-xs text-muted">{u.email}</div>
                          </td>
                          <td>
                            <Badge tone={u.account_status === 'active' ? 'solid' : 'gray'}>
                              {u.account_status.charAt(0).toUpperCase() + u.account_status.slice(1)}
                            </Badge>
                          </td>
                          <td>
                            <Badge tone={u.email_verified ? 'outline' : 'gray'}>{u.email_verified ? 'Verified' : 'Unverified'}</Badge>
                          </td>
                          <td className="text-xs text-muted">{u.last_login_at ? formatDateTime(u.last_login_at) : 'Never'}</td>
                          <td className="text-right">
                            <Button size="sm" variant="secondary" onClick={() => navigate(`/admin/users/${u.id}`)}>
                              View activity <ArrowRight className="h-3.5 w-3.5" />
                            </Button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
          </div>
        )}
      </Card>

      <Card title="Recent registrations" subtitle="Latest accounts created across the platform" padded={false}>
        {data.recent_registrations.length === 0 ? (
          <EmptyState title="No registered users yet" className="py-10" />
        ) : (
          <>
            <div className="table-scroll hidden md:block">
              <table className="table-base min-w-[880px]">
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>User</th>
                    <th>Registered</th>
                    <th>Status</th>
                    <th>Verified</th>
                    <th>Last login</th>
                    <th className="text-right">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {data.recent_registrations.map((u) => (
                    <tr key={u.id}>
                      <td className="text-xs text-muted tabular-nums">#{u.id}</td>
                      <td>
                        <div className="font-semibold text-ink">{u.full_name}</div>
                        <div className="text-xs text-muted">{u.email}</div>
                      </td>
                      <td className="text-xs text-muted">{formatDateTime(u.created_at)}</td>
                      <td>
                        <Badge tone={u.account_status === 'active' ? 'solid' : 'gray'}>
                          {u.account_status.charAt(0).toUpperCase() + u.account_status.slice(1)}
                        </Badge>
                      </td>
                      <td>
                        <Badge tone={u.email_verified ? 'outline' : 'gray'}>{u.email_verified ? 'Verified' : 'Unverified'}</Badge>
                      </td>
                      <td className="text-xs text-muted">{u.last_login_at ? formatDateTime(u.last_login_at) : 'Never'}</td>
                      <td className="text-right">
                        <Button size="sm" variant="secondary" onClick={() => navigate(`/admin/users/${u.id}`)}>
                          View activity
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="divide-y divide-line md:hidden">
              {data.recent_registrations.map((u) => (
                <article key={u.id} className="min-w-0 p-4">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0 flex-1">
                      <h3 className="font-semibold break-words text-ink">{u.full_name}</h3>
                      <p className="mt-0.5 text-[11px] break-all text-muted">{u.email}</p>
                    </div>
                    <Badge tone={u.account_status === 'active' ? 'solid' : 'gray'}>
                      {u.account_status.charAt(0).toUpperCase() + u.account_status.slice(1)}
                    </Badge>
                  </div>
                  <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-muted">
                    <Badge tone={u.email_verified ? 'outline' : 'gray'} dot={false}>
                      {u.email_verified ? 'Verified' : 'Unverified'}
                    </Badge>
                    <span>Registered {formatDateTime(u.created_at)}</span>
                    <span>Last login: {u.last_login_at ? formatDateTime(u.last_login_at) : 'Never'}</span>
                  </div>
                  <div className="mt-3 flex justify-end border-t border-line pt-3">
                    <Button size="sm" variant="secondary" onClick={() => navigate(`/admin/users/${u.id}`)}>
                      View activity
                    </Button>
                  </div>
                </article>
              ))}
            </div>
          </>
        )}
      </Card>

      <Card padded={false}>
        <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
          <div>
            <div className="text-sm font-bold text-ink">Need a full platform log?</div>
            <div className="text-xs text-muted">Audit logs capture every administrator action, including support access.</div>
          </div>
          <Button variant="secondary" onClick={() => navigate('/admin/audit-logs')}>
            Open audit logs <ArrowRight className="h-4 w-4" />
          </Button>
        </div>
      </Card>
    </div>
  )
}
