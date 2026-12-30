import { useCallback, useEffect, useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { CalendarDays, Download, Pencil, Plus, Receipt, Trash2, TrendingDown } from 'lucide-react'
import { api } from '../../api'
import { useToast } from '../../context/ToastContext'
import { currentMonth, formatDate, money, monthLabel, toNumber, todayISO } from '../../utils/format'
import MonthNav from '../../components/MonthNav'
import { ChartCard, DailyActivityChart } from '../../components/charts'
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
  SearchInput,
  Select,
  SummaryTile,
  Textarea,
} from '../../components/ui'

interface DailyItem {
  id: number
  title: string
  amount: string
  expense_date: string
  category_id: number
  category_name: string | null
  notes: string | null
}

interface Category {
  id: number
  name: string
  is_active?: boolean
}

const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']

function monthParts(month: string): { year: number; m: number } {
  const [y, m] = month.split('-').map(Number)
  return { year: y, m }
}

function compactMoney(value: number): string {
  if (value >= 100000) return `Rs. ${(value / 1000).toFixed(0)}k`
  if (value >= 1000) return `Rs. ${(value / 1000).toFixed(1)}k`
  return `Rs. ${Math.round(value).toLocaleString('en-PK')}`
}

function csvCell(value: string | number): string {
  const s = String(value)
  return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
}

