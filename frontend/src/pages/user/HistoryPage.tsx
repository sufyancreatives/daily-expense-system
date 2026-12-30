import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  ArrowDownLeft,
  ArrowLeftRight,
  ArrowUpRight,
  CalendarRange,
  Download,
  Eye,
  FileSpreadsheet,
  FileText,
  LayoutGrid,
  List,
  Scale,
  Wallet,
} from 'lucide-react'
import { api, apiDownload, saveBlob } from '../../api'
import { useToast } from '../../context/ToastContext'
import { currentMonth, currentYear, money, toNumber } from '../../utils/format'
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  PageHeader,
  PageSkeleton,
  Segmented,
  Select,
  SummaryTile,
} from '../../components/ui'

interface MonthRow {
  month: string
  month_label: string
  total_income: string
  total_expenses: string
  remaining_balance: string
  net_cash_flow: string
  regular_income?: string
  extra_income?: string
  lent_money?: string
  fixed_expenses_paid?: string
  fixed_expenses_billed?: string
  unpaid_fixed_bills?: string
  daily_expenses?: string
  borrowed_money?: string
  borrowing_repayments_made?: string
  lending_receipts_received?: string
  available_balance: string | null
  opening_balance_configured: boolean
  closing_cash_balance?: string
  borrowed_total_outstanding?: string
  lent_total_outstanding?: string
}

const remainingOf = (m: MonthRow) => toNumber(m.remaining_balance ?? toNumber(m.total_income) - toNumber(m.total_expenses))

const COMPARE_METRICS: Array<{
  key: string
  label: string
  hint?: string
  get: (m: MonthRow) => number
}> = [
  { key: 'income', label: 'Total income', hint: 'Regular + extra + lent', get: (m) => toNumber(m.total_income) },
  { key: 'expenses', label: 'Total expenses', hint: 'Daily + fixed monthly bills + borrowed', get: (m) => toNumber(m.total_expenses) },
  { key: 'remaining', label: 'Remaining balance', hint: 'Total income - total expenses', get: remainingOf },
  { key: 'lent', label: 'Lent money', hint: 'Included in total income; returns are separate', get: (m) => toNumber(m.lent_money) },
  { key: 'borrowed', label: 'Borrowed money', hint: 'Included in total expenses; repayments are separate', get: (m) => toNumber(m.borrowed_money) },
  { key: 'fixed', label: 'Fixed expenses (monthly bills)', get: (m) => toNumber(m.fixed_expenses_billed ?? m.fixed_expenses_paid) },
  { key: 'daily', label: 'Daily / extra expenses', get: (m) => toNumber(m.daily_expenses) },
  { key: 'repaid', label: 'Borrowed repaid (separate)', get: (m) => toNumber(m.borrowing_repayments_made) },
  { key: 'receipts', label: 'Lending returns (separate)', get: (m) => toNumber(m.lending_receipts_received) },
  {
    key: 'balance',
    label: 'Available / closing balance',
    hint: 'Opening balance + cumulative remaining balance',
    get: (m) => (m.available_balance != null ? toNumber(m.available_balance) : toNumber(m.closing_cash_balance)),
  },
  { key: 'borrowed_outstanding', label: 'Borrowed outstanding', get: (m) => toNumber(m.borrowed_total_outstanding) },
  { key: 'lent_outstanding', label: 'Lent outstanding', get: (m) => toNumber(m.lent_total_outstanding) },
]

function csvCell(value: string | number): string {
  const s = String(value)
  return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
}

