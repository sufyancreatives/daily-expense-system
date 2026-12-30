import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Activity,
  ArrowRight,
  BadgeCheck,
  Ban,
  RefreshCw,
  ShieldAlert,
  UserCheck,
  UserPlus,
  UserX,
  Users,
} from 'lucide-react'
import { api } from '../../api'
import { useToast } from '../../context/ToastContext'
import { formatDate, formatDateTime } from '../../utils/format'
import {
  AdminDailyBarChart,
  CHART_PALETTE,
  ChartCard,
  RegistrationGrowthChart,
  StatusDonutChart,
  VerifiedGroupedBarChart,
} from '../../components/charts'
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  InfoBanner,
  PageHeader,
  PageSkeleton,
  SummaryTile,
} from '../../components/ui'

interface AdminChartRow {
  month?: string
  date?: string
  label: string
  count: number
}

interface AdminRecentUser {
  id: number
  full_name: string
  email: string
  account_status: string
  email_verified: boolean
  created_at: string
  last_login_at?: string | null
}

interface AdminDashboard {
  generated_at: string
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
  recent_registrations: AdminRecentUser[]
  charts: {
    registration_growth: AdminChartRow[]
    monthly_active_users: AdminChartRow[]
    daily_registrations: AdminChartRow[]
    status_breakdown: Array<{ status: string; label: string; count: number }>
    verification_breakdown: Array<{ status: string; label: string; count: number }>
  }
  totals: Record<string, number>
}

function statusTone(status: string): 'solid' | 'outline' | 'gray' {
  if (status === 'active') return 'solid'
  if (status === 'suspended') return 'outline'
  return 'gray'
}

function statusLabel(status: string): string {
  if (status === 'active') return 'Active'
  if (status === 'inactive') return 'Inactive'
  if (status === 'suspended') return 'Suspended'
  if (status === 'pending') return 'Pending verification'
  return status
}