export default function DailyExpensesPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const navigate = useNavigate()
  const { toast } = useToast()
  const month = searchParams.get('month') || currentMonth()

  const [items, setItems] = useState<DailyItem[]>([])
  const [totals, setTotals] = useState({ month: '0.00', filtered: '0.00', week: '0.00', today: '0.00' })
  const [categories, setCategories] = useState<Category[]>([])
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState('')

  const [search, setSearch] = useState('')
  const [categoryFilter, setCategoryFilter] = useState('all')
  const [dateFilter, setDateFilter] = useState<string>('')

  const [open, setOpen] = useState(false)
  const [editId, setEditId] = useState<number | null>(null)
  const [form, setForm] = useState({
    title: '',
    amount: '',
    expense_date: todayISO(),
    category_id: '',
    notes: '',
  })
  const [formError, setFormError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [delItem, setDelItem] = useState<DailyItem | null>(null)
  const [deleting, setDeleting] = useState(false)

  const { year, m } = monthParts(month)
  const daysInMonth = new Date(year, m, 0).getDate()
  const firstWeekday = new Date(year, m - 1, 1).getDay()

  const setMonth = (next: string) => {
    if (!next) return
    setDateFilter('')
    setSearchParams({ month: next }, { replace: true })
  }

  const load = useCallback(
    async (quiet = false) => {
      if (!quiet) setRefreshing(true)
      try {
        const data = await api<{
          items: DailyItem[]
          total: number
          totals: typeof totals
        }>(`/daily-expenses?month=${encodeURIComponent(month)}&page_size=200`)
        setItems(data.items || [])
        if (data.totals) setTotals(data.totals)
        setError('')
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Could not load daily expenses.')
      } finally {
        setRefreshing(false)
        setLoading(false)
      }
    },
    [month],
  )

  useEffect(() => {
    void load()
  }, [load])

  useEffect(() => {
    api<{ expense_daily: Category[] }>('/categories')
      .then((c) => setCategories((c.expense_daily || []).filter((x) => x.is_active !== false)))
      .catch(() => {})
  }, [])

  const openAdd = useCallback(
    (date?: string) => {
      setEditId(null)
      setForm({
        title: '',
        amount: '',
        expense_date: date || (month === currentMonth() ? todayISO() : `${month}-01`),
        category_id: '',
        notes: '',
      })
      setFormError('')
      setOpen(true)
    },
    [month],
  )

  useEffect(() => {
    if (searchParams.get('add') === '1') {
      openAdd()
      const next = new URLSearchParams(searchParams)
      next.delete('add')
      setSearchParams(next, { replace: true })
    }
  }, [searchParams, setSearchParams, openAdd])

  const openEdit = (it: DailyItem) => {
    setEditId(it.id)
    setForm({
      title: it.title,
      amount: it.amount,
      expense_date: it.expense_date,
      category_id: String(it.category_id),
      notes: it.notes || '',
    })
    setFormError('')
    setOpen(true)
  }

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setFormError('')
    if (!form.title.trim()) return setFormError('Enter a title for this expense.')
    if (!(toNumber(form.amount) > 0)) return setFormError('Enter an amount greater than zero.')
    if (!form.expense_date) return setFormError('Select the expense date.')
    if (!form.category_id) return setFormError('Select a daily expense category.')
    setSubmitting(true)
    try {
      const body = {
        title: form.title.trim(),
        amount: form.amount.trim(),
        expense_date: form.expense_date,
        category_id: Number(form.category_id),
        notes: form.notes.trim() || null,
      }
      if (editId) {
        await api(`/daily-expenses/${editId}`, { method: 'PUT', body })
        toast({ title: 'Expense updated', description: `${form.title.trim()} · ${money(form.amount)}`, tone: 'success' })
      } else {
        await api('/daily-expenses', { method: 'POST', body })
        toast({ title: 'Expense added', description: `${form.title.trim()} · ${money(form.amount)}`, tone: 'success' })
      }
      setOpen(false)
      setEditId(null)
      const targetMonth = form.expense_date.slice(0, 7)
      if (targetMonth !== month) {
        setDateFilter('')
        setMonth(targetMonth)
      } else {
        await load(true)
      }
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Could not save the expense.')
    } finally {
      setSubmitting(false)
    }
  }

  const confirmDelete = async () => {
    if (!delItem) return
    setDeleting(true)
    try {
      await api(`/daily-expenses/${delItem.id}`, { method: 'DELETE' })
      toast({ title: 'Expense deleted', description: `${delItem.title} · ${money(delItem.amount)}`, tone: 'success' })
      setDelItem(null)
      if (dateFilter === delItem.expense_date) setDateFilter('')
      await load(true)
    } catch (err) {
      toast({ title: 'Could not delete expense', description: err instanceof Error ? err.message : 'Please try again.', tone: 'error' })
    } finally {
      setDeleting(false)
    }
  }

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    return items.filter((it) => {
      if (dateFilter && it.expense_date !== dateFilter) return false
      if (categoryFilter !== 'all' && String(it.category_id) !== categoryFilter) return false
      if (q && !`${it.title} ${it.category_name || ''} ${it.notes || ''}`.toLowerCase().includes(q)) return false
      return true
    })
  }, [items, search, categoryFilter, dateFilter])

  const filteredTotal = useMemo(
    () => filtered.reduce((sum, it) => sum + toNumber(it.amount), 0),
    [filtered],
  )

  const chartData = useMemo(() => {
    const byDay = new Map<string, number>()
    for (const it of items) byDay.set(it.expense_date, (byDay.get(it.expense_date) || 0) + toNumber(it.amount))
    return Array.from({ length: daysInMonth }, (_, i) => {
      const d = String(i + 1).padStart(2, '0')
      return { day: d, amount: Math.round((byDay.get(`${month}-${d}`) || 0) * 100) / 100 }
    })
  }, [items, month, daysInMonth])

  const byDate = useMemo(() => {
    const map = new Map<string, number>()
    for (const it of items) map.set(it.expense_date, (map.get(it.expense_date) || 0) + toNumber(it.amount))
    return map
  }, [items])

  const itemCategories = useMemo(() => {
    const seen = new Map<string, string>()
    for (const it of items) if (it.category_name) seen.set(String(it.category_id), it.category_name)
    return Array.from(seen.entries())
  }, [items])

  const filteredAvg = filtered.length > 0 ? filteredTotal / new Set(filtered.map((i) => i.expense_date)).size : 0

  const exportCsv = () => {
    if (filtered.length === 0) {
      toast({ title: 'Nothing to export', description: 'No daily expenses match the current filters.', tone: 'info' })
      return
    }
    const rows = [
      ['Date', 'Title', 'Category', 'Notes', 'Amount (PKR)'],
      ...filtered.map((it) => [
        it.expense_date,
        it.title,
        it.category_name || '',
        it.notes || '',
        toNumber(it.amount).toFixed(2),
      ]),
    ]
    const csv = '\uFEFF' + rows.map((r) => r.map(csvCell).join(',')).join('\r\n')
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `daily-expenses-${month}.csv`
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
    toast({
      title: 'Export ready',
      description: `Downloaded ${filtered.length} ${filtered.length === 1 ? 'entry' : 'entries'} for ${monthLabel(month)}.`,
      tone: 'success',
    })
  }

  if (loading) {
    return (
      <div>
        <PageHeader eyebrow="Day-to-day spending" title="Daily & Extra Expenses" subtitle="Everyday spending, calendar view, chart and export." />
        <PageSkeleton />
      </div>
    )
  }

  const selectedDayNum = dateFilter ? Number(dateFilter.slice(8, 10)) : null

  return (
    <div>
      <PageHeader
        eyebrow="Day-to-day spending"
        title="Daily & Extra Expenses"
        subtitle={`Everyday and one-off spending for ${monthLabel(month)}. Total expenses = daily / extra expenses + fixed monthly bills + borrowed money.`}
        actions={
          <>
            <MonthNav month={month} onChange={setMonth} />
            <Button variant="secondary" onClick={exportCsv}>
              <Download className="h-4 w-4" /> Export CSV
            </Button>
            <Button onClick={() => openAdd()}>
              <Plus className="h-4 w-4" /> Add expense
            </Button>
          </>
        }
      />

      {error && (
        <div className="mb-5">
          <ErrorBanner message={error} onRetry={() => void load()} />
        </div>
      )}

      <section className="mb-5 grid gap-3 min-[520px]:grid-cols-2 lg:grid-cols-4" aria-label="Daily expense summary">
        <SummaryTile
          label="This month"
          value={money(totals.month)}
          hint={`${monthLabel(month)} · ${items.length} ${items.length === 1 ? 'entry' : 'entries'}`}
          icon={<Receipt className="h-4 w-4" />}
        />
        <SummaryTile
          label="Today"
          value={money(totals.today)}
          hint="Daily spending recorded today"
          icon={<CalendarDays className="h-4 w-4" />}
        />
        <SummaryTile
          label="Last 7 days"
          value={money(totals.week)}
          hint="Rolling week ending today"
          icon={<TrendingDown className="h-4 w-4" />}
        />
        <SummaryTile
          label="Filtered total"
          value={money(filteredTotal)}
          hint={
            filtered.length === 0
              ? 'No matching entries'
              : `${filtered.length} matching · avg ${money(filteredAvg)} per active day`
          }
          icon={<Receipt className="h-4 w-4" />}
        />
      </section>

      <div className="mb-5 grid gap-5 xl:grid-cols-[minmax(0,1fr)_360px]">
        <ChartCard
          title="Daily spending activity"
          subtitle={`Amount spent on each day of ${monthLabel(month)}`}
          empty={items.length === 0}
          emptyText="Add daily expenses for this month to see the daily activity chart."
          minHeight={292}
        >
          <DailyActivityChart data={chartData} height={240} />
        </ChartCard>

        {/* Calendar */}
        <Card
          title={monthLabel(month)}
          subtitle={dateFilter ? `Showing ${formatDate(dateFilter)} — click again to clear` : 'Click a day to filter the list below'}
          action={
            dateFilter ? (
              <button
                type="button"
                onClick={() => setDateFilter('')}
                className="cursor-pointer text-[11px] font-semibold text-muted underline-offset-2 hover:text-ink hover:underline"
              >
                Clear day
              </button>
            ) : undefined
          }
        >
          <div className="grid grid-cols-7 gap-1" role="grid" aria-label={`Calendar for ${monthLabel(month)}`}>
            {WEEKDAYS.map((d) => (
              <div key={d} className="pb-1 text-center text-[10px] font-semibold tracking-wide text-faint uppercase" role="columnheader">
                {d}
              </div>
            ))}
            {Array.from({ length: firstWeekday }).map((_, i) => (
              <div key={`blank-${i}`} aria-hidden="true" />
            ))}
            {Array.from({ length: daysInMonth }, (_, i) => {
              const day = i + 1
              const iso = `${month}-${String(day).padStart(2, '0')}`
              const amount = byDate.get(iso) || 0
              const isSelected = dateFilter === iso
              const hasSpend = amount > 0
              return (
                <button
                  key={iso}
                  type="button"
                  onClick={() => setDateFilter(isSelected ? '' : iso)}
                  aria-pressed={isSelected}
                  aria-label={`${formatDate(iso)}${hasSpend ? `, spent ${money(amount)}` : ', no spending'}`}
                  title={hasSpend ? `${formatDate(iso)} · ${money(amount)}` : formatDate(iso)}
                  className={`flex min-h-[50px] min-w-0 cursor-pointer flex-col items-center justify-start gap-0.5 rounded-lg border px-0.5 py-1.5 text-center transition ${
                    isSelected
                      ? 'border-brand bg-brand text-brand-ink'
                      : hasSpend
                        ? 'border-line bg-panel text-ink hover:border-brand/40 hover:bg-hover'
                        : 'border-transparent text-muted hover:border-line hover:bg-hover'
                  }`}
                >
                  <span className={`text-xs font-semibold tabular-nums ${isSelected ? '' : 'text-ink'}`}>{day}</span>
                  {hasSpend && (
                    <span className={`max-w-full truncate text-[9px] leading-tight font-medium tabular-nums ${isSelected ? 'opacity-90' : 'text-muted'}`}>
                      {compactMoney(amount)}
                    </span>
                  )}
                </button>
              )
            })}
          </div>
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3 text-[11px] text-muted">
            <span>{dateFilter ? `Selected day: ${money(byDate.get(dateFilter) || 0)}` : `Days with spending: ${new Set(items.map((i) => i.expense_date)).size} of ${daysInMonth}`}</span>
            {selectedDayNum !== null && (
              <button
                type="button"
                onClick={() => openAdd(dateFilter)}
                className="cursor-pointer font-semibold text-ink underline-offset-2 hover:underline"
              >
                Add expense on this day
              </button>
            )}
          </div>
        </Card>
      </div>

      <Card padded={false}>
        <div className="flex flex-wrap items-center gap-3 border-b border-line px-4 py-4 sm:px-5">
          <SearchInput value={search} onChange={setSearch} placeholder="Search title, category or notes…" className="w-full sm:w-72" />
          <Select
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            aria-label="Filter by category"
            className="h-11 w-full text-xs sm:h-9 sm:w-auto sm:min-w-[150px]"
          >
            <option value="all">All categories</option>
            {itemCategories.map(([id, name]) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </Select>
          {dateFilter && (
            <button
              type="button"
              onClick={() => setDateFilter('')}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-brand bg-brand px-2.5 py-1.5 text-[11px] font-semibold text-brand-ink"
            >
              {formatDate(dateFilter)} · clear
            </button>
          )}
          <div className="ml-auto text-xs text-muted">
            {refreshing ? 'Refreshing…' : `${filtered.length} of ${items.length} shown`}
          </div>
        </div>

        {filtered.length === 0 ? (
          <EmptyState
            icon={<Receipt className="h-5 w-5" />}
            title={items.length === 0 ? `No daily expenses for ${monthLabel(month)}` : 'No expenses match your filters'}
            message={
              items.length === 0
                ? 'Record groceries, transport, food, bills or other day-to-day spending to track where your money goes.'
                : 'Try clearing the selected day, category or search.'
            }
            action={
              items.length === 0 ? (
                <Button onClick={() => openAdd()}>
                  <Plus className="h-4 w-4" /> Add daily expense
                </Button>
              ) : (
                <Button
                  variant="secondary"
                  onClick={() => {
                    setSearch('')
                    setCategoryFilter('all')
                    setDateFilter('')
                  }}
                >
                  Clear filters
                </Button>
              )
            }
          />
        ) : (
          <>
            <div className="divide-y divide-line md:hidden">
              {filtered.map((it) => (
                <article key={it.id} className="min-w-0 p-4">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0 flex-1">
                      <h3 className="font-semibold break-words text-ink">{it.title}</h3>
                      {it.notes && <p className="mt-0.5 line-clamp-2 text-xs break-words text-faint">{it.notes}</p>}
                    </div>
                    <div className="shrink-0 text-right font-bold text-ink tabular-nums">{money(it.amount)}</div>
                  </div>
                  <div className="mt-2 flex flex-wrap items-center gap-1.5 text-xs text-muted">
                    <Badge tone="outline" dot={false}>
                      {it.category_name || 'Uncategorised'}
                    </Badge>
                    <span>{formatDate(it.expense_date)}</span>
                  </div>
                  <div className="mt-3 flex flex-wrap justify-end gap-2 border-t border-line pt-3">
                    <Button size="sm" variant="secondary" onClick={() => openEdit(it)} aria-label={`Edit ${it.title}`}>
                      <Pencil className="h-3.5 w-3.5" /> Edit
                    </Button>
                    <Button size="sm" variant="secondary" onClick={() => setDelItem(it)} aria-label={`Delete ${it.title}`}>
                      <Trash2 className="h-3.5 w-3.5" /> Delete
                    </Button>
                  </div>
                </article>
              ))}
              <div className="flex items-center justify-between gap-3 bg-panel px-4 py-3 text-xs">
                <span className="font-semibold text-muted">
                  {filtered.length} {filtered.length === 1 ? 'entry' : 'entries'} shown
                </span>
                <span className="font-bold text-ink tabular-nums">{money(filteredTotal)}</span>
              </div>
            </div>
            <div className="table-scroll hidden md:block">
              <table className="table-base min-w-[760px]">
                <thead>
                  <tr>
                    <th>Title</th>
                    <th>Category</th>
                    <th>Date</th>
                    <th>Notes</th>
                    <th className="text-right">Amount</th>
                    <th className="text-right">Actions</th>
                  </tr>
                </thead>
              <tbody>
                {filtered.map((it) => (
                  <tr key={it.id}>
                    <td>
                      <div className="max-w-[240px] truncate font-semibold text-ink">{it.title}</div>
                    </td>
                    <td>
                      <Badge tone="outline" dot={false}>
                        {it.category_name || 'Uncategorised'}
                      </Badge>
                    </td>
                    <td className="text-xs whitespace-nowrap text-muted">{formatDate(it.expense_date)}</td>
                    <td className="max-w-[240px] truncate text-xs text-faint">{it.notes || '—'}</td>
                    <td className="text-right font-bold text-ink tabular-nums">{money(it.amount)}</td>
                    <td>
                      <div className="flex justify-end gap-1.5">
                        <Button size="sm" variant="secondary" onClick={() => openEdit(it)} aria-label={`Edit ${it.title}`}>
                          <Pencil className="h-3.5 w-3.5" /> Edit
                        </Button>
                        <Button size="sm" variant="secondary" onClick={() => setDelItem(it)} aria-label={`Delete ${it.title}`}>
                          <Trash2 className="h-3.5 w-3.5" />
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr>
                  <td colSpan={4} className="text-xs font-semibold text-muted">
                    {filtered.length} {filtered.length === 1 ? 'entry' : 'entries'} shown
                  </td>
                  <td className="text-right font-bold text-ink tabular-nums">{money(filteredTotal)}</td>
                  <td />
                </tr>
              </tfoot>
            </table>
            </div>
          </>
        )}
      </Card>

      <div className="mt-4 flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
        <span>Need a printable monthly breakdown? Open Reports &amp; Analytics for PDF, Excel and detailed charts.</span>
        <Button size="sm" variant="ghost" onClick={() => navigate(`/reports?month=${month}`)}>
          Open reports
        </Button>
      </div>

      <Modal
        open={open}
        onClose={() => {
          if (!submitting) setOpen(false)
        }}
        title={editId ? 'Edit daily expense' : 'Add daily expense'}
        subtitle={editId ? 'Update the details. Totals, charts and reports recalculate automatically.' : `Record a day-to-day expense for ${monthLabel(month)}.`}
        size="md"
      >
        <form onSubmit={submit} className="space-y-4" noValidate>
          {formError && <ErrorBanner message={formError} />}
          {categories.length === 0 && (
            <ErrorBanner message="No active daily expense categories found. Create one first from Categories." />
          )}
          <Field label="Title" required>
            <Input
              value={form.title}
              onChange={(e) => setForm({ ...form, title: e.target.value })}
              maxLength={200}
              placeholder="e.g. Groceries, fuel, medicine, dining out"
              autoFocus
            />
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Amount (PKR)" required>
              <Input
                type="number"
                inputMode="decimal"
                min="0.01"
                step="0.01"
                value={form.amount}
                onChange={(e) => setForm({ ...form, amount: e.target.value })}
                placeholder="0.00"
              />
            </Field>
            <Field label="Expense date" required>
              <Input
                type="date"
                value={form.expense_date}
                onChange={(e) => setForm({ ...form, expense_date: e.target.value })}
              />
            </Field>
          </div>
          <Field label="Category" required>
            <Select value={form.category_id} onChange={(e) => setForm({ ...form, category_id: e.target.value })}>
              <option value="">Select a daily category</option>
              {categories.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Notes" hint="Optional. Helps you remember what this expense was for.">
            <Textarea
              value={form.notes}
              onChange={(e) => setForm({ ...form, notes: e.target.value })}
              maxLength={1000}
              placeholder="Optional note about this expense"
            />
          </Field>
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line pt-4">
            <Button type="button" variant="ghost" size="sm" onClick={() => navigate('/categories')}>
              Manage categories
            </Button>
            <div className="flex gap-2">
              <Button type="button" variant="secondary" onClick={() => setOpen(false)} disabled={submitting}>
                Cancel
              </Button>
              <Button type="submit" loading={submitting} disabled={categories.length === 0}>
                {editId ? 'Save changes' : 'Add expense'}
              </Button>
            </div>
          </div>
        </form>
      </Modal>

      <ConfirmDialog
        open={delItem !== null}
        title="Delete daily expense?"
        message={
          delItem ? (
            <>
              Delete <strong className="text-ink">{delItem.title}</strong> ({money(delItem.amount)}) dated{' '}
              {formatDate(delItem.expense_date)}? This removes it from totals, charts and reports.
            </>
          ) : (
            ''
          )
        }
        confirmLabel="Delete expense"
        loading={deleting}
        onConfirm={() => void confirmDelete()}
        onCancel={() => {
          if (!deleting) setDelItem(null)
        }}
      />
    </div>
  )
}
