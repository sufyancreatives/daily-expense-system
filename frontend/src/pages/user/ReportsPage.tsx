import { useCallback, useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  ArrowDownLeft,
  ArrowUpRight,
  CalendarRange,
  Download,
  FileSpreadsheet,
  FileText,
  HandCoins,
  PiggyBank,
  Printer,
  Receipt,
  Scale,
  Wallet,
  X,
} from 'lucide-react'
import { api, apiDownload, saveBlob } from '../../api'
import { useToast } from '../../context/ToastContext'
import {
  addMonths,
  currentMonth,
  currentYear,
  formatDate,
  money,
  monthLabel,
  shortMonthLabel,
  toNumber,
} from '../../utils/format'
import MonthNav from '../../components/MonthNav'
import {
  ChartCard,
  CHART_PALETTE,
  DailyActivityChart,
  ExpenseDonutChart,
  FixedVsExtraChart,
  IncomeExpenseBarChart,
  MonthlyRemainingBarChart,
  TrendLineChart,
} from '../../components/charts'
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  PageHeader,
  PageSkeleton,
  Pagination,
  SearchInput,
  Segmented,
  Select,
  SummaryTile,
} from '../../components/ui'

type Scope = 'monthly' | 'annual'
type ExportFormat = 'pdf' | 'xlsx' | 'csv'
type Json = Record<string, any>

interface DetailRow {
  key: string
  date: string
  typeKey: 'income' | 'lent' | 'fixed' | 'daily' | 'borrowed' | 'repayment' | 'receipt'
  typeLabel: string
  title: string
  category: string
  note: string
  amount: number
  direction: 'in' | 'out' | 'neutral'
}

const PAGE_SIZE = 15

function typeBadgeTone(typeKey: DetailRow['typeKey']): 'solid' | 'outline' | 'gray' {
  if (typeKey === 'income' || typeKey === 'lent' || typeKey === 'receipt') return 'solid'
  if (typeKey === 'fixed' || typeKey === 'borrowed') return 'outline'
  return 'gray'
}