export default function AdminDashboardPage() {
  const navigate = useNavigate()
  const { toast } = useToast()
  const [data, setData] = useState<AdminDashboard | null>(null)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState('')

  const load = useCallback(async (quiet = false) => {
    if (quiet) setRefreshing(true)
    else setLoading(true)
    try {
      const d = await api<AdminDashboard>('/admin/dashboard', { admin: true })
      setData(d)
      setError('')
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Could not load the admin dashboard.'
      setError(message)
      if (quiet) toast({ title: 'Refresh failed', description: message, tone: 'error' })
    } finally {
      setLoading(false)
      setRefreshing(false)
    }
  }, [toast])

  useEffect(() => {
    void load()
  }, [load])

  const statusDonut = useMemo(() => {
    if (!data) return []
    const active = data.cards.active_users
    const inactive = data.cards.inactive_users
    const entries = [
      { name: 'Active', value: active },
      { name: 'Inactive', value: inactive },
    ].filter((e) => e.value > 0)
    return entries.map((e, i) => ({ ...e, color: CHART_PALETTE[i % CHART_PALETTE.length] }))
  }, [data])

  const statusDonutTotal = data ? data.cards.active_users + data.cards.inactive_users : 0

  const verificationBars = useMemo(() => {
    if (!data) return []
    return [
      {
        label: 'Registered users',
        verified: data.cards.verified_users,
        unverified: data.cards.unverified_users,
      },
    ]
  }, [data])

  if (loading) {
    return (
      <div>
        <PageHeader
          eyebrow="Super Admin"
          title="Platform Overview"
          subtitle="Platform-level account statistics, growth and verification status. Household financial data is never shown here."
        />
        <PageSkeleton />
      </div>
    )
  }

  if (error && !data) {
    return (
      <div>
        <PageHeader eyebrow="Super Admin" title="Platform Overview" subtitle="Platform-level account statistics." />
        <ErrorBanner message={error} onRetry={() => void load()} />
      </div>
    )
  }

  if (!data) return null
  const c = data.cards
  const growth = data.charts.registration_growth || []
  const daily = data.charts.daily_registrations || []
  const activeSeries = data.charts.monthly_active_users || []
  const hasGrowth = growth.some((r) => Number(r.count) > 0)
  const hasDaily = daily.some((r) => Number(r.count) > 0)
  const hasVerified = c.verified_users + c.unverified_users > 0

  return (
    <div>
      <PageHeader
        eyebrow="Super Admin"
        title="Platform Overview"
        subtitle="Platform-level account statistics, growth and verification status. Household financial data is never shown here."
        actions={
          <>
            <Button variant="secondary" onClick={() => void load(true)} loading={refreshing}>
              {!refreshing && <RefreshCw className="h-4 w-4" />} Refresh
            </Button>
            <Button onClick={() => navigate('/admin/users')}>
              <Users className="h-4 w-4" /> Manage users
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
          message={
            <>
              <strong className="text-ink">Privacy by design.</strong> This panel shows account and platform statistics only. Passwords,
              raw tokens and private household financial records are never displayed. Support access to a user&apos;s workspace requires
              recorded user consent and is audit logged.
            </>
          }
        />
      </div>

      <section className="mb-5 grid gap-3 min-[520px]:grid-cols-2 lg:grid-cols-4" aria-label="Platform account summary">
        <SummaryTile
          label="Registered users"
          value={c.total_users}
          hint={`${c.new_today} new today · ${c.pending_users} pending verification`}
          icon={<Users className="h-4 w-4" />}
          onClick={() => navigate('/admin/users')}
        />
        <SummaryTile
          label="Active"
          value={c.active_users}
          hint="Accounts allowed to sign in and use HomeFlow"
          icon={<UserCheck className="h-4 w-4" />}
          onClick={() => navigate('/admin/users?status=active')}
        />
        <SummaryTile
          label="Inactive"
          value={c.inactive_users}
          hint="Deactivated accounts that cannot sign in"
          icon={<UserX className="h-4 w-4" />}
          onClick={() => navigate('/admin/users?status=inactive')}
        />
        <SummaryTile
          label="Suspended"
          value={c.suspended_users}
          hint="Accounts blocked for policy or security reasons"
          icon={<Ban className="h-4 w-4" />}
          onClick={() => navigate('/admin/users?status=suspended')}
        />
        <SummaryTile
          label="Verified"
          value={c.verified_users}
          hint="Accounts with a confirmed email address"
          icon={<BadgeCheck className="h-4 w-4" />}
          onClick={() => navigate('/admin/users?status=active')}
        />
        <SummaryTile
          label="Unverified"
          value={c.unverified_users}
          hint="Registered accounts still awaiting email confirmation"
          icon={<ShieldAlert className="h-4 w-4" />}
        />
        <SummaryTile
          label="New this month"
          value={c.new_this_month}
          hint="Registrations since the first day of this month"
          icon={<UserPlus className="h-4 w-4" />}
        />
        <SummaryTile
          label="Active this month"
          value={activeSeries.length ? activeSeries[activeSeries.length - 1].count : 0}
          hint="Distinct users with a successful sign-in this month"
          icon={<Activity className="h-4 w-4" />}
          onClick={() => navigate('/admin/activity')}
        />
      </section>

      {/* Four required charts */}
      <section className="mb-5 grid gap-5 xl:grid-cols-2" aria-label="Platform charts">
        <ChartCard
          title="Registration growth"
          subtitle="New user registrations by month over the last 12 months"
          empty={!hasGrowth}
          emptyText="No registrations have been recorded in the last 12 months yet."
        >
          <RegistrationGrowthChart data={growth.map((r) => ({ label: r.label, count: Number(r.count) }))} />
        </ChartCard>

        <ChartCard
          title="Active vs inactive users"
          subtitle="Current account status split. Suspended and pending accounts are listed beneath the chart."
          empty={statusDonut.length === 0}
          emptyText="No active or inactive user accounts yet."
        >
          <StatusDonutChart data={statusDonut} total={statusDonutTotal} />
          <div className="mt-4 flex flex-wrap justify-center gap-2 border-t border-line pt-3 text-[11px] text-muted">
            <span className="rounded-md border border-line bg-panel px-2 py-1">
              Suspended <strong className="text-ink tabular-nums">{c.suspended_users}</strong>
            </span>
            <span className="rounded-md border border-line bg-panel px-2 py-1">
              Pending verification <strong className="text-ink tabular-nums">{c.pending_users}</strong>
            </span>
            <span className="rounded-md border border-line bg-panel px-2 py-1">
              Total registered <strong className="text-ink tabular-nums">{c.total_users}</strong>
            </span>
          </div>
        </ChartCard>

        <ChartCard
          title="Daily registrations"
          subtitle="New registrations per day over the last 14 days"
          empty={!hasDaily}
          emptyText="No registrations in the last 14 days."
        >
          <AdminDailyBarChart data={daily.map((r) => ({ label: r.label, count: Number(r.count) }))} />
        </ChartCard>

        <ChartCard
          title="Verified vs unverified"
          subtitle="Email verification status across all registered accounts"
          empty={!hasVerified}
          emptyText="No registered accounts to compare yet."
        >
          <VerifiedGroupedBarChart data={verificationBars} />
          <div className="mt-3 grid grid-cols-2 gap-3 border-t border-line pt-3 text-center text-xs">
            <div className="rounded-lg border border-line bg-panel px-3 py-2">
              <div className="text-[10px] font-semibold tracking-wide text-faint uppercase">Verified</div>
              <div className="mt-0.5 text-base font-bold text-ink tabular-nums">{c.verified_users}</div>
            </div>
            <div className="rounded-lg border border-line bg-panel px-3 py-2">
              <div className="text-[10px] font-semibold tracking-wide text-faint uppercase">Unverified</div>
              <div className="mt-0.5 text-base font-bold text-ink tabular-nums">{c.unverified_users}</div>
            </div>
          </div>
        </ChartCard>
      </section>

      <Card
        padded={false}
        title="Recent registrations"
        subtitle={`Latest ${data.recent_registrations?.length || 0} accounts · generated ${formatDateTime(data.generated_at)}`}
        action={
          <Button size="sm" variant="secondary" onClick={() => navigate('/admin/users')}>
            View all users <ArrowRight className="h-3.5 w-3.5" />
          </Button>
        }
      >
        {!data.recent_registrations || data.recent_registrations.length === 0 ? (
          <EmptyState
            icon={<Users className="h-5 w-5" />}
            title="No registrations yet"
            message="New user registrations will appear here as they happen."
            className="py-8"
          />
        ) : (
          <>
            <div className="divide-y divide-line md:hidden">
              {data.recent_registrations.map((u) => (
                <article key={u.id} className="min-w-0 p-4">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0 flex-1">
                      <h3 className="font-semibold break-words text-ink">{u.full_name}</h3>
                      <p className="mt-0.5 text-[11px] break-all text-muted">{u.email}</p>
                    </div>
                    <Button size="sm" variant="secondary" onClick={() => navigate(`/admin/users/${u.id}`)}>
                      View
                    </Button>
                  </div>
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    <Badge tone={statusTone(u.account_status)} dot={false}>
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
                  <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-[11px]">
                    <div className="min-w-0">
                      <dt className="text-muted">Registered</dt>
                      <dd className="mt-0.5 break-words text-ink">{formatDate(u.created_at)}</dd>
                    </div>
                    <div className="min-w-0">
                      <dt className="text-muted">Last sign-in</dt>
                      <dd className="mt-0.5 break-words text-ink">{u.last_login_at ? formatDateTime(u.last_login_at) : 'Never'}</dd>
                    </div>
                  </dl>
                </article>
              ))}
            </div>
            <div className="table-scroll hidden md:block">
              <table className="table-base min-w-[840px]">
                <thead>
                  <tr>
                    <th>User</th>
                    <th>Status</th>
                    <th>Email verification</th>
                    <th>Registered</th>
                    <th>Last sign-in</th>
                    <th className="text-right">Action</th>
                  </tr>
                </thead>
              <tbody>
                {data.recent_registrations.map((u) => (
                  <tr key={u.id}>
                    <td>
                      <div className="max-w-[260px] truncate font-semibold text-ink">{u.full_name}</div>
                      <div className="max-w-[260px] truncate text-[11px] text-muted">{u.email}</div>
                    </td>
                    <td>
                      <Badge tone={statusTone(u.account_status)} dot={false}>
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
                    <td className="text-xs whitespace-nowrap text-muted">{formatDate(u.created_at)}</td>
                    <td className="text-xs whitespace-nowrap text-muted">
                      {u.last_login_at ? formatDateTime(u.last_login_at) : 'Never'}
                    </td>
                    <td className="text-right">
                      <Button size="sm" variant="secondary" onClick={() => navigate(`/admin/users/${u.id}`)}>
                        View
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
    </div>
  )
}
