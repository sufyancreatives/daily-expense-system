import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  Activity,
  Ban,
  BadgeCheck,
  CalendarRange,
  Download,
  FileSpreadsheet,
  FileText,
  RefreshCw,
  ShieldAlert,
  UserCheck,
  UserPlus,
  UserX,
  Users,
} from 'lucide-react'
import { api, apiDownload, saveBlob } from '../../api'
import { useToast } from '../../context/ToastContext'
import { currentYear, formatDateTime, shortMonthLabel } from '../../utils/format'
import {
  AdminDailyBarChart,
  CHART_PALETTE,
  ChartCard,
  StatusDonutChart,
  VerifiedGroupedBarChart,
} from '../../components/charts'
import {
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  InfoBanner,
  PageHeader,
  PageSkeleton,
  SummaryTile,
} from '../../components/ui'

interface MonthRow {
  month: string
  label: string
  new_users: number
  verified_users: number
  active_users: number
  suspended_accounts: number
  deleted_accounts: number
}

interface PlatformReport {
  year: number
  generated_at: string
  privacy_note: string
  summary: {
    total_users: number
    active_users: number
    inactive_users: number
    suspended_users: number
    pending_users: number
    verified_users: number
    unverified_users: number
    new_this_year: number
    new_this_month: number
    new_today: number
    suspensions_this_year: number
  }
  months: MonthRow[]
  status_breakdown: Record<string, number>
}

type ExportFormat = 'pdf' | 'xlsx' | 'csv'

const STATUS_LABELS: Record<string, string> = {
  active: 'Active',
  inactive: 'Inactive',
  suspended: 'Suspended',
  pending: 'Pending verification',
}

