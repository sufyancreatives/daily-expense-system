import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import {
  ArrowRight,
  Banknote,
  CalendarDays,
  Clock,
  Eye,
  HandCoins,
  Pencil,
  Plus,
  ReceiptText,
  RefreshCw,
  Scale,
  ShoppingBasket,
  Trash2,
  Wallet,
} from 'lucide-react'
import { api } from '../../api'
import { useAuth } from '../../context/AuthContext'
import { useToast } from '../../context/ToastContext'
import MonthNav from '../../components/MonthNav'
import SummaryCard from '../../components/dashboard/SummaryCard'
import {
  CHART_PALETTE,
  ChartCard,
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
  ConfirmDialog,
  EmptyState,
  ErrorBanner,
  Field,
  Input,
  Modal,
  PageHeader,
  PageSkeleton,
  Pagination,
  SearchInput,
  Select,
  Spinner,
  cn,
} from '../../components/ui'
import {
  currentMonth,
  formatDate,
  money,
  monthLabel,
  shortMonthLabel,
  toNumber,
} from '../../utils/format'

/* ------------------------------------------------------------------ */
/*  Types (subset of API payloads used on the dashboard)              */
/* ------------------------------------------------------------------ */
interface Summary {
  month: string
  month_label: string
  opening_balance_configured: boolean
  opening_balance: string
  month_opening_balance: string
  available_balance: string | null
  closing_cash_balance: string
  cumulative_net_cash_flow: string
  borrowed_total_outstanding: string
  lent_total_outstanding: string
  regular_income: string
  extra_income: string
  lent_money: string
  total_income: string
  fixed_expenses_paid: string
  fixed_expenses_billed: string
  unpaid_fixed_bills: string
  daily_expenses: string
  borrowed_money: string
  total_expenses: string
  remaining_balance: string
  borrowing_repayments_made: string
  lending_receipts_received: string
  net_cash_flow: string
}

interface TrendPoint {
  month: string
  short_label: string
  income: string
  expenses: string
  remaining_balance: string
  net_cash_flow: string
}

interface DashboardData {
  month: string
  month_label: string
  household_name: string
  summary: Summary
  trend: TrendPoint[]
}

interface IncomeItem {
  id: number
  title: string
  amount: string
  received_date: string
  income_type: 'regular' | 'extra'
  category_name: string | null
  description: string | null
}

interface DailyItem {
  id: number
  title: string
  amount: string
  expense_date: string
  category_name: string | null
  notes: string | null
}

interface BillPayment {
  id: number
  amount: string
  payment_date: string
  notes: string | null
}

interface Bill {
  id: number
  title: string
  category_name: string | null
  amount: string
  paid_amount: string
  remaining_amount: string
  billing_month: string | null
  expense_date: string
  due_date: string | null
  status: 'unpaid' | 'partially_paid' | 'paid'
  notes?: string | null
  payments: BillPayment[]
}

interface Loan {
  id: number
  loan_type: 'borrowed' | 'lent'
  person_name: string
  contact_number: string | null
  original_amount: string
  loan_date: string
  expected_return_date: string | null
  description: string | null
  status: 'outstanding' | 'partial' | 'settled'
  settled_amount: string
  outstanding_amount: string
}

interface LoanTx {
  id: number
  loan_id: number
  transaction_type: 'repayment' | 'receipt'
  amount: string
  transaction_date: string
  notes: string | null
  person_name?: string
  loan_type?: string
}

interface CategorySlice {
  category_id: number
  name: string
  type?: string
  amount: string
}

interface MonthlyReport {
  summary: Summary
  income: { items: IncomeItem[]; totals: { regular: string; extra: string; total: string } }
  fixed_expenses: { items: Bill[]; totals: { billed: string; paid_against_bills: string; unpaid: string; paid_this_month: string } }
  daily_expenses: { items: DailyItem[]; totals: { total: string } }
  borrowing: { items: Loan[]; totals: Record<string, string> }
  lending: { items: Loan[]; totals: Record<string, string> }
  repayments: { items: LoanTx[]; total: string }
  receipts: { items: LoanTx[]; total: string }
  category_breakdown: { expenses: CategorySlice[]; income: CategorySlice[] }
  previous_month: { month: string; label: string; total_income: string; total_expenses: string; remaining_balance: string; net_cash_flow: string }
}

interface AnnualMonth {
  month: string
  regular_income: string
  extra_income: string
  lent_money: string
  total_income: string
  fixed_expenses_billed: string
  daily_expenses: string
  borrowed_money: string
  total_expenses: string
  remaining_balance: string
  net_cash_flow: string
}

interface AnnualReport {
  months: AnnualMonth[]
}

/* ------------------------------------------------------------------ */
/*  Transaction row model                                              */
/* ------------------------------------------------------------------ */
type TxType = 'Income' | 'Expense' | 'Borrowed' | 'Lent' | 'Repayment' | 'Received back'
const TX_TYPES: TxType[] = ['Income', 'Expense', 'Borrowed', 'Lent', 'Repayment', 'Received back']

interface TxRow {
  key: string
  date: string
  description: string
  category: string
  type: TxType
  amount: number
  status: string
  notes?: string | null
  editPath: string
  deletePath: string
  canDelete: boolean
  sourceId: number | string
}

interface CategoryRecord {
  key: string
  date: string
  description: string
  type: string
  amount: number
}

/* ------------------------------------------------------------------ */
/*  Helpers                                                            */
/* ------------------------------------------------------------------ */
function signedMoney(v: number): string {
  return v < 0 ? `−${money(Math.abs(v))}` : money(v)
}

function loanStatusLabel(status: string): string {
  if (status === 'partial') return 'Partially settled'
  if (status === 'settled') return 'Settled'
  return 'Outstanding'
}

function badgeTone(status: string): 'solid' | 'outline' | 'gray' {
  const s = status.toLowerCase()
  if (s === 'paid' || s === 'received') return 'solid'
  if (s.includes('partial') || s === 'outstanding') return 'outline'
  return 'gray'
}

function greeting(): string {
  const h = new Date().getHours()
  if (h < 12) return 'Good morning'
  if (h < 17) return 'Good afternoon'
  return 'Good evening'
}

function daysInMonth(month: string): number {
  const [y, m] = month.split('-').map(Number)
  return new Date(y, m, 0).getDate()
}