export default function HistoryPage() {
  const navigate = useNavigate()
  const { toast } = useToast()
  const [year, setYear] = useState(currentYear())
  const [items, setItems] = useState<MonthRow[]>([])
  const [years, setYears] = useState<number[]>([currentYear()])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [view, setView] = useState<'cards' | 'table'>('cards')
  const [selected, setSelected] = useState<string[]>([])
  const [exporting, setExporting] = useState<'pdf' | 'xlsx' | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const data = await api<{ items: MonthRow[]; total: number; years: number[] }>(`/history/months?year=${year}`)
      setItems(data.items || [])
      setYears(data.years && data.years.length ? data.years : [year])
      setError('')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load monthly history.')
    } finally {
      setLoading(false)
    }
  }, [year])

  useEffect(() => {
    void load()
  }, [load])

  const totals = useMemo(() => {
    const sum = (get: (m: MonthRow) => number) => items.reduce((acc, m) => acc + get(m), 0)
    const latest = [...items].sort((a, b) => a.month.localeCompare(b.month)).pop()
    return {
      income: sum((m) => toNumber(m.total_income)),
      expenses: sum((m) => toNumber(m.total_expenses)),
      remaining: sum((m) => remainingOf(m)),
      lent: sum((m) => toNumber(m.lent_money)),
      borrowed: sum((m) => toNumber(m.borrowed_money)),
      fixedBilled: sum((m) => toNumber(m.fixed_expenses_billed ?? m.fixed_expenses_paid)),
      fixedPaid: sum((m) => toNumber(m.fixed_expenses_paid)),
      daily: sum((m) => toNumber(m.daily_expenses)),
      repaid: sum((m) => toNumber(m.borrowing_repayments_made)),
      receipts: sum((m) => toNumber(m.lending_receipts_received)),
      borrowedOutstanding: toNumber(latest?.borrowed_total_outstanding),
      lentOutstanding: toNumber(latest?.lent_total_outstanding),
      latestBalance: latest ? (latest.available_balance != null ? toNumber(latest.available_balance) : toNumber(latest.closing_cash_balance)) : 0,
      latestHasAvailable: latest?.available_balance != null,
      openingConfigured: Boolean(latest?.opening_balance_configured),
    }
  }, [items])

  const comparePair = useMemo(() => {
    if (selected.length !== 2) return null
    const pair = selected
      .map((m) => items.find((i) => i.month === m))
      .filter((x): x is MonthRow => Boolean(x))
      .sort((a, b) => a.month.localeCompare(b.month))
    return pair.length === 2 ? ([pair[0], pair[1]] as const) : null
  }, [selected, items])

  const toggleCompare = (month: string) => {
    setSelected((prev) => {
      if (prev.includes(month)) return prev.filter((m) => m !== month)
      if (prev.length >= 2) {
        toast({
          title: 'Compare up to two months',
          description: 'Remove one selected month before choosing another.',
          tone: 'info',
        })
        return prev
      }
      return [...prev, month]
    })
  }

  const exportReport = async (fmt: 'pdf' | 'xlsx') => {
    setExporting(fmt)
    try {
      const qs = new URLSearchParams({ format: fmt, scope: 'annual', year: String(year) })
      const { blob, filename } = await apiDownload(`/reports/export?${qs.toString()}`)
      saveBlob(blob, filename)
      toast({ title: `${fmt === 'pdf' ? 'PDF' : 'Excel'} report downloaded`, description: `Year ${year} · ${filename}`, tone: 'success' })
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Export failed.'
      toast({ title: 'Export failed', description: message, tone: 'error' })
    } finally {
      setExporting(null)
    }
  }

  const exportCsv = () => {
    if (items.length === 0) {
      toast({ title: 'Nothing to export', description: `No monthly history for ${year} yet.`, tone: 'info' })
      return
    }
    const header = [
      'Month',
      'Regular income',
      'Extra income',
      'Lent money',
      'Total income',
      'Daily / extra expenses',
      'Fixed expenses (monthly bills)',
      'Borrowed money',
      'Total expenses',
      'Remaining balance',
      'Fixed bills paid',
      'Borrowed repaid (separate)',
      'Lent returns (separate)',
      'Available balance',
      'Closing balance',
      'Borrowed outstanding',
      'Lent outstanding',
    ]
    const rows = items.map((m) => [
      m.month,
      toNumber(m.regular_income).toFixed(2),
      toNumber(m.extra_income).toFixed(2),
      toNumber(m.lent_money).toFixed(2),
      toNumber(m.total_income).toFixed(2),
      toNumber(m.daily_expenses).toFixed(2),
      toNumber(m.fixed_expenses_billed ?? m.fixed_expenses_paid).toFixed(2),
      toNumber(m.borrowed_money).toFixed(2),
      toNumber(m.total_expenses).toFixed(2),
      remainingOf(m).toFixed(2),
      toNumber(m.fixed_expenses_paid).toFixed(2),
      toNumber(m.borrowing_repayments_made).toFixed(2),
      toNumber(m.lending_receipts_received).toFixed(2),
      m.available_balance != null ? toNumber(m.available_balance).toFixed(2) : '',
      toNumber(m.closing_cash_balance).toFixed(2),
      toNumber(m.borrowed_total_outstanding).toFixed(2),
      toNumber(m.lent_total_outstanding).toFixed(2),
    ])
    const csv = '\uFEFF' + [header, ...rows].map((r) => r.map(csvCell).join(',')).join('\r\n')
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `homeflow-history-${year}.csv`
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
    toast({ title: 'History exported', description: `${items.length} months for ${year} downloaded as CSV.`, tone: 'success' })
  }

  const yearOptions = useMemo(() => Array.from(new Set([...years, year, currentYear()])).sort((a, b) => b - a), [years, year])

  if (loading) {
    return (
      <div>
        <PageHeader eyebrow="Archive" title="Monthly History" subtitle="Every month preserved with total income, total expenses, remaining balance and outstanding balances." />
        <PageSkeleton />
      </div>
    )
  }

  return (
    <div>
      <PageHeader
        eyebrow="Archive"
        title="Monthly History"
        subtitle="Every month from your first record is preserved. Open any month, compare two months side by side, or export the year."
        actions={
          <>
            <div className="inline-flex min-h-11 max-w-full items-center gap-2 rounded-lg border border-line bg-surface px-3 shadow-card lg:h-10 lg:min-h-0">
              <CalendarRange className="h-4 w-4 text-muted" />
              <label htmlFor="history-year" className="text-xs font-medium text-muted">
                Year
              </label>
              <select
                id="history-year"
                value={year}
                onChange={(e) => {
                  setYear(Number(e.target.value))
                  setSelected([])
                }}
                className="h-8 cursor-pointer rounded-md border-0 bg-transparent text-sm font-bold text-ink outline-none"
              >
                {yearOptions.map((y) => (
                  <option key={y} value={y}>
                    {y}
                  </option>
                ))}
              </select>
            </div>
            <Button variant="secondary" onClick={() => void exportReport('pdf')} loading={exporting === 'pdf'} disabled={exporting !== null || items.length === 0}>
              {exporting !== 'pdf' && <FileText className="h-4 w-4" />} PDF
            </Button>
            <Button variant="secondary" onClick={() => void exportReport('xlsx')} loading={exporting === 'xlsx'} disabled={exporting !== null || items.length === 0}>
              {exporting !== 'xlsx' && <FileSpreadsheet className="h-4 w-4" />} Excel
            </Button>
            <Button variant="secondary" onClick={exportCsv} disabled={items.length === 0}>
              <Download className="h-4 w-4" /> CSV
            </Button>
          </>
        }
      />

      {error && (
        <div className="mb-5">
          <ErrorBanner message={error} onRetry={() => void load()} />
        </div>
      )}

      <section className="mb-5 grid gap-3 min-[520px]:grid-cols-2 lg:grid-cols-4" aria-label={`Year ${year} summary`}>
        <SummaryTile
          label={`Income in ${year}`}
          value={money(totals.income)}
          hint={`Regular + extra + lent money (${money(totals.lent)} lent)`}
          icon={<ArrowDownLeft className="h-4 w-4" />}
        />
        <SummaryTile
          label={`Expenses in ${year}`}
          value={money(totals.expenses)}
          hint={`Daily ${money(totals.daily)} + Fixed ${money(totals.fixedBilled)} + Borrowed ${money(totals.borrowed)}`}
          icon={<ArrowUpRight className="h-4 w-4" />}
        />
        <SummaryTile
          label="Remaining balance (year)"
          value={money(totals.remaining)}
          hint="Total income - total expenses across tracked months"
          icon={<Scale className="h-4 w-4" />}
        />
        <SummaryTile
          label={totals.latestHasAvailable ? 'Available balance' : 'Cumulative closing balance'}
          value={money(totals.latestBalance)}
          hint={
            totals.latestHasAvailable
              ? `Opening balance + cumulative remaining balance - Borrowed outstanding ${money(totals.borrowedOutstanding)} - Lent outstanding ${money(totals.lentOutstanding)}`
              : `Opening balance not configured - Borrowed outstanding ${money(totals.borrowedOutstanding)} - Lent outstanding ${money(totals.lentOutstanding)}`
          }
          icon={<Wallet className="h-4 w-4" />}
        />
      </section>

      {comparePair && (
        <Card
          className="mb-5"
          title="Compare months"
          subtitle={`Later month (${comparePair[1].month_label}) minus earlier month (${comparePair[0].month_label})`}
          action={
            <Button size="sm" variant="secondary" onClick={() => setSelected([])}>
              Clear comparison
            </Button>
          }
        >
          <div className="table-scroll">
            <table className="table-base min-w-[600px]">
              <thead>
                <tr>
                  <th>Metric</th>
                  <th className="text-right">{comparePair[0].month_label}</th>
                  <th className="text-right">{comparePair[1].month_label}</th>
                  <th className="text-right">Difference</th>
                </tr>
              </thead>
              <tbody>
                {COMPARE_METRICS.map((metric) => {
                  const a = metric.get(comparePair[0])
                  const b = metric.get(comparePair[1])
                  const diff = b - a
                  return (
                    <tr key={metric.key}>
                      <td>
                        <div className="font-semibold text-ink">{metric.label}</div>
                        {metric.hint && <div className="text-[11px] text-faint">{metric.hint}</div>}
                      </td>
                      <td className="text-right tabular-nums text-muted">{money(a)}</td>
                      <td className="text-right font-semibold tabular-nums text-ink">{money(b)}</td>
                      <td className="text-right font-bold tabular-nums text-ink">
                        {diff > 0 ? '+' : ''}
                        {money(diff)}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          <p className="mt-3 text-[11px] leading-relaxed text-faint">
            A positive difference means the later month was higher for that metric; negative means lower. Total income = regular income +
            extra income + lent money. Total expenses = daily / extra expenses + fixed monthly bills + borrowed money. Remaining balance =
            total income - total expenses. Net cash flow is the same as remaining balance under the updated rules. Repayments and returns are shown separately and only update outstanding balances.
          </p>
        </Card>
      )}

      {items.length === 0 ? (
        <Card>
          <EmptyState
            icon={<CalendarRange className="h-5 w-5" />}
            title={`No monthly history for ${year}`}
            message="Once you record income, expenses or udhar, each month appears here automatically with a preserved summary."
            action={
              year !== currentYear() ? (
                <Button variant="secondary" onClick={() => setYear(currentYear())}>
                  Go to {currentYear()}
                </Button>
              ) : (
                <Button onClick={() => navigate('/income')}>Add income</Button>
              )
            }
          />
        </Card>
      ) : (
        <Card
          padded={false}
          title={`Months in ${year}`}
          subtitle={`${items.length} ${items.length === 1 ? 'month' : 'months'} preserved. Select up to two months to compare them.`}
          action={
            <Segmented
              ariaLabel="History view"
              value={view}
              onChange={setView}
              size="sm"
              options={[
                {
                  value: 'cards',
                  label: (
                    <span className="inline-flex items-center gap-1.5">
                      <LayoutGrid className="h-3.5 w-3.5" /> Cards
                    </span>
                  ),
                },
                {
                  value: 'table',
                  label: (
                    <span className="inline-flex items-center gap-1.5">
                      <List className="h-3.5 w-3.5" /> Table
                    </span>
                  ),
                },
              ]}
            />
          }
        >
          {view === 'cards' ? (
            <div className="grid min-w-0 gap-4 p-4 sm:grid-cols-2 sm:p-5 xl:grid-cols-3">
              {items.map((m) => {
                const isSelected = selected.includes(m.month)
                const remaining = remainingOf(m)
                return (
                  <article
                    key={m.month}
                    className={`flex min-w-0 flex-col rounded-xl border bg-surface p-4 transition ${
                      isSelected ? 'border-brand shadow-pop' : 'border-line hover:border-brand/30 hover:shadow-card'
                    }`}
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0 flex-1">
                        <h3 className="text-sm font-bold tracking-tight text-ink">{m.month_label}</h3>
                        <div className="mt-1 flex flex-wrap items-center gap-1.5">
                          {m.month === currentMonth() && <Badge tone="solid">Current month</Badge>}
                          {toNumber(m.unpaid_fixed_bills || 0) > 0 && (
                            <Badge tone="gray" dot={false} className="whitespace-normal">
                              Unpaid fixed {money(m.unpaid_fixed_bills)}
                            </Badge>
                          )}
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => toggleCompare(m.month)}
                        aria-pressed={isSelected}
                        className={`inline-flex h-9 shrink-0 cursor-pointer items-center gap-1.5 rounded-lg border px-2.5 text-[11px] font-semibold transition ${
                          isSelected
                            ? 'border-brand bg-brand text-brand-ink'
                            : 'border-line bg-surface text-muted hover:bg-hover hover:text-ink'
                        }`}
                      >
                        <ArrowLeftRight className="h-3.5 w-3.5" /> {isSelected ? 'Selected' : 'Compare'}
                      </button>
                    </div>

                    <dl className="mt-4 space-y-2 text-xs">
                      <div className="flex items-center justify-between gap-3">
                        <dt className="text-muted">Total income</dt>
                        <dd className="font-semibold text-ink tabular-nums">{money(m.total_income)}</dd>
                      </div>
                      <div className="flex items-center justify-between gap-3">
                        <dt className="text-muted">Regular + Extra</dt>
                        <dd className="font-medium text-ink tabular-nums">
                          {money(toNumber(m.regular_income) + toNumber(m.extra_income))}
                        </dd>
                      </div>
                      <div className="flex items-center justify-between gap-3">
                        <dt className="text-muted">Lent money</dt>
                        <dd className="font-medium text-ink tabular-nums">{money(m.lent_money)}</dd>
                      </div>
                      <div className="flex items-center justify-between gap-3 border-t border-line pt-2">
                        <dt className="text-muted">Total expenses</dt>
                        <dd className="font-semibold text-ink tabular-nums">{money(m.total_expenses)}</dd>
                      </div>
                      <div className="flex items-center justify-between gap-3">
                        <dt className="text-muted">Daily + Fixed</dt>
                        <dd className="font-medium text-ink tabular-nums">
                          {money(toNumber(m.daily_expenses) + toNumber(m.fixed_expenses_billed ?? m.fixed_expenses_paid))}
                        </dd>
                      </div>
                      <div className="flex items-center justify-between gap-3">
                        <dt className="text-muted">Fixed expenses (bills)</dt>
                        <dd className="font-medium text-ink tabular-nums">{money(m.fixed_expenses_billed ?? m.fixed_expenses_paid)}</dd>
                      </div>
                      <div className="flex items-center justify-between gap-3">
                        <dt className="text-muted">Borrowed money</dt>
                        <dd className="font-medium text-ink tabular-nums">{money(m.borrowed_money)}</dd>
                      </div>
                      <div className="flex items-center justify-between gap-3 border-t border-line pt-2">
                        <dt className="font-semibold text-ink">Remaining balance</dt>
                        <dd className="font-bold text-ink tabular-nums">{money(remaining)}</dd>
                      </div>
                      <div className="flex items-center justify-between gap-3">
                        <dt className="text-muted">Borrowed repaid (separate)</dt>
                        <dd className="font-medium text-muted tabular-nums">{money(m.borrowing_repayments_made)}</dd>
                      </div>
                      <div className="flex items-center justify-between gap-3">
                        <dt className="text-muted">Lent returns (separate)</dt>
                        <dd className="font-medium text-muted tabular-nums">{money(m.lending_receipts_received)}</dd>
                      </div>
                      <div className="flex items-center justify-between gap-3 border-t border-line pt-2">
                        <dt className="text-muted">Borrowed outstanding</dt>
                        <dd className="font-semibold text-ink tabular-nums">{money(m.borrowed_total_outstanding)}</dd>
                      </div>
                      <div className="flex items-center justify-between gap-3">
                        <dt className="text-muted">Lent outstanding</dt>
                        <dd className="font-semibold text-ink tabular-nums">{money(m.lent_total_outstanding)}</dd>
                      </div>
                      <div className="flex items-center justify-between gap-3 border-t border-line pt-2">
                        <dt className="text-muted">{m.available_balance != null ? 'Available balance' : 'Cumulative closing balance'}</dt>
                        <dd className="font-semibold text-ink tabular-nums">
                          {m.available_balance != null ? money(m.available_balance) : money(m.closing_cash_balance)}
                        </dd>
                      </div>
                    </dl>

                    <div className="mt-4 border-t border-line pt-3">
                      <Button size="sm" className="w-full" onClick={() => navigate(`/reports?month=${m.month}`)}>
                        <Eye className="h-3.5 w-3.5" /> Open full report
                      </Button>
                    </div>
                  </article>
                )
              })}
            </div>
          ) : (
            <div className="table-scroll">
              <table className="table-base min-w-[1280px]">
                <thead>
                  <tr>
                    <th>Compare</th>
                    <th>Month</th>
                    <th className="text-right">Income</th>
                    <th className="text-right">Lent money</th>
                    <th className="text-right">Fixed bills</th>
                    <th className="text-right">Daily</th>
                    <th className="text-right">Borrowed money</th>
                    <th className="text-right">Expenses</th>
                    <th className="text-right">Remaining</th>
                    <th className="text-right">Borrowed outstanding</th>
                    <th className="text-right">Lent outstanding</th>
                    <th className="text-right">Available / closing</th>
                    <th className="text-right">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((m) => {
                    const isSelected = selected.includes(m.month)
                    const remaining = remainingOf(m)
                    return (
                      <tr key={m.month} className={isSelected ? 'bg-panel' : undefined}>
                        <td>
                          <button
                            type="button"
                            onClick={() => toggleCompare(m.month)}
                            aria-pressed={isSelected}
                            aria-label={`${isSelected ? 'Remove' : 'Select'} ${m.month_label} for comparison`}
                            className={`inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-lg border transition ${
                              isSelected
                                ? 'border-brand bg-brand text-brand-ink'
                                : 'border-line bg-surface text-muted hover:bg-hover hover:text-ink'
                            }`}
                          >
                            <ArrowLeftRight className="h-3.5 w-3.5" />
                          </button>
                        </td>
                        <td className="whitespace-nowrap">
                          <div className="font-semibold text-ink">{m.month_label}</div>
                          {m.month === currentMonth() && (
                            <span className="text-[10px] font-semibold tracking-wide text-faint uppercase">Current month</span>
                          )}
                        </td>
                        <td className="text-right tabular-nums">{money(m.total_income)}</td>
                        <td className="text-right tabular-nums">{money(m.lent_money)}</td>
                        <td className="text-right tabular-nums">{money(m.fixed_expenses_billed ?? m.fixed_expenses_paid)}</td>
                        <td className="text-right tabular-nums">{money(m.daily_expenses)}</td>
                        <td className="text-right tabular-nums">{money(m.borrowed_money)}</td>
                        <td className="text-right font-medium tabular-nums">{money(m.total_expenses)}</td>
                        <td className="text-right font-semibold tabular-nums">{money(remaining)}</td>
                        <td className="text-right tabular-nums">{money(m.borrowed_total_outstanding)}</td>
                        <td className="text-right tabular-nums">{money(m.lent_total_outstanding)}</td>
                        <td className="text-right tabular-nums">
                          {m.available_balance != null ? money(m.available_balance) : money(m.closing_cash_balance)}
                        </td>
                        <td className="text-right">
                          <Button size="sm" variant="secondary" onClick={() => navigate(`/reports?month=${m.month}`)}>
                            <Eye className="h-3.5 w-3.5" /> Open
                          </Button>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}
    </div>
  )
}