export default function AdminReportsPage() {
  const { toast } = useToast()
  const [year, setYear] = useState(currentYear())
  const [report, setReport] = useState<PlatformReport | null>(null)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState('')
  const [exporting, setExporting] = useState<ExportFormat | null>(null)

  const load = useCallback(
    async (quiet = false) => {
      if (quiet) setRefreshing(true)
      else setLoading(true)
      try {
        const data = await api<PlatformReport>(`/admin/reports?year=${year}`, { admin: true })
        setReport(data)
        setError('')
      } catch (err) {
        const message = err instanceof Error ? err.message : 'Could not load platform report.'
        setError(message)
        if (quiet) toast({ title: 'Refresh failed', description: message, tone: 'error' })
      } finally {
        setLoading(false)
        setRefreshing(false)
      }
    },
    [year, toast],
  )

  useEffect(() => {
    void load()
  }, [load])

  const exportReport = async (fmt: ExportFormat) => {
    setExporting(fmt)
    try {
      const { blob, filename } = await apiDownload(`/admin/reports/export?format=${fmt}&year=${year}`, true)
      saveBlob(blob, filename)
      toast({
        title: `${fmt === 'pdf' ? 'PDF' : fmt === 'xlsx' ? 'Excel workbook' : 'CSV file'} downloaded`,
        description: `Platform report for ${year} · ${filename}`,
        tone: 'success',
      })
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Export failed.'
      toast({ title: 'Export failed', description: message, tone: 'error' })
    } finally {
      setExporting(null)
    }
  }

  const yearOptions = useMemo(() => {
    const years = new Set<number>([year, currentYear()])
    for (let i = 0; i < 5; i += 1) years.add(currentYear() - i)
    return Array.from(years).sort((a, b) => b - a)
  }, [year])

  const registrationBars = useMemo(
    () =>
      (report?.months || []).map((m) => ({
        label: shortMonthLabel(m.month),
        count: Number(m.new_users || 0),
      })),
    [report],
  )

  const activeBars = useMemo(
    () =>
      (report?.months || []).map((m) => ({
        label: shortMonthLabel(m.month),
        count: Number(m.active_users || 0),
      })),
    [report],
  )

  const statusDonut = useMemo(() => {
    if (!report) return []
    return Object.entries(report.status_breakdown || {})
      .filter(([, value]) => Number(value) > 0)
      .map(([key, value], i) => ({
        name: STATUS_LABELS[key] || key,
        value: Number(value),
        color: CHART_PALETTE[i % CHART_PALETTE.length],
      }))
  }, [report])

  const statusTotal = statusDonut.reduce((sum, d) => sum + d.value, 0)

  if (loading) {
    return (
      <div>
        <PageHeader
          eyebrow="Super Admin"
          title="Platform Reports"
          subtitle="Annual platform-level user statistics and exportable summaries. Household financial data is never included."
        />
        <PageSkeleton />
      </div>
    )
  }

  if (error && !report) {
    return (
      <div>
        <PageHeader eyebrow="Super Admin" title="Platform Reports" subtitle="Annual platform-level user statistics." />
        <ErrorBanner message={error} onRetry={() => void load()} />
      </div>
    )
  }

  const s = report?.summary
  const months = report?.months || []
  const hasNew = registrationBars.some((m) => m.count > 0)
  const hasActive = activeBars.some((m) => m.count > 0)

  return (
    <div>
      <PageHeader
        eyebrow="Super Admin"
        title="Platform Reports"
        subtitle={`Annual platform-level user statistics for ${year}. Exports include user counts only — household financial records are never included.`}
        actions={
          <>
            <div className="inline-flex min-h-11 max-w-full items-center gap-2 rounded-lg border border-line bg-surface px-3 shadow-card lg:h-10 lg:min-h-0">
              <CalendarRange className="h-4 w-4 text-muted" />
              <label htmlFor="admin-report-year" className="text-xs font-medium text-muted">
                Year
              </label>
              <select
                id="admin-report-year"
                value={year}
                onChange={(e) => setYear(Number(e.target.value))}
                className="h-8 cursor-pointer rounded-md border-0 bg-transparent text-sm font-bold text-ink outline-none"
              >
                {yearOptions.map((y) => (
                  <option key={y} value={y}>
                    {y}
                  </option>
                ))}
              </select>
            </div>
            <Button variant="secondary" onClick={() => void load(true)} loading={refreshing}>
              {!refreshing && <RefreshCw className="h-4 w-4" />} Refresh
            </Button>
            <Button variant="secondary" onClick={() => void exportReport('pdf')} loading={exporting === 'pdf'} disabled={exporting !== null}>
              {exporting !== 'pdf' && <FileText className="h-4 w-4" />} PDF
            </Button>
            <Button variant="secondary" onClick={() => void exportReport('xlsx')} loading={exporting === 'xlsx'} disabled={exporting !== null}>
              {exporting !== 'xlsx' && <FileSpreadsheet className="h-4 w-4" />} Excel
            </Button>
            <Button variant="secondary" onClick={() => void exportReport('csv')} loading={exporting === 'csv'} disabled={exporting !== null}>
              {exporting !== 'csv' && <Download className="h-4 w-4" />} CSV
            </Button>
          </>
        }
      />

      {error && (
        <div className="mb-5">
          <ErrorBanner message={error} onRetry={() => void load()} />
        </div>
      )}

      {report && s && (
        <>
          <div className="mb-5">
            <InfoBanner
              message={
                <>
                  <strong className="text-ink">Privacy note.</strong> {report.privacy_note} Generated {formatDateTime(report.generated_at)}.
                </>
              }
            />
          </div>

          <section className="mb-5 grid gap-3 min-[520px]:grid-cols-2 lg:grid-cols-4" aria-label="Platform report summary">
            <SummaryTile
              label="Total registered users"
              value={s.total_users}
              hint={`${s.new_today} new today · ${s.new_this_month} new this month`}
              icon={<Users className="h-4 w-4" />}
            />
            <SummaryTile
              label="Active users"
              value={s.active_users}
              hint="Accounts currently allowed to sign in"
              icon={<UserCheck className="h-4 w-4" />}
            />
            <SummaryTile
              label="Inactive users"
              value={s.inactive_users}
              hint="Deactivated accounts"
              icon={<UserX className="h-4 w-4" />}
            />
            <SummaryTile
              label="Suspended users"
              value={s.suspended_users}
              hint={`${s.suspensions_this_year} suspension${s.suspensions_this_year === 1 ? '' : 's'} recorded in ${year}`}
              icon={<Ban className="h-4 w-4" />}
            />
            <SummaryTile
              label="Pending verification"
              value={s.pending_users}
              hint="Registered but email not yet confirmed"
              icon={<ShieldAlert className="h-4 w-4" />}
            />
            <SummaryTile
              label="Verified emails"
              value={s.verified_users}
              hint={`${s.unverified_users} unverified account${s.unverified_users === 1 ? '' : 's'}`}
              icon={<BadgeCheck className="h-4 w-4" />}
            />
            <SummaryTile
              label={`New in ${year}`}
              value={s.new_this_year}
              hint={`${s.new_this_month} registered this calendar month`}
              icon={<UserPlus className="h-4 w-4" />}
            />
            <SummaryTile
              label="Latest month active users"
              value={activeBars[year === currentYear() ? new Date().getMonth() : 11]?.count ?? 0}
              hint={`Distinct users with a successful sign-in in ${months[year === currentYear() ? new Date().getMonth() : 11]?.label || 'the latest month'}`}
              icon={<Activity className="h-4 w-4" />}
            />
          </section>

          <section className="mb-5 grid gap-5 xl:grid-cols-2" aria-label="Platform report charts">
            <ChartCard
              title={`New registrations by month — ${year}`}
              subtitle="Number of new user accounts created each month"
              empty={!hasNew}
              emptyText={`No new user registrations recorded in ${year} yet.`}
            >
              <AdminDailyBarChart data={registrationBars} />
            </ChartCard>

            <ChartCard
              title={`Monthly active users — ${year}`}
              subtitle="Distinct users with at least one successful sign-in each month"
              empty={!hasActive}
              emptyText={`No successful sign-ins recorded in ${year} yet.`}
            >
              <AdminDailyBarChart data={activeBars} />
            </ChartCard>

            <ChartCard
              title="Current account status split"
              subtitle={`Registered accounts as of ${formatDateTime(report.generated_at)}`}
              empty={statusDonut.length === 0}
              emptyText="No registered accounts to show yet."
            >
              <StatusDonutChart data={statusDonut} total={statusTotal} />
            </ChartCard>

            <ChartCard
              title="Email verification status"
              subtitle="Registered accounts with a confirmed vs unconfirmed email address"
              empty={!s || s.total_users === 0}
              emptyText="No registered accounts to compare yet."
            >
              <VerifiedGroupedBarChart
                data={[
                  {
                    label: 'All registered accounts',
                    verified: s.verified_users,
                    unverified: s.unverified_users,
                  },
                ]}
              />
              <div className="mt-3 grid grid-cols-2 gap-3 border-t border-line pt-3 text-xs">
                <div className="rounded-lg border border-line bg-panel px-3 py-2 text-center">
                  <div className="text-[10px] font-semibold tracking-wide text-faint uppercase">Verified</div>
                  <div className="mt-0.5 text-base font-bold text-ink tabular-nums">{s.verified_users}</div>
                </div>
                <div className="rounded-lg border border-line bg-panel px-3 py-2 text-center">
                  <div className="text-[10px] font-semibold tracking-wide text-faint uppercase">Unverified</div>
                  <div className="mt-0.5 text-base font-bold text-ink tabular-nums">{s.unverified_users}</div>
                </div>
              </div>
            </ChartCard>
          </section>

          <div className="mb-5 grid gap-5 xl:grid-cols-[minmax(0,1fr)_320px] min-w-0">
            <Card
              title={`Monthly activity — ${year}`}
              subtitle="Registrations, verifications, active users, suspensions and deletions per month"
              padded={false}
              className="min-w-0"
            >
              {months.length === 0 ? (
                <EmptyState
                  icon={<CalendarRange className="h-5 w-5" />}
                  title="No monthly data"
                  message={`No platform activity was recorded in ${year}.`}
                />
              ) : (
                <>
                  <div className="divide-y divide-line md:hidden">
                    {months.map((m) => (
                      <article key={m.month} className="min-w-0 p-4">
                        <div className="flex items-center justify-between gap-3">
                          <h3 className="font-semibold text-ink">{m.label}</h3>
                          <span className="text-xs text-muted tabular-nums">{m.active_users} active</span>
                        </div>
                        <dl className="mt-2.5 grid grid-cols-2 gap-x-4 gap-y-2 text-xs">
                          <div className="flex items-center justify-between gap-2">
                            <dt className="text-muted">New users</dt>
                            <dd className="font-semibold text-ink tabular-nums">{m.new_users}</dd>
                          </div>
                          <div className="flex items-center justify-between gap-2">
                            <dt className="text-muted">Verified</dt>
                            <dd className="font-semibold text-ink tabular-nums">{m.verified_users}</dd>
                          </div>
                          <div className="flex items-center justify-between gap-2">
                            <dt className="text-muted">Suspended</dt>
                            <dd className="font-semibold text-ink tabular-nums">{m.suspended_accounts}</dd>
                          </div>
                          <div className="flex items-center justify-between gap-2">
                            <dt className="text-muted">Deleted</dt>
                            <dd className="font-semibold text-ink tabular-nums">{m.deleted_accounts}</dd>
                          </div>
                        </dl>
                      </article>
                    ))}
                    <div className="bg-panel p-4">
                      <div className="flex items-center justify-between gap-3">
                        <h3 className="font-semibold text-ink">Year total</h3>
                        <span className="text-xs text-muted tabular-nums">
                          {months.reduce((a, m) => a + m.active_users, 0)} active
                        </span>
                      </div>
                      <dl className="mt-2.5 grid grid-cols-2 gap-x-4 gap-y-2 text-xs">
                        <div className="flex items-center justify-between gap-2">
                          <dt className="text-muted">New users</dt>
                          <dd className="font-bold text-ink tabular-nums">{months.reduce((a, m) => a + m.new_users, 0)}</dd>
                        </div>
                        <div className="flex items-center justify-between gap-2">
                          <dt className="text-muted">Verified</dt>
                          <dd className="font-bold text-ink tabular-nums">{months.reduce((a, m) => a + m.verified_users, 0)}</dd>
                        </div>
                        <div className="flex items-center justify-between gap-2">
                          <dt className="text-muted">Suspended</dt>
                          <dd className="font-bold text-ink tabular-nums">{months.reduce((a, m) => a + m.suspended_accounts, 0)}</dd>
                        </div>
                        <div className="flex items-center justify-between gap-2">
                          <dt className="text-muted">Deleted</dt>
                          <dd className="font-bold text-ink tabular-nums">{months.reduce((a, m) => a + m.deleted_accounts, 0)}</dd>
                        </div>
                      </dl>
                    </div>
                  </div>
                  <div className="table-scroll hidden min-w-0 md:block">
                    <table className="table-base min-w-[680px]">
                      <thead>
                        <tr>
                          <th>Month</th>
                          <th className="text-right">New users</th>
                          <th className="text-right">Verified</th>
                          <th className="text-right">Active users</th>
                          <th className="text-right">Suspended</th>
                          <th className="text-right">Deleted</th>
                        </tr>
                      </thead>
                    <tbody>
                      {months.map((m) => (
                        <tr key={m.month}>
                          <td className="font-semibold whitespace-nowrap text-ink">{m.label}</td>
                          <td className="text-right tabular-nums">{m.new_users}</td>
                          <td className="text-right tabular-nums">{m.verified_users}</td>
                          <td className="text-right tabular-nums">{m.active_users}</td>
                          <td className="text-right tabular-nums">{m.suspended_accounts}</td>
                          <td className="text-right tabular-nums">{m.deleted_accounts}</td>
                        </tr>
                      ))}
                    </tbody>
                    <tfoot>
                      <tr>
                        <td className="font-semibold text-ink">Year total</td>
                        <td className="text-right font-bold tabular-nums">{months.reduce((a, m) => a + m.new_users, 0)}</td>
                        <td className="text-right font-bold tabular-nums">{months.reduce((a, m) => a + m.verified_users, 0)}</td>
                        <td className="text-right font-bold tabular-nums">{months.reduce((a, m) => a + m.active_users, 0)}</td>
                        <td className="text-right font-bold tabular-nums">{months.reduce((a, m) => a + m.suspended_accounts, 0)}</td>
                        <td className="text-right font-bold tabular-nums">{months.reduce((a, m) => a + m.deleted_accounts, 0)}</td>
                      </tr>
                    </tfoot>
                  </table>
                  </div>
                </>
              )}
            </Card>

            <div className="space-y-5">
              <Card title="Status breakdown" subtitle="Current registered users by account status">
                <dl className="space-y-2.5 text-sm">
                  {Object.entries(report.status_breakdown || {}).map(([key, value]) => (
                    <div key={key} className="flex items-center justify-between gap-3">
                      <dt className="text-muted">{STATUS_LABELS[key] || key.replace(/_/g, ' ')}</dt>
                      <dd className="font-bold text-ink tabular-nums">{value}</dd>
                    </div>
                  ))}
                </dl>
              </Card>
              <Card title="Export this report" subtitle="User statistics only — never financial data">
                <p className="text-xs leading-relaxed text-muted">
                  Download the {year} platform report for offline review or governance records. All export downloads are generated by the
                  backend and delivered directly to your browser.
                </p>
                <div className="mt-3 flex flex-wrap gap-2">
                  <Button size="sm" variant="secondary" onClick={() => void exportReport('pdf')} loading={exporting === 'pdf'} disabled={exporting !== null}>
                    <FileText className="h-3.5 w-3.5" /> PDF
                  </Button>
                  <Button size="sm" variant="secondary" onClick={() => void exportReport('xlsx')} loading={exporting === 'xlsx'} disabled={exporting !== null}>
                    <FileSpreadsheet className="h-3.5 w-3.5" /> Excel
                  </Button>
                  <Button size="sm" variant="secondary" onClick={() => void exportReport('csv')} loading={exporting === 'csv'} disabled={exporting !== null}>
                    <Download className="h-3.5 w-3.5" /> CSV
                  </Button>
                </div>
              </Card>
            </div>
          </div>
        </>
      )}
    </div>
  )
}