/* ------------------------------------------------------------------ */
/*  Page                                                               */
/* ------------------------------------------------------------------ */
export default function DashboardPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const month = searchParams.get('month') || currentMonth()
  const navigate = useNavigate()
  const { user } = useAuth()
  const { toast } = useToast()

  const [dashboard, setDashboard] = useState<DashboardData | null>(null)
  const [monthly, setMonthly] = useState<MonthlyReport | null>(null)
  const [annual, setAnnual] = useState<AnnualReport | null>(null)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState('')
  const [reloadKey, setReloadKey] = useState(0)

  // Transaction table state
  const [txSearch, setTxSearch] = useState('')
  const [txType, setTxType] = useState('')
  const [txCategory, setTxCategory] = useState('')
  const [txFrom, setTxFrom] = useState('')
  const [txTo, setTxTo] = useState('')
  const [txPage, setTxPage] = useState(1)

  // Modals
  const [detailRow, setDetailRow] = useState<TxRow | null>(null)
  const [deleteRow, setDeleteRow] = useState<TxRow | null>(null)
  const [deleting, setDeleting] = useState(false)
  const [categoryModal, setCategoryModal] = useState<string | null>(null)

  const setMonth = (next: string) => {
    if (!next) return
    setSearchParams({ month: next }, { replace: true })
  }

  useEffect(() => {
    let cancelled = false
    setRefreshing(true)
    setError('')
    const year = month.slice(0, 4)
    Promise.all([
      api<DashboardData>(`/dashboard?month=${encodeURIComponent(month)}`),
      api<MonthlyReport>(`/reports/monthly?month=${encodeURIComponent(month)}`),
      api<AnnualReport>(`/reports/annual?year=${encodeURIComponent(year)}`),
    ])
      .then(([d, m, a]) => {
        if (cancelled) return
        setDashboard(d)
        setMonthly(m)
        setAnnual(a)
        setLoading(false)
      })
      .catch((err) => {
        if (cancelled) return
        setError(err instanceof Error ? err.message : 'Could not load your dashboard.')
        setLoading(false)
      })
      .finally(() => {
        if (!cancelled) setRefreshing(false)
      })
    return () => {
      cancelled = true
    }
  }, [month, reloadKey])

  useEffect(() => {
    setTxPage(1)
  }, [txSearch, txType, txCategory, txFrom, txTo, month])

  /* ---------------------------------------------------------------- */
  /*  Derived values                                                  */
  /* ---------------------------------------------------------------- */
  const summary = dashboard?.summary
  const trend = dashboard?.trend || []

  const income = toNumber(summary?.total_income)
  const expenses = toNumber(summary?.total_expenses)
  const remaining = toNumber(summary?.remaining_balance ?? income - expenses)
  const prevIncome = toNumber(monthly?.previous_month.total_income)
  const prevExpenses = toNumber(monthly?.previous_month.total_expenses)
  const prevRemaining = toNumber(monthly?.previous_month.remaining_balance ?? prevIncome - prevExpenses)
  const prevLabel = monthly?.previous_month.label ? monthly.previous_month.label.slice(0, 3) : 'last month'

  const regular = toNumber(summary?.regular_income)
  const extra = toNumber(summary?.extra_income)
  const lent = toNumber(summary?.lent_money)
  const borrowed = toNumber(summary?.borrowed_money)
  const fixedPaid = toNumber(summary?.fixed_expenses_paid)
  const fixedBilled = toNumber(summary?.fixed_expenses_billed)
  const dailyTotal = toNumber(summary?.daily_expenses)
  const dailyItems = monthly?.daily_expenses.items || []
  const fixedBills = monthly?.fixed_expenses.items || []
  const incomeItems = monthly?.income.items || []

  const delta = (cur: number, prev: number) => {
    if (prev === 0 && cur === 0) return { text: `No change vs ${prevLabel}`, direction: 'flat' as const }
    if (prev === 0) return { text: `New vs ${prevLabel}`, direction: cur > 0 ? ('up' as const) : ('down' as const) }
    const pct = ((cur - prev) / Math.abs(prev)) * 100
    const direction = pct > 0.05 ? ('up' as const) : pct < -0.05 ? ('down' as const) : ('flat' as const)
    return { text: `${pct > 0 ? '+' : ''}${pct.toFixed(1)}% vs ${prevLabel}`, direction }
  }

  // Daily activity for the selected month.
  const dailySeries = useMemo(() => {
    const total = daysInMonth(month)
    const map = new Map<number, number>()
    for (const item of dailyItems) {
      const day = Number((item.expense_date || '').slice(8, 10))
      if (day >= 1 && day <= total) map.set(day, (map.get(day) || 0) + toNumber(item.amount))
    }
    return Array.from({ length: total }, (_, i) => ({ day: String(i + 1), amount: map.get(i + 1) || 0 }))
  }, [month, dailyItems])

  const annualSeries = useMemo(
    () =>
      (annual?.months || []).map((m) => {
        const inc = toNumber(m.total_income)
        const exp = toNumber(m.total_expenses)
        return { label: shortMonthLabel(m.month), income: inc, expenses: exp, value: inc - exp }
      }),
    [annual],
  )

  const trendSeries = useMemo(
    () =>
      trend.map((t) => {
        const inc = toNumber(t.income)
        const exp = toNumber(t.expenses)
        return {
          label: t.short_label || shortMonthLabel(t.month),
          income: inc,
          expenses: exp,
          balance: toNumber(t.remaining_balance ?? inc - exp),
        }
      }),
    [trend],
  )

  const incomeMixData = useMemo(
    () => [
      { name: 'Regular income', value: regular },
      { name: 'Extra income', value: extra },
      { name: 'Lent money', value: lent },
      { name: 'Total income', value: income },
    ],
    [regular, extra, lent, income],
  )

  const expenseMixData = useMemo(
    () => [
      { name: 'Daily / extra expenses', value: dailyTotal },
      { name: 'Fixed expenses', value: fixedBilled },
      { name: 'Borrowed money', value: borrowed },
      { name: 'Total expenses', value: expenses },
    ],
    [dailyTotal, fixedBilled, borrowed, expenses],
  )

  const donutData = useMemo(
    () =>
      (monthly?.category_breakdown.expenses || []).map((c, i) => ({
        name: c.name,
        value: toNumber(c.amount),
        color: CHART_PALETTE[i % CHART_PALETTE.length],
      })),
    [monthly],
  )
  const donutTotal = donutData.reduce((s, d) => s + d.value, 0)

  const categoryRecords = useMemo<CategoryRecord[]>(() => {
    if (!categoryModal || !monthly) return []
    const rows: CategoryRecord[] = []
    for (const d of monthly.daily_expenses.items) {
      if (d.category_name === categoryModal) {
        rows.push({ key: `d-${d.id}`, date: d.expense_date, description: d.title, type: 'Daily expense', amount: toNumber(d.amount) })
      }
    }
    for (const b of monthly.fixed_expenses.items) {
      if (b.category_name === categoryModal) {
        for (const p of b.payments) {
          if ((p.payment_date || '').slice(0, 7) === month) {
            rows.push({
              key: `p-${b.id}-${p.id}`,
              date: p.payment_date,
              description: `${b.title} (fixed bill payment)`,
              type: 'Fixed expense',
              amount: toNumber(p.amount),
            })
          }
        }
      }
    }
    rows.sort((a, b) => b.date.localeCompare(a.date))
    return rows
  }, [categoryModal, monthly, month])

  /* ---------------------------------------------------------------- */
  /*  Transactions                                                    */
  /* ---------------------------------------------------------------- */
  const transactions = useMemo<TxRow[]>(() => {
    if (!monthly) return []
    const rows: TxRow[] = []
    const sameMonth = (d: string | null | undefined) => !!d && d.slice(0, 7) === month

    for (const inc of monthly.income.items) {
      rows.push({
        key: `income-${inc.id}`,
        date: inc.received_date,
        description: inc.title,
        category: inc.category_name || (inc.income_type === 'regular' ? 'Regular income' : 'Extra income'),
        type: 'Income',
        amount: toNumber(inc.amount),
        status: 'Received',
        notes: inc.description,
        editPath: `/income?month=${month}`,
        deletePath: `/income/${inc.id}`,
        canDelete: true,
        sourceId: inc.id,
      })
    }

    for (const d of monthly.daily_expenses.items) {
      rows.push({
        key: `daily-${d.id}`,
        date: d.expense_date,
        description: d.title,
        category: d.category_name || 'Daily expense',
        type: 'Expense',
        amount: toNumber(d.amount),
        status: 'Recorded',
        notes: d.notes,
        editPath: `/daily-expenses?month=${month}`,
        deletePath: `/daily-expenses/${d.id}`,
        canDelete: true,
        sourceId: d.id,
      })
    }

    for (const bill of monthly.fixed_expenses.items) {
      for (const p of bill.payments) {
        if (!sameMonth(p.payment_date)) continue
        const status = bill.status === 'paid' ? 'Paid' : bill.status === 'partially_paid' ? 'Partially paid' : 'Unpaid'
        rows.push({
          key: `fixed-${bill.id}-${p.id}`,
          date: p.payment_date,
          description: bill.title,
          category: bill.category_name || 'Fixed expense',
          type: 'Expense',
          amount: toNumber(p.amount),
          status,
          notes: p.notes || bill.notes,
          editPath: `/fixed-expenses?month=${month}`,
          deletePath: `/fixed-expenses/${bill.id}/payments/${p.id}`,
          canDelete: true,
          sourceId: p.id,
        })
      }
    }

    const pushLoan = (loan: Loan) => {
      if (!sameMonth(loan.loan_date)) return
      const isBorrowed = loan.loan_type === 'borrowed'
      rows.push({
        key: `loan-${loan.id}`,
        date: loan.loan_date,
        description: loan.person_name,
        category: isBorrowed ? 'Borrowed money' : 'Lent money',
        type: isBorrowed ? 'Borrowed' : 'Lent',
        amount: toNumber(loan.original_amount),
        status: loanStatusLabel(loan.status),
        notes: loan.description,
        editPath: isBorrowed ? '/borrowed' : '/lent',
        deletePath: `/loans/${loan.id}`,
        canDelete: true,
        sourceId: loan.id,
      })
    }
    monthly.borrowing.items.forEach(pushLoan)
    monthly.lending.items.forEach(pushLoan)

    for (const r of monthly.repayments.items) {
      rows.push({
        key: `repay-${r.id}`,
        date: r.transaction_date,
        description: `${r.person_name || 'Borrowed money'} — repayment`,
        category: 'Borrowed repayment',
        type: 'Repayment',
        amount: toNumber(r.amount),
        status: 'Recorded',
        notes: r.notes,
        editPath: '/borrowed',
        deletePath: `/loans/${r.loan_id}/transactions/${r.id}`,
        canDelete: true,
        sourceId: r.id,
      })
    }

    for (const r of monthly.receipts.items) {
      rows.push({
        key: `receipt-${r.id}`,
        date: r.transaction_date,
        description: `${r.person_name || 'Lent money'} — received back`,
        category: 'Lent receipt',
        type: 'Received back',
        amount: toNumber(r.amount),
        status: 'Recorded',
        notes: r.notes,
        editPath: '/lent',
        deletePath: `/loans/${r.loan_id}/transactions/${r.id}`,
        canDelete: true,
        sourceId: r.id,
      })
    }

    rows.sort((a, b) => (b.date || '').localeCompare(a.date || '') || b.key.localeCompare(a.key))
    return rows
  }, [monthly, month])

  const txCategories = useMemo(() => Array.from(new Set(transactions.map((t) => t.category))).sort(), [transactions])

  const filteredTx = useMemo(() => {
    const q = txSearch.trim().toLowerCase()
    return transactions.filter((t) => {
      if (txType && t.type !== txType) return false
      if (txCategory && t.category !== txCategory) return false
      if (txFrom && t.date < txFrom) return false
      if (txTo && t.date > txTo) return false
      if (q && !`${t.description} ${t.category} ${t.type} ${t.status} ${t.notes || ''}`.toLowerCase().includes(q)) return false
      return true
    })
  }, [transactions, txSearch, txType, txCategory, txFrom, txTo])

  const TX_PAGE_SIZE = 8
  const txPages = Math.max(1, Math.ceil(filteredTx.length / TX_PAGE_SIZE))
  const txSafePage = Math.min(txPage, txPages)
  const pagedTx = filteredTx.slice((txSafePage - 1) * TX_PAGE_SIZE, txSafePage * TX_PAGE_SIZE)

  const confirmDelete = async () => {
    if (!deleteRow) return
    setDeleting(true)
    try {
      await api(deleteRow.deletePath, { method: 'DELETE' })
      toast({ title: 'Transaction deleted', description: `${deleteRow.description} · ${money(deleteRow.amount)}`, tone: 'success' })
      setDeleteRow(null)
      setReloadKey((k) => k + 1)
    } catch (err) {
      toast({ title: 'Could not delete transaction', description: err instanceof Error ? err.message : 'Please try again.', tone: 'error' })
    } finally {
      setDeleting(false)
    }
  }

  /* ---------------------------------------------------------------- */
  /*  Smaller derived lists                                           */
  /* ---------------------------------------------------------------- */
  const upcomingBills = useMemo(
    () =>
      fixedBills
        .filter((b) => toNumber(b.remaining_amount) > 0)
        .sort((a, b) => (a.due_date || '').localeCompare(b.due_date || '')),
    [fixedBills],
  )

  const recentIncome = useMemo(
    () => [...incomeItems].sort((a, b) => (b.received_date || '').localeCompare(a.received_date || '')).slice(0, 5),
    [incomeItems],
  )

  const recentExpenses = useMemo(() => {
    const rows: Array<{ key: string; date: string; title: string; category: string; amount: number; kind: string }> = []
    for (const d of dailyItems) {
      rows.push({ key: `d-${d.id}`, date: d.expense_date, title: d.title, category: d.category_name || 'Daily', amount: toNumber(d.amount), kind: 'Daily' })
    }
    for (const bill of fixedBills) {
      for (const p of bill.payments) {
        if ((p.payment_date || '').slice(0, 7) !== month) continue
        rows.push({
          key: `f-${bill.id}-${p.id}`,
          date: p.payment_date,
          title: bill.title,
          category: bill.category_name || 'Fixed bill',
          amount: toNumber(p.amount),
          kind: 'Fixed',
        })
      }
    }
    return rows.sort((a, b) => b.date.localeCompare(a.date)).slice(0, 5)
  }, [dailyItems, fixedBills, month])

  const outstandingBorrowed = useMemo(
    () =>
      (monthly?.borrowing.items || [])
        .filter((l) => toNumber(l.outstanding_amount) > 0)
        .sort((a, b) => toNumber(b.outstanding_amount) - toNumber(a.outstanding_amount))
        .slice(0, 5),
    [monthly],
  )
  const outstandingLent = useMemo(
    () =>
      (monthly?.lending.items || [])
        .filter((l) => toNumber(l.outstanding_amount) > 0)
        .sort((a, b) => toNumber(b.outstanding_amount) - toNumber(a.outstanding_amount))
        .slice(0, 5),
    [monthly],
  )

  /* ---------------------------------------------------------------- */
  /*  Render guards                                                   */
  /* ---------------------------------------------------------------- */
  if (loading && !dashboard) {
    return (
      <div>
        <PageSkeleton />
      </div>
    )
  }

  if (error && !dashboard) {
    return (
      <div>
        <PageHeader title="Dashboard" subtitle="Your household money at a glance." />
        <ErrorBanner message={error} onRetry={() => setReloadKey((k) => k + 1)} />
      </div>
    )
  }

  if (!summary || !dashboard || !monthly) return null

  const firstName = (user?.full_name || '').split(' ')[0] || 'there'
  const today = new Date().toLocaleDateString('en-GB', { weekday: 'short', day: '2-digit', month: 'short', year: 'numeric' })

  const incomeDelta = delta(income, prevIncome)
  const expenseDelta = delta(expenses, prevExpenses)
  const remainingDelta = delta(remaining, prevRemaining)

  const incomeSpark = trend.map((t) => toNumber(t.income))
  const expenseSpark = trend.map((t) => toNumber(t.expenses))
  const balanceSpark = trend.map((t) => toNumber(t.remaining_balance ?? toNumber(t.income) - toNumber(t.expenses)))
  const dailySpark = dailySeries.map((d) => d.amount)

  return (
    <div className="space-y-6">
      {/* ------------------------------------------------------------ */}
      {/*  Hero / toolbar                                               */}
      {/* ------------------------------------------------------------ */}
      <div className="flex flex-col gap-4 xl:flex-row xl:items-end xl:justify-between">
        <div className="min-w-0">
          <div className="mb-1.5 flex flex-wrap items-center gap-2 text-[11px] font-semibold tracking-[0.12em] text-faint uppercase">
            <span>{dashboard.household_name}</span>
            <span className="h-1 w-1 rounded-full bg-faint" />
            <span className="normal-case tracking-normal">{today}</span>
          </div>
          <h1 className="text-[26px] leading-tight font-bold tracking-tight text-ink sm:text-[30px]">
            {greeting()}, {firstName}
          </h1>
          <p className="mt-1.5 text-sm text-muted">
            Here is your household money picture for <span className="font-semibold text-ink">{monthLabel(month)}</span>.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <MonthNav month={month} onChange={setMonth} />
          <Button variant="secondary" onClick={() => setReloadKey((k) => k + 1)} loading={refreshing} aria-label="Refresh dashboard">
            {!refreshing && <RefreshCw className="h-4 w-4" />}
            <span className="hidden sm:inline">Refresh</span>
          </Button>
          <Button onClick={() => navigate(`/income?month=${month}&add=1`)}>
            <Plus className="h-4 w-4" /> Add Income
          </Button>
          <Button variant="secondary" onClick={() => navigate(`/daily-expenses?month=${month}&add=1`)}>
            <Plus className="h-4 w-4" /> Add Expense
          </Button>
        </div>
      </div>

      {error && <ErrorBanner message={error} onRetry={() => setReloadKey((k) => k + 1)} />}

      <div className={cn('space-y-6 transition-opacity', refreshing && 'opacity-70')}>
        {/* ---------------------------------------------------------- */}
        {/*  Six summary cards                                         */}
        {/* ---------------------------------------------------------- */}
        <section aria-label="Monthly summary cards" className="min-w-0 grid gap-3 min-[520px]:grid-cols-2 lg:grid-cols-3">
          <SummaryCard
            label="Regular Income"
            value={money(regular)}
            title={`Regular income for ${monthLabel(month)}: ${money(regular)}`}
            icon={<Wallet className="h-4 w-4" />}
            hint="Regular salary or recurring income recorded this month"
            onClick={() => navigate(`/income?month=${month}`)}
          />
          <SummaryCard
            label="Extra Income"
            value={money(extra)}
            title={`Extra income for ${monthLabel(month)}: ${money(extra)}`}
            icon={<Banknote className="h-4 w-4" />}
            hint="One-off or extra income recorded this month"
            onClick={() => navigate(`/income?month=${month}`)}
          />
          <SummaryCard
            label="Lent Money"
            value={money(lent)}
            title={`Lent money for ${monthLabel(month)}: ${money(lent)}`}
            icon={<HandCoins className="h-4 w-4" />}
            hint="Original amount lent this month - included in total income"
            onClick={() => navigate('/lent')}
          />
          <SummaryCard
            label="Total Income"
            value={money(income)}
            title={`Total income for ${monthLabel(month)}: ${money(income)}`}
            icon={<Wallet className="h-4 w-4" />}
            hint={`${money(regular)} regular + ${money(extra)} extra + ${money(lent)} lent`}
            trend={incomeSpark}
            deltaText={incomeDelta.text}
            deltaDirection={incomeDelta.direction}
            onClick={() => navigate(`/income?month=${month}`)}
          />
          <SummaryCard
            label="Daily / Extra Expenses"
            value={money(dailyTotal)}
            title={`Daily and extra expenses: ${money(dailyTotal)}`}
            icon={<ShoppingBasket className="h-4 w-4" />}
            hint={`${dailyItems.length} ${dailyItems.length === 1 ? 'expense' : 'expenses'} recorded this month`}
            trend={dailySpark}
            onClick={() => navigate(`/daily-expenses?month=${month}`)}
          />
          <SummaryCard
            label="Fixed Expenses"
            value={money(fixedBilled)}
            title={`Fixed monthly expenses for ${monthLabel(month)}: ${money(fixedBilled)}`}
            icon={<CalendarDays className="h-4 w-4" />}
            hint={
              <>
                Monthly bills - Paid <span className="font-semibold text-ink">{money(fixedPaid)}</span> / Unpaid{' '}
                <span className="font-semibold text-ink">{money(summary.unpaid_fixed_bills)}</span>
              </>
            }
            progress={fixedBilled > 0 ? (fixedPaid / fixedBilled) * 100 : 0}
            onClick={() => navigate(`/fixed-expenses?month=${month}`)}
          />
          <SummaryCard
            label="Borrowed Money"
            value={money(borrowed)}
            title={`Borrowed money for ${monthLabel(month)}: ${money(borrowed)}`}
            icon={<HandCoins className="h-4 w-4" />}
            hint="Original amount borrowed this month - included in total expenses"
            onClick={() => navigate('/borrowed')}
          />
          <SummaryCard
            label="Total Expenses"
            value={money(expenses)}
            title={`Total expenses for ${monthLabel(month)}: ${money(expenses)}`}
            icon={<ReceiptText className="h-4 w-4" />}
            hint={`${money(dailyTotal)} daily + ${money(fixedBilled)} fixed + ${money(borrowed)} borrowed`}
            trend={expenseSpark}
            deltaText={expenseDelta.text}
            deltaDirection={expenseDelta.direction}
            onClick={() => navigate(`/reports?month=${month}`)}
          />
          <SummaryCard
            label="Remaining Balance"
            value={signedMoney(remaining)}
            title={`Remaining balance (total income - total expenses): ${signedMoney(remaining)}`}
            icon={<Scale className="h-4 w-4" />}
            hint="Total income - total expenses"
            trend={balanceSpark}
            deltaText={remainingDelta.text}
            deltaDirection={remainingDelta.direction}
            onClick={() => navigate(`/reports?month=${month}`)}
          />
        </section>

        {/* Outstanding borrowed and lent balances are shown separately */}
        <section aria-label="Outstanding balances" className="grid min-w-0 gap-3 min-[520px]:grid-cols-2">
          <div className="min-w-0 min-[520px]:col-span-2">
            <h2 className="text-sm font-bold tracking-tight text-ink">Outstanding Udhar</h2>
            <p className="mt-0.5 text-xs text-muted">
              Borrowed (you owe) and lent (owed to you) outstanding balances are tracked separately. Repayments and returns update
              these outstanding balances only and are never counted again as income or expenses.
            </p>
          </div>
          <SummaryCard
            label="Borrowed Outstanding"
            value={money(summary.borrowed_total_outstanding)}
            title={`Borrowed outstanding across all loans: ${money(summary.borrowed_total_outstanding)}`}
            icon={<HandCoins className="h-4 w-4" />}
            hint="Outstanding borrowed balance - repayments reduce this amount only"
            onClick={() => navigate('/borrowed')}
          />
          <SummaryCard
            label="Lent Outstanding"
            value={money(summary.lent_total_outstanding)}
            title={`Lent outstanding across all loans: ${money(summary.lent_total_outstanding)}`}
            icon={<Banknote className="h-4 w-4" />}
            hint="Outstanding lent balance - returns reduce this amount only"
            onClick={() => navigate('/lent')}
          />
        </section>

        {/* ---------------------------------------------------------- */}
        {/*  Charts                                                    */}
        {/* ---------------------------------------------------------- */}
        <section aria-label="Charts" className="min-w-0 grid gap-4 xl:grid-cols-3">
          <ChartCard
            title="Monthly income vs expenses"
            subtitle={`January - December ${month.slice(0, 4)} - total income includes lent money; total expenses include fixed bills and borrowed money (PKR)`}
            className="xl:col-span-2"
            empty={annualSeries.every((m) => m.income === 0 && m.expenses === 0)}
            emptyText={`No income or expenses recorded in ${month.slice(0, 4)} yet.`}
            minHeight={320}
          >
            <IncomeExpenseBarChart data={annualSeries} height={280} />
          </ChartCard>

          <ChartCard
            title="Income composition"
            subtitle={`${monthLabel(month)} - regular + extra + lent = total income`}
            empty={regular === 0 && extra === 0 && lent === 0}
            emptyText="No income or lent money recorded this month."
            minHeight={320}
          >
            <FixedVsExtraChart data={incomeMixData} height={210} />
            <div className="mt-3 space-y-2 border-t border-line pt-3 text-xs">
              <div className="flex items-center justify-between">
                <span className="text-muted">Regular income</span>
                <span className="font-semibold text-ink tabular-nums">{money(regular)}</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-muted">Extra income</span>
                <span className="font-semibold text-ink tabular-nums">{money(extra)}</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-muted">Lent money</span>
                <span className="font-semibold text-ink tabular-nums">{money(lent)}</span>
              </div>
              <div className="flex items-center justify-between border-t border-line pt-2">
                <span className="font-semibold text-ink">Total income</span>
                <span className="font-bold text-ink tabular-nums">{money(income)}</span>
              </div>
            </div>
          </ChartCard>

          <ChartCard
            title="Income, expenses & remaining balance trend"
            subtitle="Last 6 months - remaining balance = total income - total expenses"
            className="xl:col-span-2"
            empty={trendSeries.every((t) => t.income === 0 && t.expenses === 0 && t.balance === 0)}
            emptyText="No trend data for the last six months yet."
            minHeight={320}
          >
            <TrendLineChart data={trendSeries} height={280} />
          </ChartCard>

          <ChartCard
            title="Expense composition"
            subtitle={`${monthLabel(month)} - daily + fixed + borrowed = total expenses`}
            empty={dailyTotal === 0 && fixedBilled === 0 && borrowed === 0}
            emptyText="No daily, fixed or borrowed expenses recorded this month."
            minHeight={320}
          >
            <FixedVsExtraChart data={expenseMixData} height={210} />
            <div className="mt-3 space-y-2 border-t border-line pt-3 text-xs">
              <div className="flex items-center justify-between">
                <span className="text-muted">Daily / extra expenses</span>
                <span className="font-semibold text-ink tabular-nums">{money(dailyTotal)}</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-muted">Fixed expenses</span>
                <span className="font-semibold text-ink tabular-nums">{money(fixedBilled)}</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-muted">Borrowed money</span>
                <span className="font-semibold text-ink tabular-nums">{money(borrowed)}</span>
              </div>
              <div className="flex items-center justify-between border-t border-line pt-2">
                <span className="font-semibold text-ink">Total expenses</span>
                <span className="font-bold text-ink tabular-nums">{money(expenses)}</span>
              </div>
            </div>
          </ChartCard>

          <ChartCard
            title="Daily expense activity"
            subtitle={`Spending by day of month - ${monthLabel(month)}`}
            empty={dailyTotal === 0}
            emptyText="No daily expenses recorded in this month yet."
            minHeight={300}
          >
            <DailyActivityChart data={dailySeries} height={246} />
          </ChartCard>

          <ChartCard
            title="Expense distribution by category"
            subtitle="Daily expenses and fixed bill payments by category - click a slice to view records"
            className="xl:col-span-2"
            empty={donutData.length === 0}
            emptyText="No categorised expenses recorded this month."
            minHeight={320}
          >
            <ExpenseDonutChart data={donutData} total={donutTotal} onSelect={(name) => setCategoryModal(name)} height={210} />
          </ChartCard>

          <ChartCard
            title="Monthly remaining balance"
            subtitle={`Remaining balance = total income - total expenses for each month of ${month.slice(0, 4)} (includes lent and borrowed money)`}
            className="xl:col-span-3"
            empty={annualSeries.every((m) => m.income === 0 && m.expenses === 0 && m.value === 0)}
            emptyText={`No income or expenses recorded in ${month.slice(0, 4)} yet.`}
            minHeight={300}
          >
            <MonthlyRemainingBarChart data={annualSeries} height={246} />
          </ChartCard>
        </section>

        {/* ---------------------------------------------------------- */}
        {/*  Recent transactions + upcoming fixed bills                 */}
        {/* ---------------------------------------------------------- */}
        <section className="min-w-0 grid gap-4 xl:grid-cols-3">
          <Card
            title="Recent transactions"
            subtitle={`${monthLabel(month)} · all money movements in one place`}
            className="xl:col-span-2"
            padded={false}
            action={
              <span className="text-xs text-muted tabular-nums">{filteredTx.length} records</span>
            }
          >
            <div className="space-y-3 border-b border-line px-4 py-4 sm:px-5">
              <div className="grid gap-2 md:grid-cols-2 xl:grid-cols-4">
                <SearchInput
                  value={txSearch}
                  onChange={setTxSearch}
                  placeholder="Search description, category…"
                  className="md:col-span-2 xl:col-span-1"
                />
                <Select value={txType} onChange={(e) => setTxType(e.target.value)} aria-label="Filter by transaction type">
                  <option value="">All types</option>
                  {TX_TYPES.map((t) => (
                    <option key={t} value={t}>
                      {t}
                    </option>
                  ))}
                </Select>
                <Select value={txCategory} onChange={(e) => setTxCategory(e.target.value)} aria-label="Filter by category">
                  <option value="">All categories</option>
                  {txCategories.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </Select>
                <div className="grid grid-cols-2 gap-2">
                  <Input
                    type="date"
                    value={txFrom}
                    onChange={(e) => setTxFrom(e.target.value)}
                    aria-label="From date"
                    title="From date"
                    className="px-2.5 text-xs"
                  />
                  <Input
                    type="date"
                    value={txTo}
                    onChange={(e) => setTxTo(e.target.value)}
                    aria-label="To date"
                    title="To date"
                    className="px-2.5 text-xs"
                  />
                </div>
              </div>
              {(txSearch || txType || txCategory || txFrom || txTo) && (
                <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted">
                  <span>Active filters:</span>
                  {txType && <Badge tone="outline">{txType}</Badge>}
                  {txCategory && <Badge tone="outline">{txCategory}</Badge>}
                  {txFrom && <Badge tone="outline">From {formatDate(txFrom)}</Badge>}
                  {txTo && <Badge tone="outline">To {formatDate(txTo)}</Badge>}
                  {txSearch && <Badge tone="outline">“{txSearch}”</Badge>}
                  <button
                    type="button"
                    onClick={() => {
                      setTxSearch('')
                      setTxType('')
                      setTxCategory('')
                      setTxFrom('')
                      setTxTo('')
                    }}
                    className="cursor-pointer text-[11px] font-semibold text-ink underline underline-offset-2"
                  >
                    Clear all
                  </button>
                </div>
              )}
            </div>

            {filteredTx.length === 0 ? (
              <EmptyState
                title={transactions.length === 0 ? 'No transactions this month' : 'No transactions match your filters'}
                message={
                  transactions.length === 0
                    ? 'Add income or an expense to start building your monthly picture.'
                    : 'Try clearing or adjusting the search and filters.'
                }
                action={
                  transactions.length === 0 ? (
                    <Button size="sm" onClick={() => navigate(`/daily-expenses?month=${month}&add=1`)}>
                      <Plus className="h-4 w-4" /> Add expense
                    </Button>
                  ) : (
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => {
                        setTxSearch('')
                        setTxType('')
                        setTxCategory('')
                        setTxFrom('')
                        setTxTo('')
                      }}
                    >
                      Clear filters
                    </Button>
                  )
                }
              />
            ) : (
              <>
                {/* Desktop/tablet-safe table (scrolls below lg) */}
                <div className="table-scroll hidden min-w-0 md:block">
                  <table className="table-base min-w-[780px]">
                    <thead>
                      <tr>
                        <th>Date</th>
                        <th>Description</th>
                        <th>Category</th>
                        <th>Type</th>
                        <th className="text-right">Amount</th>
                        <th>Status</th>
                        <th className="text-right">Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {pagedTx.map((t) => (
                        <tr key={t.key}>
                          <td className="text-xs text-muted">{formatDate(t.date)}</td>
                          <td>
                            <button
                              type="button"
                              onClick={() => setDetailRow(t)}
                              className="max-w-[220px] cursor-pointer truncate text-left font-semibold text-ink hover:underline"
                              title={t.description}
                            >
                              {t.description}
                            </button>
                            {t.notes && <div className="max-w-[220px] truncate text-[11px] text-faint">{t.notes}</div>}
                          </td>
                          <td className="text-xs text-muted">{t.category}</td>
                          <td>
                            <Badge tone="outline" dot={false}>
                              {t.type}
                            </Badge>
                          </td>
                          <td
                            className={cn(
                              'text-right font-semibold tabular-nums',
                              t.type === 'Income' || t.type === 'Received back' || t.type === 'Borrowed'
                                ? 'text-ink'
                                : 'text-ink',
                            )}
                          >
                            {t.type === 'Income' || t.type === 'Lent' || t.type === 'Received back' ? '+' : t.type === 'Expense' || t.type === 'Borrowed' || t.type === 'Repayment' ? '−' : ''}
                            {money(t.amount)}
                          </td>
                          <td>
                            <Badge tone={badgeTone(t.status)}>{t.status}</Badge>
                          </td>
                          <td>
                            <div className="flex justify-end gap-1">
                              <button
                                type="button"
                                onClick={() => setDetailRow(t)}
                                className="inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-md border border-line bg-surface text-muted transition hover:bg-hover hover:text-ink"
                                title="View details"
                                aria-label={`View ${t.description}`}
                              >
                                <Eye className="h-3.5 w-3.5" />
                              </button>
                              <button
                                type="button"
                                onClick={() => navigate(t.editPath)}
                                className="inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-md border border-line bg-surface text-muted transition hover:bg-hover hover:text-ink"
                                title="Open in module"
                                aria-label={`Edit ${t.description}`}
                              >
                                <Pencil className="h-3.5 w-3.5" />
                              </button>
                              <button
                                type="button"
                                disabled={!t.canDelete}
                                onClick={() => setDeleteRow(t)}
                                className="inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-md border border-line bg-surface text-muted transition hover:bg-soft hover:text-ink disabled:cursor-not-allowed disabled:opacity-40"
                                title="Delete"
                                aria-label={`Delete ${t.description}`}
                              >
                                <Trash2 className="h-3.5 w-3.5" />
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {/* Mobile cards */}
                <div className="divide-y divide-line md:hidden">
                  {pagedTx.map((t) => (
                    <div key={t.key} className="px-4 py-3.5">
                      <div className="flex items-start justify-between gap-3">
                        <div className="min-w-0">
                          <button
                            type="button"
                            onClick={() => setDetailRow(t)}
                            className="block max-w-full cursor-pointer truncate text-left text-sm font-semibold text-ink"
                          >
                            {t.description}
                          </button>
                          <div className="mt-0.5 text-[11px] text-muted">
                            {formatDate(t.date)} · {t.category}
                          </div>
                        </div>
                        <div className="shrink-0 text-right text-sm font-bold text-ink tabular-nums">
                          {t.type === 'Income' || t.type === 'Lent' || t.type === 'Received back' ? '+' : t.type === 'Expense' || t.type === 'Borrowed' || t.type === 'Repayment' ? '−' : ''}
                          {money(t.amount)}
                        </div>
                      </div>
                      <div className="mt-2 flex flex-wrap items-center gap-1.5">
                        <Badge tone="outline" dot={false}>
                          {t.type}
                        </Badge>
                        <Badge tone={badgeTone(t.status)}>{t.status}</Badge>
                      </div>
                      <div className="mt-3 flex flex-wrap gap-1.5">
                        <Button size="sm" variant="secondary" onClick={() => setDetailRow(t)}>
                          <Eye className="h-3.5 w-3.5" /> View
                        </Button>
                        <Button size="sm" variant="secondary" onClick={() => navigate(t.editPath)}>
                          <Pencil className="h-3.5 w-3.5" /> Edit
                        </Button>
                        <Button size="sm" variant="secondary" disabled={!t.canDelete} onClick={() => setDeleteRow(t)}>
                          <Trash2 className="h-3.5 w-3.5" /> Delete
                        </Button>
                      </div>
                    </div>
                  ))}
                </div>

                <Pagination page={txSafePage} pageSize={TX_PAGE_SIZE} total={filteredTx.length} onChange={setTxPage} />
              </>
            )}
          </Card>

          {/* Upcoming fixed expenses */}
          <Card
            title="Upcoming fixed expenses"
            subtitle={`Unpaid bills for ${monthLabel(month)}`}
            padded={false}
            action={
              <Button size="sm" variant="secondary" onClick={() => navigate(`/fixed-expenses?month=${month}`)}>
                Manage
              </Button>
            }
          >
            {upcomingBills.length === 0 ? (
              <EmptyState
                title="All fixed bills are settled"
                message="No unpaid fixed bills remain for this month."
                className="py-10"
              />
            ) : (
              <ul className="divide-y divide-line">
                {upcomingBills.slice(0, 6).map((b) => {
                  const overdue = b.due_date && b.due_date < new Date().toISOString().slice(0, 10)
                  return (
                    <li key={b.id} className="flex items-start justify-between gap-3 px-5 py-3">
                      <div className="min-w-0">
                        <div className="truncate text-[13px] font-semibold text-ink">{b.title}</div>
                        <div className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-muted">
                          <span>{b.category_name || 'Fixed bill'}</span>
                          <span>·</span>
                          <span className="inline-flex items-center gap-1">
                            <Clock className="h-3 w-3" /> Due {formatDate(b.due_date)}
                          </span>
                        </div>
                        <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                          <Badge tone={b.status === 'partially_paid' ? 'outline' : 'gray'}>
                            {b.status === 'partially_paid' ? 'Partially paid' : 'Unpaid'}
                          </Badge>
                          {overdue && <Badge tone="outline" dot={false}>Overdue</Badge>}
                        </div>
                      </div>
                      <div className="shrink-0 text-right">
                        <div className="text-[13px] font-bold text-ink tabular-nums">{money(b.remaining_amount)}</div>
                        <div className="text-[10.5px] text-faint">remaining of {money(b.amount)}</div>
                      </div>
                    </li>
                  )
                })}
              </ul>
            )}
            {upcomingBills.length > 6 && (
              <div className="border-t border-line px-5 py-2.5 text-[11px] text-muted">
                +{upcomingBills.length - 6} more unpaid bills
              </div>
            )}
          </Card>
        </section>

        {/* ---------------------------------------------------------- */}
        {/*  Recent income / expenses / outstanding udhar               */}
        {/* ---------------------------------------------------------- */}
        <section className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          <Card
            title="Recent income"
            padded={false}
            action={
              <button type="button" onClick={() => navigate(`/income?month=${month}`)} className="inline-flex cursor-pointer items-center gap-1 text-[11px] font-semibold text-muted hover:text-ink">
                View all <ArrowRight className="h-3 w-3" />
              </button>
            }
          >
            {recentIncome.length === 0 ? (
              <EmptyState title="No income yet" message="Recorded income will appear here." className="py-8" />
            ) : (
              <ul className="divide-y divide-line">
                {recentIncome.map((inc) => (
                  <li key={inc.id} className="flex items-start justify-between gap-3 px-4 py-3">
                    <div className="min-w-0">
                      <div className="truncate text-[13px] font-semibold text-ink">{inc.title}</div>
                      <div className="mt-0.5 truncate text-[11px] text-muted">
                        {formatDate(inc.received_date)} · {inc.category_name || (inc.income_type === 'regular' ? 'Regular' : 'Extra')}
                      </div>
                    </div>
                    <div className="shrink-0 text-[13px] font-bold text-ink tabular-nums">+{money(inc.amount)}</div>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card
            title="Recent expenses"
            padded={false}
            action={
              <button type="button" onClick={() => navigate(`/daily-expenses?month=${month}`)} className="inline-flex cursor-pointer items-center gap-1 text-[11px] font-semibold text-muted hover:text-ink">
                View all <ArrowRight className="h-3 w-3" />
              </button>
            }
          >
            {recentExpenses.length === 0 ? (
              <EmptyState title="No expenses yet" message="Daily and fixed payments will appear here." className="py-8" />
            ) : (
              <ul className="divide-y divide-line">
                {recentExpenses.map((e) => (
                  <li key={e.key} className="flex items-start justify-between gap-3 px-4 py-3">
                    <div className="min-w-0">
                      <div className="truncate text-[13px] font-semibold text-ink">{e.title}</div>
                      <div className="mt-0.5 truncate text-[11px] text-muted">
                        {formatDate(e.date)} · {e.kind} · {e.category}
                      </div>
                    </div>
                    <div className="shrink-0 text-[13px] font-bold text-ink tabular-nums">−{money(e.amount)}</div>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card
            title="Outstanding borrowed"
            subtitle="Money you owe"
            padded={false}
            action={
              <button type="button" onClick={() => navigate('/borrowed')} className="inline-flex cursor-pointer items-center gap-1 text-[11px] font-semibold text-muted hover:text-ink">
                Open <ArrowRight className="h-3 w-3" />
              </button>
            }
          >
            {outstandingBorrowed.length === 0 ? (
              <EmptyState title="Nothing outstanding" message="You have no borrowed money outstanding." className="py-8" />
            ) : (
              <ul className="divide-y divide-line">
                {outstandingBorrowed.map((l) => (
                  <li key={l.id} className="flex items-start justify-between gap-3 px-4 py-3">
                    <div className="min-w-0">
                      <div className="truncate text-[13px] font-semibold text-ink">{l.person_name}</div>
                      <div className="mt-0.5 text-[11px] text-muted">{formatDate(l.loan_date)} · {loanStatusLabel(l.status)}</div>
                    </div>
                    <div className="shrink-0 text-right">
                      <div className="text-[13px] font-bold text-ink tabular-nums">{money(l.outstanding_amount)}</div>
                      <div className="text-[10.5px] text-faint">of {money(l.original_amount)}</div>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card
            title="Outstanding lent"
            subtitle="Money owed to you"
            padded={false}
            action={
              <button type="button" onClick={() => navigate('/lent')} className="inline-flex cursor-pointer items-center gap-1 text-[11px] font-semibold text-muted hover:text-ink">
                Open <ArrowRight className="h-3 w-3" />
              </button>
            }
          >
            {outstandingLent.length === 0 ? (
              <EmptyState title="Nothing outstanding" message="You have no lent money outstanding." className="py-8" />
            ) : (
              <ul className="divide-y divide-line">
                {outstandingLent.map((l) => (
                  <li key={l.id} className="flex items-start justify-between gap-3 px-4 py-3">
                    <div className="min-w-0">
                      <div className="truncate text-[13px] font-semibold text-ink">{l.person_name}</div>
                      <div className="mt-0.5 text-[11px] text-muted">{formatDate(l.loan_date)} · {loanStatusLabel(l.status)}</div>
                    </div>
                    <div className="shrink-0 text-right">
                      <div className="text-[13px] font-bold text-ink tabular-nums">{money(l.outstanding_amount)}</div>
                      <div className="text-[10.5px] text-faint">of {money(l.original_amount)}</div>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </section>

        {/* ---------------------------------------------------------- */}
        {/*  Monthly summary                                            */}
        {/* ---------------------------------------------------------- */}
        <Card
          title="Monthly summary"
          subtitle={`How ${monthLabel(month)} adds up - total income minus total expenses = remaining balance`}
          action={
            <Button size="sm" variant="secondary" onClick={() => navigate(`/reports?month=${month}`)}>
              <Banknote className="h-4 w-4" /> Open full report
            </Button>
          }
        >
          <dl className="grid gap-x-8 gap-y-4 sm:grid-cols-2 xl:grid-cols-3">
            <div className="flex items-baseline justify-between gap-3 border-b border-line pb-3">
              <dt className="text-xs text-muted">Opening balance</dt>
              <dd className="text-right text-sm font-semibold text-ink tabular-nums">
                {summary.opening_balance_configured ? (
                  money(summary.opening_balance)
                ) : (
                  <button type="button" onClick={() => navigate('/settings')} className="cursor-pointer text-xs font-semibold underline underline-offset-2">
                    Not set - configure
                  </button>
                )}
              </dd>
            </div>
            <div className="flex items-baseline justify-between gap-3 border-b border-line pb-3">
              <dt className="text-xs text-muted">Month opening balance</dt>
              <dd className="text-sm font-semibold text-ink tabular-nums">{money(summary.month_opening_balance)}</dd>
            </div>
            <div className="flex items-baseline justify-between gap-3 border-b border-line pb-3">
              <dt className="text-xs text-muted">Regular income</dt>
              <dd className="text-sm font-semibold text-ink tabular-nums">{money(regular)}</dd>
            </div>
            <div className="flex items-baseline justify-between gap-3 border-b border-line pb-3">
              <dt className="text-xs text-muted">Extra income</dt>
              <dd className="text-sm font-semibold text-ink tabular-nums">{money(extra)}</dd>
            </div>
            <div className="flex items-baseline justify-between gap-3 border-b border-line pb-3">
              <dt className="text-xs text-muted">Lent money</dt>
              <dd className="text-sm font-semibold text-ink tabular-nums">{money(lent)}</dd>
            </div>
            <div className="flex items-baseline justify-between gap-3 border-b border-line pb-3">
              <dt className="text-xs font-semibold text-ink">Total income</dt>
              <dd className="text-sm font-bold text-ink tabular-nums">{money(income)}</dd>
            </div>
            <div className="flex items-baseline justify-between gap-3 border-b border-line pb-3">
              <dt className="text-xs text-muted">Daily / extra expenses</dt>
              <dd className="text-sm font-semibold text-ink tabular-nums">{money(dailyTotal)}</dd>
            </div>
            <div className="flex items-baseline justify-between gap-3 border-b border-line pb-3">
              <dt className="text-xs text-muted">Fixed expenses (monthly bills)</dt>
              <dd className="text-sm font-semibold text-ink tabular-nums">{money(fixedBilled)}</dd>
            </div>
            <div className="flex items-baseline justify-between gap-3 border-b border-line pb-3">
              <dt className="text-xs text-muted">Borrowed money</dt>
              <dd className="text-sm font-semibold text-ink tabular-nums">{money(borrowed)}</dd>
            </div>
            <div className="flex items-baseline justify-between gap-3 border-b border-line pb-3">
              <dt className="text-xs font-semibold text-ink">Total expenses</dt>
              <dd className="text-sm font-bold text-ink tabular-nums">{money(expenses)}</dd>
            </div>
            <div className="flex items-baseline justify-between gap-3 border-b border-line pb-3">
              <dt className="text-xs font-semibold text-ink">Remaining balance</dt>
              <dd className="text-sm font-bold text-ink tabular-nums">{signedMoney(remaining)}</dd>
            </div>
            <div className="flex items-baseline justify-between gap-3 border-b border-line pb-3">
              <dt className="text-xs text-muted">
                Borrowed repayments made
                <span className="block text-[10.5px] text-faint">Separate - updates outstanding only, not a new expense</span>
              </dt>
              <dd className="text-sm font-semibold text-ink tabular-nums">{money(summary.borrowing_repayments_made)}</dd>
            </div>
            <div className="flex items-baseline justify-between gap-3 border-b border-line pb-3">
              <dt className="text-xs text-muted">
                Lent receipts received
                <span className="block text-[10.5px] text-faint">Separate - updates outstanding only, not new income</span>
              </dt>
              <dd className="text-sm font-semibold text-ink tabular-nums">{money(summary.lending_receipts_received)}</dd>
            </div>
            <div className="flex items-baseline justify-between gap-3 border-b border-line pb-3">
              <dt className="text-xs text-muted">Borrowed outstanding</dt>
              <dd className="text-sm font-semibold text-ink tabular-nums">{money(summary.borrowed_total_outstanding)}</dd>
            </div>
            <div className="flex items-baseline justify-between gap-3 border-b border-line pb-3">
              <dt className="text-xs text-muted">Lent outstanding</dt>
              <dd className="text-sm font-semibold text-ink tabular-nums">{money(summary.lent_total_outstanding)}</dd>
            </div>
            <div className="flex items-baseline justify-between gap-3 border-b border-line pb-3">
              <dt className="text-xs text-muted">
                Available balance
                <span className="block text-[10.5px] text-faint">Opening balance + cumulative remaining balance</span>
              </dt>
              <dd className="text-sm font-bold text-ink tabular-nums">
                {summary.available_balance !== null ? (
                  money(summary.available_balance)
                ) : (
                  <span className="text-xs font-medium text-muted">Not configured</span>
                )}
              </dd>
            </div>
            <div className="flex items-baseline justify-between gap-3 border-b border-line pb-3">
              <dt className="text-xs text-muted">
                Closing balance
                <span className="block text-[10.5px] text-faint">Month opening + remaining balance</span>
              </dt>
              <dd className="text-sm font-semibold text-ink tabular-nums">{money(summary.closing_cash_balance)}</dd>
            </div>
          </dl>
        </Card>
      </div>

      {/* ------------------------------------------------------------ */}
      {/*  Category records modal                                       */}
      {/* ------------------------------------------------------------ */}
      <Modal
        open={categoryModal !== null}
        onClose={() => setCategoryModal(null)}
        title={categoryModal ? `${categoryModal} — expense records` : 'Expense records'}
        subtitle={`${monthLabel(month)} · ${categoryRecords.length} ${categoryRecords.length === 1 ? 'record' : 'records'}`}
        size="lg"
        footer={
          <>
            <Button variant="secondary" onClick={() => setCategoryModal(null)}>
              Close
            </Button>
            <Button
              onClick={() => {
                const cat = categoryModal
                setCategoryModal(null)
                if (cat) navigate(`/reports?month=${month}&category=${encodeURIComponent(cat)}`)
              }}
            >
              Open in reports <ArrowRight className="h-4 w-4" />
            </Button>
          </>
        }
      >
        {categoryRecords.length === 0 ? (
          <EmptyState title="No individual records found" message="The category total comes from records that may have moved between months." />
        ) : (
          <div className="overflow-hidden rounded-lg border border-line">
            <ul className="divide-y divide-line md:hidden">
              {categoryRecords.map((r) => (
                <li key={r.key} className="flex items-start justify-between gap-3 p-3">
                  <div className="min-w-0 flex-1">
                    <div className="font-medium break-words text-ink">{r.description}</div>
                    <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-muted">
                      <span>{formatDate(r.date)}</span>
                      <span aria-hidden="true">·</span>
                      <span>{r.type}</span>
                    </div>
                  </div>
                  <div className="shrink-0 text-right font-semibold break-words text-ink tabular-nums">{money(r.amount)}</div>
                </li>
              ))}
            </ul>
            <div className="table-scroll hidden md:block">
              <table className="table-base min-w-[560px]">
                <thead>
                  <tr>
                    <th>Date</th>
                    <th>Description</th>
                    <th>Type</th>
                    <th className="text-right">Amount</th>
                  </tr>
                </thead>
                <tbody>
                  {categoryRecords.map((r) => (
                    <tr key={r.key}>
                      <td className="text-xs text-muted">{formatDate(r.date)}</td>
                      <td className="break-words font-medium text-ink">{r.description}</td>
                      <td className="text-xs text-muted">{r.type}</td>
                      <td className="text-right font-semibold text-ink tabular-nums">{money(r.amount)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </Modal>

      {/* ------------------------------------------------------------ */}
      {/*  Transaction detail modal                                     */}
      {/* ------------------------------------------------------------ */}
      <Modal
        open={detailRow !== null}
        onClose={() => setDetailRow(null)}
        title="Transaction details"
        subtitle={detailRow ? `${detailRow.type} · ${formatDate(detailRow.date)}` : undefined}
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setDetailRow(null)}>
              Close
            </Button>
            {detailRow && (
              <>
                <Button
                  variant="secondary"
                  onClick={() => {
                    const path = detailRow.editPath
                    setDetailRow(null)
                    navigate(path)
                  }}
                >
                  <Pencil className="h-4 w-4" /> Open module
                </Button>
                <Button
                  onClick={() => {
                    const row = detailRow
                    setDetailRow(null)
                    setDeleteRow(row)
                  }}
                >
                  <Trash2 className="h-4 w-4" /> Delete
                </Button>
              </>
            )}
          </>
        }
      >
        {detailRow && (
          <dl className="space-y-3 text-sm">
            <div className="flex justify-between gap-4">
              <dt className="text-muted">Description</dt>
              <dd className="text-right font-semibold text-ink">{detailRow.description}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-muted">Amount</dt>
              <dd className="text-right font-bold text-ink tabular-nums">{money(detailRow.amount)}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-muted">Date</dt>
              <dd className="text-right font-medium text-ink">{formatDate(detailRow.date)}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-muted">Category</dt>
              <dd className="text-right font-medium text-ink">{detailRow.category}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-muted">Type</dt>
              <dd className="text-right">
                <Badge tone="outline" dot={false}>
                  {detailRow.type}
                </Badge>
              </dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-muted">Status</dt>
              <dd className="text-right">
                <Badge tone={badgeTone(detailRow.status)}>{detailRow.status}</Badge>
              </dd>
            </div>
            {detailRow.notes && (
              <div className="border-t border-line pt-3">
                <dt className="text-muted">Notes</dt>
                <dd className="mt-1 leading-relaxed text-ink">{detailRow.notes}</dd>
              </div>
            )}
            <div className="border-t border-line pt-3 text-[11px] text-faint">
              Record reference: {detailRow.key}
            </div>
          </dl>
        )}
      </Modal>

      {/* ------------------------------------------------------------ */}
      {/*  Delete confirmation                                          */}
      {/* ------------------------------------------------------------ */}
      <ConfirmDialog
        open={deleteRow !== null}
        title="Delete transaction?"
        message={
          deleteRow ? (
            <>
              This will permanently remove <strong className="text-ink">{deleteRow.description}</strong> ({deleteRow.type},{' '}
              {money(deleteRow.amount)}) from {formatDate(deleteRow.date)}. Monthly totals and reports will be recalculated.
              {deleteRow.key.startsWith('loan-') && (
                <span className="mt-2 block text-xs text-muted">
                  Loans with recorded repayments or receipts cannot be deleted until those transactions are removed.
                </span>
              )}
            </>
          ) : (
            ''
          )
        }
        confirmLabel="Delete transaction"
        loading={deleting}
        onConfirm={confirmDelete}
        onCancel={() => {
          if (!deleting) setDeleteRow(null)
        }}
      />
    </div>
  )
}