export default function ReportsPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const { toast } = useToast()

  const [scope, setScope] = useState<Scope>(searchParams.get('scope') === 'annual' ? 'annual' : 'monthly')
  const [month, setMonth] = useState(searchParams.get('month') || currentMonth())
  const [year, setYear] = useState(() => {
    const y = Number(searchParams.get('year'))
    if (Number.isFinite(y) && y >= 2000) return y
    const m = searchParams.get('month')
    return m && /^\d{4}-\d{2}$/.test(m) ? Number(m.slice(0, 4)) : currentYear()
  })

  const [monthly, setMonthly] = useState<Json | null>(null)
  const [annual, setAnnual] = useState<Json | null>(null)
  const [detailReport, setDetailReport] = useState<Json | null>(null)
  const [detailMonth, setDetailMonth] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [exporting, setExporting] = useState<ExportFormat | null>(null)

  const [categoryFilter, setCategoryFilter] = useState(searchParams.get('category') || 'all')
  const [typeFilter, setTypeFilter] = useState<'all' | DetailRow['typeKey']>('all')
  const [search, setSearch] = useState('')
  const [txPage, setTxPage] = useState(1)

  const currentMonthValue = currentMonth()
  const currentYearValue = currentYear()

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      if (scope === 'monthly') {
        const chartYear = Number(month.slice(0, 4))
        const [m, a] = await Promise.all([
          api<Json>(`/reports/monthly?month=${encodeURIComponent(month)}`),
          api<Json>(`/reports/annual?year=${chartYear}`),
        ])
        setMonthly(m)
        setAnnual(a)
        setDetailReport(m)
        setDetailMonth(month)
      } else {
        const a = await api<Json>(`/reports/annual?year=${year}`)
        setAnnual(a)
        let detail: Json | null = null
        const dm = a?.summary?.month || `${year}-12`
        const target = dm > currentMonthValue ? currentMonthValue : dm
        try {
          detail = await api<Json>(`/reports/monthly?month=${encodeURIComponent(target)}`)
        } catch {
          detail = null
        }
        setDetailReport(detail)
        setDetailMonth(detail ? target : '')
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load the report.')
    } finally {
      setLoading(false)
    }
  }, [scope, month, year, currentMonthValue])

  useEffect(() => {
    void load()
  }, [load])

  // Keep the period and category filters reflected in the URL (shareable / refresh-safe).
  useEffect(() => {
    const p = new URLSearchParams()
    p.set('scope', scope)
    if (scope === 'monthly') p.set('month', month)
    else p.set('year', String(year))
    if (categoryFilter !== 'all') p.set('category', categoryFilter)
    setSearchParams(p, { replace: true })
  }, [scope, month, year, categoryFilter, setSearchParams])

  useEffect(() => {
    setTxPage(1)
  }, [search, typeFilter, categoryFilter, scope, month, year])

  const report = scope === 'monthly' ? monthly : annual
  const s = report?.summary || {}
  const periodLabel = scope === 'monthly' ? monthLabel(month) : `Year ${year}`
  const exportYear = scope === 'monthly' ? Number(month.slice(0, 4)) : year

  const changeScope = (next: Scope) => {
    if (next === scope) return
    setScope(next)
    setCategoryFilter('all')
    setTypeFilter('all')
    setSearch('')
    if (next === 'annual') setYear(Number(month.slice(0, 4)))
    else setMonth(`${year}-${month.slice(5, 7)}`)
  }

  const changeMonth = (next: string) => {
    if (!next) return
    setMonth(next)
    setCategoryFilter('all')
    setTypeFilter('all')
    setSearch('')
  }

  const changeYear = (next: number) => {
    setYear(next)
    setCategoryFilter('all')
    setTypeFilter('all')
    setSearch('')
  }

  const exportReport = async (fmt: ExportFormat) => {
    setExporting(fmt)
    setError('')
    try {
      const qs = new URLSearchParams({ format: fmt, scope })
      if (scope === 'monthly') qs.set('month', month)
      else qs.set('year', String(year))
      const { blob, filename } = await apiDownload(`/reports/export?${qs.toString()}`)
      saveBlob(blob, filename)
      toast({
        title: `${fmt === 'pdf' ? 'PDF' : fmt === 'xlsx' ? 'Excel workbook' : 'CSV file'} downloaded`,
        description: `${periodLabel} report · ${filename}`,
        tone: 'success',
      })
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Export failed.'
      setError(message)
      toast({ title: 'Export failed', description: message, tone: 'error' })
    } finally {
      setExporting(null)
    }
  }

  /* ------------------------------ chart data ------------------------------ */

  const monthsData: Json[] = useMemo(() => {
    const rows = scope === 'annual' ? annual?.months : annual?.months
    return Array.isArray(rows) ? rows : []
  }, [annual, scope])

  const barData = useMemo(
    () =>
      monthsData.map((m) => ({
        label: shortMonthLabel(String(m.month || '')),
        income: toNumber(m.total_income),
        expenses: toNumber(m.total_expenses),
      })),
    [monthsData],
  )

  const trendData = useMemo(
    () =>
      monthsData.map((m) => {
        const inc = toNumber(m.total_income)
        const exp = toNumber(m.total_expenses)
        return {
          label: shortMonthLabel(String(m.month || '')),
          income: inc,
          expenses: exp,
          balance: toNumber(m.remaining_balance ?? inc - exp),
        }
      }),
    [monthsData],
  )

  const remainingData = useMemo(
    () =>
      monthsData.map((m) => {
        const inc = toNumber(m.total_income)
        const exp = toNumber(m.total_expenses)
        return {
          label: shortMonthLabel(String(m.month || '')),
          value: toNumber(m.remaining_balance ?? inc - exp),
        }
      }),
    [monthsData],
  )

  const hasAnnualActivity = useMemo(
    () => barData.some((m) => m.income !== 0 || m.expenses !== 0),
    [barData],
  )

  const incomeCompositionData = useMemo(
    () => [
      { name: 'Regular income', value: toNumber(s.regular_income) },
      { name: 'Extra income', value: toNumber(s.extra_income) },
      { name: 'Lent money', value: toNumber(s.lent_money) },
      { name: 'Total income', value: toNumber(s.total_income) },
    ],
    [s.regular_income, s.extra_income, s.lent_money, s.total_income],
  )

  const expenseCompositionData = useMemo(
    () => [
      { name: 'Daily / extra expenses', value: toNumber(s.daily_expenses) },
      { name: 'Fixed expenses', value: toNumber(s.fixed_expenses_billed) },
      { name: 'Borrowed money', value: toNumber(s.borrowed_money) },
      { name: 'Total expenses', value: toNumber(s.total_expenses) },
    ],
    [s.daily_expenses, s.fixed_expenses_billed, s.borrowed_money, s.total_expenses],
  )

  const repaymentReturnsData = useMemo(
    () => [
      { name: 'Borrowed repaid', value: toNumber(s.borrowing_repayments_made) },
      { name: 'Lent returns received', value: toNumber(s.lending_receipts_received) },
    ],
    [s.borrowing_repayments_made, s.lending_receipts_received],
  )

  const expenseDonutData = useMemo(() => {
    const map = new Map<string, number>()
    for (const c of report?.category_breakdown?.expenses || []) {
      const key = String(c.name || 'Uncategorised')
      map.set(key, (map.get(key) || 0) + toNumber(c.amount))
    }
    return Array.from(map.entries())
      .filter(([, v]) => v > 0)
      .sort((a, b) => b[1] - a[1])
      .map(([name, value], i) => ({ name, value, color: CHART_PALETTE[i % CHART_PALETTE.length] }))
  }, [report])

  const expenseDonutTotal = useMemo(
    () => expenseDonutData.reduce((sum, d) => sum + d.value, 0),
    [expenseDonutData],
  )

  const [detailYear, detailMon] = detailMonth ? detailMonth.split('-').map(Number) : [0, 0]
  const detailDaysInMonth = detailMonth ? new Date(detailYear, detailMon, 0).getDate() : 31

  const dailyData = useMemo(() => {
    const items: Json[] = detailReport?.daily_expenses?.items || []
    const byDay = new Map<string, number>()
    for (const it of items) {
      const key = String(it.expense_date || '')
      byDay.set(key, (byDay.get(key) || 0) + toNumber(it.amount))
    }
    const days = detailMonth ? detailDaysInMonth : 31
    return Array.from({ length: days }, (_, i) => {
      const d = String(i + 1).padStart(2, '0')
      return { day: d, amount: detailMonth ? Math.round((byDay.get(`${detailMonth}-${d}`) || 0) * 100) / 100 : 0 }
    })
  }, [detailReport, detailMonth, detailDaysInMonth])

  const hasDailyActivity = useMemo(() => dailyData.some((d) => d.amount > 0), [dailyData])

  /* ---------------------------- detailed rows ---------------------------- */

  const detailRows: DetailRow[] = useMemo(() => {
    if (scope !== 'monthly' || !monthly) return []
    const rows: DetailRow[] = []
    const inMonth = (d: string | null | undefined) => !!d && d.slice(0, 7) === month
    const inc: Json[] = monthly.income?.items || []
    for (const it of inc) {
      rows.push({
        key: `income-${it.id}`,
        date: String(it.received_date || ''),
        typeKey: 'income',
        typeLabel: it.income_type === 'extra' ? 'Extra income' : 'Regular income',
        title: String(it.title || 'Income'),
        category: String(it.category_name || 'Uncategorised'),
        note: String(it.description || ''),
        amount: toNumber(it.amount),
        direction: 'in',
      })
    }
    const lentLoans: Json[] = monthly.lending?.items || []
    for (const l of lentLoans) {
      if (!inMonth(String(l.loan_date || ''))) continue
      rows.push({
        key: `lent-${l.id}`,
        date: String(l.loan_date || ''),
        typeKey: 'lent',
        typeLabel: 'Lent money',
        title: String(l.person_name || 'Lent money'),
        category: 'Lent money',
        note: String(l.description || 'Original amount lent - included in total income; returns are separate'),
        amount: toNumber(l.original_amount),
        direction: 'in',
      })
    }
    const daily: Json[] = monthly.daily_expenses?.items || []
    for (const it of daily) {
      rows.push({
        key: `daily-${it.id}`,
        date: String(it.expense_date || ''),
        typeKey: 'daily',
        typeLabel: 'Daily expense',
        title: String(it.title || 'Expense'),
        category: String(it.category_name || 'Uncategorised'),
        note: String(it.notes || ''),
        amount: toNumber(it.amount),
        direction: 'out',
      })
    }
    const fixed: Json[] = monthly.fixed_expenses?.items || []
    for (const b of fixed) {
      rows.push({
        key: `fixed-${b.id}`,
        date: String(b.due_date || b.expense_date || (b.billing_month ? `${b.billing_month}-01` : '')),
        typeKey: 'fixed',
        typeLabel: 'Fixed expense',
        title: String(b.title || 'Fixed bill'),
        category: String(b.category_name || 'Uncategorised'),
        note: `Monthly bill ${money(b.amount)} - paid ${money(b.paid_amount)}, unpaid ${money(b.remaining_amount)}`,
        amount: toNumber(b.amount),
        direction: 'out',
      })
    }
    const borrowedLoans: Json[] = monthly.borrowing?.items || []
    for (const l of borrowedLoans) {
      if (!inMonth(String(l.loan_date || ''))) continue
      rows.push({
        key: `borrowed-${l.id}`,
        date: String(l.loan_date || ''),
        typeKey: 'borrowed',
        typeLabel: 'Borrowed money',
        title: String(l.person_name || 'Borrowed money'),
        category: 'Borrowed money',
        note: String(l.description || 'Original amount borrowed - included in total expenses; repayments are separate'),
        amount: toNumber(l.original_amount),
        direction: 'out',
      })
    }
    const repayments: Json[] = monthly.repayments?.items || []
    for (const t of repayments) {
      rows.push({
        key: `repayment-${t.id}`,
        date: String(t.transaction_date || ''),
        typeKey: 'repayment',
        typeLabel: 'Borrowed repaid',
        title: `${String(t.person_name || 'Lender')} - repayment`,
        category: 'Borrowed repayment',
        note: `${String(t.notes || '')}${t.notes ? ' - ' : ''}separate, not a new expense`,
        amount: toNumber(t.amount),
        direction: 'out',
      })
    }
    const receipts: Json[] = monthly.receipts?.items || []
    for (const t of receipts) {
      rows.push({
        key: `receipt-${t.id}`,
        date: String(t.transaction_date || ''),
        typeKey: 'receipt',
        typeLabel: 'Lent return',
        title: `${String(t.person_name || 'Borrower')} - received back`,
        category: 'Lent return',
        note: `${String(t.notes || '')}${t.notes ? ' - ' : ''}separate, not new income`,
        amount: toNumber(t.amount),
        direction: 'in',
      })
    }
    return rows.sort((a, b) => b.date.localeCompare(a.date) || a.key.localeCompare(b.key))
  }, [scope, monthly, month])

  const categoryOptions = useMemo(() => {
    const set = new Set<string>()
    for (const r of detailRows) set.add(r.category)
    return Array.from(set).sort((a, b) => a.localeCompare(b))
  }, [detailRows])

  const filteredRows = useMemo(() => {
    const q = search.trim().toLowerCase()
    return detailRows.filter((r) => {
      if (typeFilter !== 'all' && r.typeKey !== typeFilter) return false
      if (categoryFilter !== 'all' && r.category !== categoryFilter) return false
      if (q && !`${r.title} ${r.category} ${r.note} ${r.typeLabel}`.toLowerCase().includes(q)) return false
      return true
    })
  }, [detailRows, typeFilter, categoryFilter, search])

  const pages = Math.max(1, Math.ceil(filteredRows.length / PAGE_SIZE))
  const safePage = Math.min(txPage, pages)
  const pagedRows = filteredRows.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE)

  const typeCounts = useMemo(() => {
    const counts: Record<string, number> = { all: detailRows.length, income: 0, lent: 0, fixed: 0, daily: 0, borrowed: 0, repayment: 0, receipt: 0 }
    for (const r of detailRows) counts[r.typeKey] = (counts[r.typeKey] || 0) + 1
    return counts
  }, [detailRows])

  const activeCategory = categoryFilter !== 'all'

  if (loading && !report) {
    return (
      <div>
        <PageHeader eyebrow="Insights" title="Reports & Analytics" subtitle="Monthly and annual household reports with charts, detailed records and exports." />
        <PageSkeleton />
      </div>
    )
  }

  return (
    <div>
      <PageHeader
        eyebrow="Insights"
        title="Reports & Analytics"
        subtitle="Total income, total expenses and remaining balance for any month or year. All charts use your real saved records and PKR amounts."
        actions={
          <>
            <Button variant="secondary" onClick={() => void exportReport('pdf')} loading={exporting === 'pdf'} disabled={exporting !== null}>
              {exporting !== 'pdf' && <FileText className="h-4 w-4" />} PDF
            </Button>
            <Button variant="secondary" onClick={() => void exportReport('xlsx')} loading={exporting === 'xlsx'} disabled={exporting !== null}>
              {exporting !== 'xlsx' && <FileSpreadsheet className="h-4 w-4" />} Excel
            </Button>
            <Button variant="secondary" onClick={() => void exportReport('csv')} loading={exporting === 'csv'} disabled={exporting !== null}>
              {exporting !== 'csv' && <Download className="h-4 w-4" />} CSV
            </Button>
            <Button variant="secondary" onClick={() => window.print()}>
              <Printer className="h-4 w-4" /> Print
            </Button>
          </>
        }
      />

      {error && (
        <div className="no-print mb-5">
          <ErrorBanner message={error} onRetry={() => void load()} />
        </div>
      )}

      {/* Period + filters toolbar */}
      <Card className="no-print mb-5" padded={false}>
        <div className="flex flex-wrap items-center gap-3 px-4 py-4 sm:px-5">
          <Segmented
            ariaLabel="Report scope"
            value={scope}
            onChange={changeScope}
            options={[
              { value: 'monthly', label: 'Monthly' },
              { value: 'annual', label: 'Annual' },
            ]}
          />
          {scope === 'monthly' ? (
            <MonthNav month={month} onChange={changeMonth} />
          ) : (
            <div className="inline-flex min-h-11 max-w-full items-center rounded-lg border border-line bg-surface p-1 shadow-card lg:h-10 lg:min-h-0">
              <button
                type="button"
                onClick={() => changeYear(year - 1)}
                className="inline-flex h-8 cursor-pointer items-center justify-center rounded-md px-2.5 text-xs font-semibold text-muted transition hover:bg-hover hover:text-ink"
                aria-label="Previous year"
              >
                ← Prev
              </button>
              <select
                value={year}
                onChange={(e) => changeYear(Number(e.target.value))}
                aria-label="Report year"
                className="h-8 cursor-pointer rounded-md border-0 bg-transparent px-2 text-sm font-bold text-ink outline-none"
              >
                {Array.from({ length: 9 }, (_, i) => currentYearValue - i).map((y) => (
                  <option key={y} value={y}>
                    {y}
                  </option>
                ))}
              </select>
              <button
                type="button"
                onClick={() => changeYear(year + 1)}
                disabled={year >= currentYearValue}
                className="inline-flex h-8 cursor-pointer items-center justify-center rounded-md px-2.5 text-xs font-semibold text-muted transition hover:bg-hover hover:text-ink disabled:cursor-not-allowed disabled:opacity-40"
                aria-label="Next year"
              >
                Next →
              </button>
            </div>
          )}
          <div className="ml-auto flex flex-wrap items-center gap-2">
            {scope === 'monthly' && month !== currentMonthValue && (
              <Button size="sm" variant="ghost" onClick={() => changeMonth(currentMonthValue)}>
                <CalendarRange className="h-3.5 w-3.5" /> This month
              </Button>
            )}
            {scope === 'annual' && year !== currentYearValue && (
              <Button size="sm" variant="ghost" onClick={() => changeYear(currentYearValue)}>
                <CalendarRange className="h-3.5 w-3.5" /> Current year
              </Button>
            )}
            <Badge tone="outline" dot={false}>
              {scope === 'monthly' ? `Monthly · ${periodLabel}` : `Annual · ${periodLabel}`}
            </Badge>
          </div>
        </div>
        {activeCategory && (
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line bg-panel px-4 py-2.5 text-xs sm:px-5">
            <span className="flex items-center gap-2 text-muted">
              <Receipt className="h-3.5 w-3.5" /> Filtered by category{' '}
              <strong className="text-ink">{categoryFilter}</strong>
              {scope === 'annual' && ' — switch to Monthly to filter individual records by category.'}
            </span>
            <button
              type="button"
              onClick={() => setCategoryFilter('all')}
              className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-line bg-surface px-2 py-1 text-[11px] font-semibold text-ink transition hover:bg-hover"
            >
              <X className="h-3 w-3" /> Clear category filter
            </button>
          </div>
        )}
      </Card>

      {report && (
        <>
          {/* Seven summary cards */}
          <section className="mb-5 grid gap-3 min-[520px]:grid-cols-2 lg:grid-cols-4" aria-label="Report summary">
            <SummaryTile
              label="Total income"
              value={money(s.total_income)}
              hint={`Regular ${money(s.regular_income)} + Extra ${money(s.extra_income)} + Lent ${money(s.lent_money)}`}
              icon={<ArrowDownLeft className="h-4 w-4" />}
            />
            <SummaryTile
              label="Total expenses"
              value={money(s.total_expenses)}
              hint={`Daily ${money(s.daily_expenses)} + Fixed ${money(s.fixed_expenses_billed)} + Borrowed ${money(s.borrowed_money)}`}
              icon={<ArrowUpRight className="h-4 w-4" />}
            />
            <SummaryTile
              label="Remaining balance"
              value={money(s.remaining_balance ?? (toNumber(s.total_income) - toNumber(s.total_expenses)))}
              hint="Total income - total expenses"
              icon={<Scale className="h-4 w-4" />}
            />
            <SummaryTile
              label="Lent money"
              value={money(s.lent_money)}
              hint="Original amount lent this period - returns are recorded separately"
              icon={<HandCoins className="h-4 w-4" />}
            />
            <SummaryTile
              label="Borrowed money"
              value={money(s.borrowed_money)}
              hint="Original amount borrowed this period - repayments are recorded separately"
              icon={<Wallet className="h-4 w-4" />}
            />
            <SummaryTile
              label="Fixed expenses"
              value={money(s.fixed_expenses_billed)}
              hint={`Paid ${money(s.fixed_expenses_paid)} - Unpaid ${money(s.unpaid_fixed_bills)} of ${money(s.fixed_expenses_billed)} billed`}
              icon={<Receipt className="h-4 w-4" />}
            />
            <SummaryTile
              label="Outstanding udhar"
              value={money(s.borrowed_total_outstanding)}
              hint={`Borrowed (you owe) - Lent outstanding ${money(s.lent_total_outstanding)}`}
              icon={<PiggyBank className="h-4 w-4" />}
            />
          </section>

          {/* Secondary detail strip */}
          <Card className="mb-5" title="Period breakdown" subtitle={`All figures for ${periodLabel} in PKR (Rs.) using the updated calculation rules`}>
            <dl className="grid gap-x-6 gap-y-3 text-xs min-[480px]:grid-cols-2 lg:grid-cols-4">
              {[
                ['Regular income', money(s.regular_income)],
                ['Extra income', money(s.extra_income)],
                ['Lent money', money(s.lent_money)],
                ['Total income', money(s.total_income)],
                ['Daily / extra expenses', money(s.daily_expenses)],
                ['Fixed expenses (monthly bills)', money(s.fixed_expenses_billed)],
                ['Borrowed money', money(s.borrowed_money)],
                ['Total expenses', money(s.total_expenses)],
                ['Remaining balance', money(s.remaining_balance ?? (toNumber(s.total_income) - toNumber(s.total_expenses)))],
                ['Fixed bills paid', money(s.fixed_expenses_paid)],
                ['Unpaid fixed bills', money(s.unpaid_fixed_bills)],
                ['Borrowed repayments made (separate)', money(s.borrowing_repayments_made)],
                ['Lent returns received (separate)', money(s.lending_receipts_received)],
                ['Borrowed outstanding', money(s.borrowed_total_outstanding)],
                ['Lent outstanding', money(s.lent_total_outstanding)],
                ['Opening balance', s.opening_balance_configured ? money(s.opening_balance) : 'Not configured'],
                ['Available balance', s.opening_balance_configured ? money(s.available_balance) : 'Not configured'],
                ['Closing balance', money(s.closing_cash_balance)],
              ].map(([label, value]) => (
                <div key={label} className="flex items-center justify-between gap-3 border-b border-line pb-2 last:border-0 sm:border-0 sm:pb-0">
                  <dt className="text-muted">{label}</dt>
                  <dd className="font-semibold text-ink tabular-nums">{value}</dd>
                </div>
              ))}
            </dl>
          </Card>

          {/* Charts */}
          <section className="mb-5 space-y-5" aria-label="Report charts">
            <div className="grid gap-5 xl:grid-cols-2">
              <ChartCard
                title={`Income vs expenses - ${exportYear}`}
                subtitle="Monthly comparison using total income (regular + extra + lent) and total expenses (daily + fixed + borrowed)"
                empty={!hasAnnualActivity}
                emptyText={`No income or expenses recorded in ${exportYear} yet.`}
              >
                <IncomeExpenseBarChart data={barData} />
              </ChartCard>
              <ChartCard
                title={`Income, expenses & remaining balance trend - ${exportYear}`}
                subtitle="Remaining balance line = total income - total expenses"
                empty={!hasAnnualActivity}
                emptyText={`No monthly activity to trend in ${exportYear} yet.`}
              >
                <TrendLineChart data={trendData} />
              </ChartCard>
            </div>

            <div className="grid gap-5 xl:grid-cols-2">
              <ChartCard
                title={`Income composition - ${periodLabel}`}
                subtitle="Regular income + Extra income + Lent money = Total income"
                empty={incomeCompositionData.every((d) => d.value === 0)}
                emptyText={`No income or lent money recorded for ${periodLabel}.`}
                minHeight={240}
              >
                <FixedVsExtraChart data={incomeCompositionData} height={200} />
                <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 border-t border-line pt-3 text-xs min-[420px]:grid-cols-4">
                  {incomeCompositionData.map((d, i) => (
                    <div key={d.name} className="min-w-0">
                      <dt className="break-words text-muted">{d.name}</dt>
                      <dd className={`mt-0.5 break-words tabular-nums ${i === incomeCompositionData.length - 1 ? 'font-bold' : 'font-semibold'} text-ink`}>
                        {money(d.value)}
                      </dd>
                    </div>
                  ))}
                </dl>
              </ChartCard>
              <ChartCard
                title={`Expense composition - ${periodLabel}`}
                subtitle="Daily / extra expenses + Fixed expenses + Borrowed money = Total expenses"
                empty={expenseCompositionData.every((d) => d.value === 0)}
                emptyText={`No daily, fixed or borrowed expenses recorded for ${periodLabel}.`}
                minHeight={240}
              >
                <FixedVsExtraChart data={expenseCompositionData} height={200} />
                <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 border-t border-line pt-3 text-xs min-[420px]:grid-cols-4">
                  {expenseCompositionData.map((d, i) => (
                    <div key={d.name} className="min-w-0">
                      <dt className="break-words text-muted">{d.name}</dt>
                      <dd className={`mt-0.5 break-words tabular-nums ${i === expenseCompositionData.length - 1 ? 'font-bold' : 'font-semibold'} text-ink`}>
                        {money(d.value)}
                      </dd>
                    </div>
                  ))}
                </dl>
              </ChartCard>
            </div>

            <div className="grid gap-5 xl:grid-cols-2">
              <ChartCard
                title="Expenses by category"
                subtitle={
                  activeCategory
                    ? `${periodLabel} - viewing ${categoryFilter} - click legend or slice to filter records`
                    : `${periodLabel} - categorized daily expenses and fixed bill payments - click a slice to filter records`
                }
                empty={expenseDonutData.length === 0}
                emptyText={`No categorized daily or fixed bill payments recorded for ${periodLabel}.`}
              >
                <ExpenseDonutChart
                  data={expenseDonutData}
                  total={expenseDonutTotal}
                  onSelect={(name) => {
                    if (scope === 'annual') {
                      changeScope('monthly')
                      setCategoryFilter(name)
                    } else {
                      setCategoryFilter((prev) => (prev === name ? 'all' : name))
                    }
                  }}
                />
              </ChartCard>
              <ChartCard
                title="Daily spending activity"
                subtitle={
                  detailMonth
                    ? scope === 'annual'
                      ? `Day-by-day spending in ${monthLabel(detailMonth)} (latest month of ${year})`
                      : `Day-by-day spending in ${monthLabel(detailMonth)}`
                    : 'No monthly detail available'
                }
                empty={!hasDailyActivity}
                emptyText="No daily expenses recorded for this month yet."
              >
                <DailyActivityChart data={dailyData} />
              </ChartCard>
            </div>

            <div className="grid gap-5 xl:grid-cols-2">
              <ChartCard
                title={`Monthly remaining balance - ${exportYear}`}
                subtitle="Remaining balance = total income - total expenses per month; negative bars mean expenses exceeded income"
                empty={!hasAnnualActivity}
                emptyText={`No monthly balances to chart for ${exportYear} yet.`}
              >
                <MonthlyRemainingBarChart data={remainingData} />
              </ChartCard>
              <ChartCard
                title={`Repayments & returns (separate) - ${periodLabel}`}
                subtitle="Recorded separately and never added again as new income or expenses"
                empty={repaymentReturnsData.every((d) => d.value === 0)}
                emptyText={`No repayments or returns recorded for ${periodLabel}.`}
                minHeight={170}
              >
                <FixedVsExtraChart data={repaymentReturnsData} height={140} />
                <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 border-t border-line pt-3 text-xs">
                  {repaymentReturnsData.map((d) => (
                    <div key={d.name} className="min-w-0">
                      <dt className="break-words text-muted">{d.name}</dt>
                      <dd className="mt-0.5 break-words font-semibold text-ink tabular-nums">{money(d.value)}</dd>
                    </div>
                  ))}
                </dl>
              </ChartCard>
            </div>
          </section>

          {/* Detailed table */}
          {scope === 'annual' ? (
            <Card
              title={`Monthly breakdown - ${periodLabel}`}
              subtitle="All amounts in PKR (Rs.). Missing months show zero. Remaining balance = total income - total expenses."
              padded={false}
              className="mb-5"
            >
              <div className="divide-y divide-line md:hidden">
                {(report.months || []).map((m: Json) => {
                  const remaining = toNumber(m.remaining_balance ?? toNumber(m.total_income) - toNumber(m.total_expenses))
                  return (
                    <article key={m.month} className="min-w-0 p-4">
                      <div className="flex items-start justify-between gap-3">
                        <h3 className="font-semibold text-ink">{m.label}</h3>
                        <div className="shrink-0 text-right">
                          <div className="text-[10px] font-semibold tracking-wide text-faint uppercase">Remaining</div>
                          <div className="font-bold break-words text-ink tabular-nums">{money(remaining)}</div>
                        </div>
                      </div>
                      <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2.5 text-xs">
                        <div className="min-w-0">
                          <dt className="text-muted">Total income</dt>
                          <dd className="mt-0.5 font-semibold break-words text-ink tabular-nums">{money(m.total_income)}</dd>
                        </div>
                        <div className="min-w-0">
                          <dt className="text-muted">Total expenses</dt>
                          <dd className="mt-0.5 font-semibold break-words text-ink tabular-nums">{money(m.total_expenses)}</dd>
                        </div>
                        <div className="min-w-0">
                          <dt className="text-muted">Regular income</dt>
                          <dd className="mt-0.5 break-words text-muted tabular-nums">{money(m.regular_income)}</dd>
                        </div>
                        <div className="min-w-0">
                          <dt className="text-muted">Extra income</dt>
                          <dd className="mt-0.5 break-words text-muted tabular-nums">{money(m.extra_income)}</dd>
                        </div>
                        <div className="min-w-0">
                          <dt className="text-muted">Lent money</dt>
                          <dd className="mt-0.5 break-words text-muted tabular-nums">{money(m.lent_money)}</dd>
                        </div>
                        <div className="min-w-0">
                          <dt className="text-muted">Fixed expenses</dt>
                          <dd className="mt-0.5 break-words text-muted tabular-nums">{money(m.fixed_expenses_billed)}</dd>
                        </div>
                        <div className="min-w-0">
                          <dt className="text-muted">Daily expenses</dt>
                          <dd className="mt-0.5 break-words text-muted tabular-nums">{money(m.daily_expenses)}</dd>
                        </div>
                        <div className="min-w-0">
                          <dt className="text-muted">Borrowed money</dt>
                          <dd className="mt-0.5 break-words text-muted tabular-nums">{money(m.borrowed_money)}</dd>
                        </div>
                      </dl>
                    </article>
                  )
                })}
                <div className="bg-panel p-4">
                  <div className="flex items-start justify-between gap-3">
                    <h3 className="font-semibold text-ink">Year total</h3>
                    <div className="shrink-0 text-right">
                      <div className="text-[10px] font-semibold tracking-wide text-faint uppercase">Remaining</div>
                      <div className="font-bold break-words text-ink tabular-nums">
                        {money(s.remaining_balance ?? (toNumber(s.total_income) - toNumber(s.total_expenses)))}
                      </div>
                    </div>
                  </div>
                  <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2.5 text-xs">
                    <div className="min-w-0">
                      <dt className="text-muted">Total income</dt>
                      <dd className="mt-0.5 font-bold break-words text-ink tabular-nums">{money(s.total_income)}</dd>
                    </div>
                    <div className="min-w-0">
                      <dt className="text-muted">Total expenses</dt>
                      <dd className="mt-0.5 font-bold break-words text-ink tabular-nums">{money(s.total_expenses)}</dd>
                    </div>
                    <div className="min-w-0">
                      <dt className="text-muted">Regular income</dt>
                      <dd className="mt-0.5 break-words text-ink tabular-nums">{money(s.regular_income)}</dd>
                    </div>
                    <div className="min-w-0">
                      <dt className="text-muted">Extra income</dt>
                      <dd className="mt-0.5 break-words text-ink tabular-nums">{money(s.extra_income)}</dd>
                    </div>
                    <div className="min-w-0">
                      <dt className="text-muted">Lent money</dt>
                      <dd className="mt-0.5 break-words text-ink tabular-nums">{money(s.lent_money)}</dd>
                    </div>
                    <div className="min-w-0">
                      <dt className="text-muted">Fixed expenses</dt>
                      <dd className="mt-0.5 break-words text-ink tabular-nums">{money(s.fixed_expenses_billed)}</dd>
                    </div>
                    <div className="min-w-0">
                      <dt className="text-muted">Daily expenses</dt>
                      <dd className="mt-0.5 break-words text-ink tabular-nums">{money(s.daily_expenses)}</dd>
                    </div>
                    <div className="min-w-0">
                      <dt className="text-muted">Borrowed money</dt>
                      <dd className="mt-0.5 break-words text-ink tabular-nums">{money(s.borrowed_money)}</dd>
                    </div>
                  </dl>
                </div>
              </div>
              <div className="table-scroll hidden md:block">
                <table className="table-base min-w-[1180px]">
                  <thead>
                    <tr>
                      <th>Month</th>
                      <th className="text-right">Regular</th>
                      <th className="text-right">Extra</th>
                      <th className="text-right">Lent money</th>
                      <th className="text-right">Total income</th>
                      <th className="text-right">Fixed expenses</th>
                      <th className="text-right">Daily</th>
                      <th className="text-right">Borrowed money</th>
                      <th className="text-right">Total expenses</th>
                      <th className="text-right">Remaining balance</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(report.months || []).map((m: Json) => {
                      const remaining = toNumber(m.remaining_balance ?? toNumber(m.total_income) - toNumber(m.total_expenses))
                      return (
                        <tr key={m.month}>
                          <td className="font-semibold whitespace-nowrap text-ink">{m.label}</td>
                          <td className="text-right tabular-nums">{money(m.regular_income)}</td>
                          <td className="text-right tabular-nums">{money(m.extra_income)}</td>
                          <td className="text-right tabular-nums">{money(m.lent_money)}</td>
                          <td className="text-right font-medium tabular-nums">{money(m.total_income)}</td>
                          <td className="text-right tabular-nums">{money(m.fixed_expenses_billed)}</td>
                          <td className="text-right tabular-nums">{money(m.daily_expenses)}</td>
                          <td className="text-right tabular-nums">{money(m.borrowed_money)}</td>
                          <td className="text-right font-medium tabular-nums">{money(m.total_expenses)}</td>
                          <td className="text-right font-bold tabular-nums">{money(remaining)}</td>
                        </tr>
                      )
                    })}
                  </tbody>
                  <tfoot>
                    <tr>
                      <td className="font-semibold text-ink">Year total</td>
                      <td className="text-right font-bold tabular-nums">{money(s.regular_income)}</td>
                      <td className="text-right font-bold tabular-nums">{money(s.extra_income)}</td>
                      <td className="text-right font-bold tabular-nums">{money(s.lent_money)}</td>
                      <td className="text-right font-bold tabular-nums">{money(s.total_income)}</td>
                      <td className="text-right font-bold tabular-nums">{money(s.fixed_expenses_billed)}</td>
                      <td className="text-right font-bold tabular-nums">{money(s.daily_expenses)}</td>
                      <td className="text-right font-bold tabular-nums">{money(s.borrowed_money)}</td>
                      <td className="text-right font-bold tabular-nums">{money(s.total_expenses)}</td>
                      <td className="text-right font-bold tabular-nums">
                        {money(s.remaining_balance ?? (toNumber(s.total_income) - toNumber(s.total_expenses)))}
                      </td>
                    </tr>
                  </tfoot>
                </table>
              </div>
            </Card>
          ) : (
            <Card
              title={`Detailed records — ${periodLabel}`}
              subtitle={`${filteredRows.length} of ${detailRows.length} records shown. Income, lent money, fixed monthly bills, daily expenses, borrowed money and separate repayments/returns for the month.`}
              padded={false}
              className="no-print mb-5"
            >
              <div className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-3.5 sm:px-5">
                <SearchInput
                  value={search}
                  onChange={setSearch}
                  placeholder="Search title, category or notes…"
                  className="w-full sm:w-64"
                />
                <Select
                  value={categoryFilter}
                  onChange={(e) => setCategoryFilter(e.target.value)}
                  aria-label="Filter detailed records by category"
                  className="h-9 w-auto min-w-[150px] text-xs"
                >
                  <option value="all">All categories</option>
                  {categoryOptions.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </Select>
                <div className="flex flex-wrap gap-1.5">
                  {(
                    [
                      ['all', 'All'],
                      ['income', 'Income'],
                      ['lent', 'Lent'],
                      ['fixed', 'Fixed'],
                      ['daily', 'Daily'],
                      ['borrowed', 'Borrowed'],
                      ['repayment', 'Repaid'],
                      ['receipt', 'Returns'],
                    ] as const
                  ).map(([key, label]) => (
                    <button
                      key={key}
                      type="button"
                      onClick={() => setTypeFilter(key)}
                      className={`cursor-pointer rounded-lg border px-2.5 py-1 text-[11px] font-semibold transition ${
                        typeFilter === key
                          ? 'border-brand bg-brand text-brand-ink'
                          : 'border-line bg-surface text-muted hover:bg-hover hover:text-ink'
                      }`}
                    >
                      {label} {typeCounts[key] ?? 0}
                    </button>
                  ))}
                </div>
              </div>

              {detailRows.length === 0 ? (
                <EmptyState
                  icon={<FileText className="h-5 w-5" />}
                  title={`No records for ${periodLabel}`}
                  message="Add income, fixed bills, daily expenses, borrowed/lent money or repayments/returns to see them here and in charts."
                />
              ) : filteredRows.length === 0 ? (
                <EmptyState
                  icon={<FileText className="h-5 w-5" />}
                  title="No records match these filters"
                  message="Try another category, type or search term."
                  action={
                    <Button
                      variant="secondary"
                      onClick={() => {
                        setSearch('')
                        setTypeFilter('all')
                        setCategoryFilter('all')
                      }}
                    >
                      Clear filters
                    </Button>
                  }
                />
              ) : (
                <>
                  <div className="divide-y divide-line md:hidden">
                    {pagedRows.map((r) => (
                      <article key={r.key} className="min-w-0 p-4">
                        <div className="flex items-start justify-between gap-3">
                          <div className="min-w-0 flex-1">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <Badge tone={typeBadgeTone(r.typeKey)} dot={false}>
                                {r.typeLabel}
                              </Badge>
                              <span className="text-[11px] text-muted">{formatDate(r.date)}</span>
                            </div>
                            <h3 className="mt-1.5 font-semibold break-words text-ink">{r.title}</h3>
                            {r.note && <p className="mt-0.5 line-clamp-2 text-xs break-words text-faint">{r.note}</p>}
                            <div className="mt-1 text-xs text-muted">{r.category}</div>
                          </div>
                          <div
                            className={`shrink-0 text-right font-bold break-words tabular-nums ${
                              r.direction === 'in' ? 'text-ink' : 'text-muted'
                            }`}
                          >
                            {r.direction === 'in' ? '+' : r.direction === 'out' ? '−' : ''}
                            {money(r.amount)}
                          </div>
                        </div>
                      </article>
                    ))}
                  </div>
                  <div className="table-scroll hidden md:block">
                    <table className="table-base min-w-[780px]">
                      <thead>
                        <tr>
                          <th>Date</th>
                          <th>Type</th>
                          <th>Title &amp; details</th>
                          <th>Category</th>
                          <th className="text-right">Amount</th>
                        </tr>
                      </thead>
                      <tbody>
                        {pagedRows.map((r) => (
                          <tr key={r.key}>
                            <td className="text-xs whitespace-nowrap text-muted">{formatDate(r.date)}</td>
                            <td>
                              <Badge tone={typeBadgeTone(r.typeKey)} dot={false}>
                                {r.typeLabel}
                              </Badge>
                            </td>
                            <td>
                              <div className="max-w-[320px] truncate font-semibold text-ink">{r.title}</div>
                              {r.note && <div className="max-w-[320px] truncate text-[11px] text-faint">{r.note}</div>}
                            </td>
                            <td className="text-xs text-muted">{r.category}</td>
                            <td
                              className={`text-right font-bold whitespace-nowrap tabular-nums ${
                                r.direction === 'in' ? 'text-ink' : 'text-muted'
                              }`}
                            >
                              {r.direction === 'in' ? '+' : r.direction === 'out' ? '−' : ''}
                              {money(r.amount)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <Pagination page={safePage} pageSize={PAGE_SIZE} total={filteredRows.length} onChange={setTxPage} />
                </>
              )}
            </Card>
          )}

          <p className="text-[11px] leading-relaxed text-faint">
            Definitions: total income = regular income + extra income + lent money. Total expenses = daily / extra expenses + fixed
            monthly expenses + borrowed money. Remaining balance = total income - total expenses. Borrowed repayments and lent returns
            are recorded separately and are never added again as income or expenses; they only update outstanding balances. Fixed bills
            count in the month they belong to. Available balance = opening balance + cumulative remaining balance (only when an opening
            balance is configured). Net cash flow is the same as remaining balance under the updated rules. Outstanding borrowed and lent balances are shown separately.
          </p>
        </>
      )}
    </div>
  )
}
