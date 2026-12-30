import { useCallback, useEffect, useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { ArrowDownLeft, HandCoins, Pencil, Plus, Trash2, TrendingUp } from 'lucide-react'
import { api } from '../../api'
import { useToast } from '../../context/ToastContext'
import { currentMonth, formatDate, money, monthLabel, toNumber } from '../../utils/format'
import MonthNav from '../../components/MonthNav'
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
  Segmented,
  Select,
  SummaryTile,
  Textarea,
} from '../../components/ui'

interface IncomeItem {
  id: number
  title: string
  amount: string
  received_date: string
  income_type: 'regular' | 'extra'
  category_id: number
  category_name: string | null
  description: string | null
}

interface Category {
  id: number
  name: string
  is_active?: boolean
}

function today(): string {
  return new Date().toISOString().slice(0, 10)
}

const PAGE_SIZE = 10

export default function IncomePage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const navigate = useNavigate()
  const { toast } = useToast()
  const month = searchParams.get('month') || currentMonth()
  const [items, setItems] = useState<IncomeItem[]>([])
  const [totals, setTotals] = useState({ regular_income: '0.00', extra_income: '0.00', lent_money: '0.00', total_income: '0.00' })
  const [categories, setCategories] = useState<Category[]>([])
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState('')

  const [search, setSearch] = useState('')
  const [typeFilter, setTypeFilter] = useState<'all' | 'regular' | 'extra'>('all')
  const [categoryFilter, setCategoryFilter] = useState('all')
  const [page, setPage] = useState(1)

  const [open, setOpen] = useState(false)
  const [editId, setEditId] = useState<number | null>(null)
  const [form, setForm] = useState({
    title: '',
    amount: '',
    received_date: today(),
    income_type: 'regular' as 'regular' | 'extra',
    category_id: '',
    description: '',
  })
  const [formError, setFormError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [delItem, setDelItem] = useState<IncomeItem | null>(null)
  const [deleting, setDeleting] = useState(false)

  const setMonth = (next: string) => {
    if (!next) return
    setSearchParams({ month: next }, { replace: true })
  }

  const load = useCallback(
    async (quiet = false) => {
      if (!quiet) setRefreshing(true)
      try {
        const data = await api<{ items: IncomeItem[]; totals: typeof totals }>(`/income?month=${encodeURIComponent(month)}`)
        setItems(data.items || [])
        setTotals(data.totals)
        setError('')
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Could not load income.')
      } finally {
        setRefreshing(false)
        setLoading(false)
      }
    },
    [month],
  )

  useEffect(() => {
    void load(true)
  }, [load])

  useEffect(() => {
    api<{ income: Category[] }>('/categories')
      .then((c) => setCategories((c.income || []).filter((x) => x.is_active !== false)))
      .catch(() => {})
  }, [])

  const openAdd = useCallback(() => {
    setEditId(null)
    setForm({ title: '', amount: '', received_date: month === currentMonth() ? today() : `${month}-01`, income_type: 'regular', category_id: '', description: '' })
    setFormError('')
    setOpen(true)
  }, [month])

  useEffect(() => {
    if (searchParams.get('add') === '1') {
      openAdd()
      const next = new URLSearchParams(searchParams)
      next.delete('add')
      setSearchParams(next, { replace: true })
    }
  }, [searchParams, setSearchParams, openAdd])

  useEffect(() => {
    setPage(1)
  }, [search, typeFilter, categoryFilter, month])

  const openEdit = (it: IncomeItem) => {
    setEditId(it.id)
    setForm({
      title: it.title,
      amount: it.amount,
      received_date: it.received_date,
      income_type: it.income_type,
      category_id: String(it.category_id),
      description: it.description || '',
    })
    setFormError('')
    setOpen(true)
  }

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setFormError('')
    if (!form.title.trim()) {
      setFormError('Enter a title for this income.')
      return
    }
    if (!(toNumber(form.amount) > 0)) {
      setFormError('Enter an amount greater than zero.')
      return
    }
    if (!form.received_date) {
      setFormError('Select the received date.')
      return
    }
    if (!form.category_id) {
      setFormError('Select an income category.')
      return
    }
    setSubmitting(true)
    try {
      const body = {
        title: form.title.trim(),
        amount: form.amount.trim(),
        received_date: form.received_date,
        income_type: form.income_type,
        category_id: Number(form.category_id),
        description: form.description.trim() || null,
      }
      if (editId) {
        await api(`/income/${editId}`, { method: 'PUT', body })
        toast({ title: 'Income updated', description: `${form.title.trim()} · ${money(form.amount)}`, tone: 'success' })
      } else {
        await api('/income', { method: 'POST', body })
        toast({ title: 'Income added', description: `${form.title.trim()} · ${money(form.amount)}`, tone: 'success' })
      }
      setOpen(false)
      setEditId(null)
      // Jump to the month of the saved record so it is immediately visible.
      if (form.received_date.slice(0, 7) !== month) setMonth(form.received_date.slice(0, 7))
      await load(true)
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Could not save income.')
    } finally {
      setSubmitting(false)
    }
  }

  const confirmDelete = async () => {
    if (!delItem) return
    setDeleting(true)
    try {
      await api(`/income/${delItem.id}`, { method: 'DELETE' })
      toast({ title: 'Income deleted', description: `${delItem.title} · ${money(delItem.amount)}`, tone: 'success' })
      setDelItem(null)
      await load(true)
    } catch (err) {
      toast({ title: 'Could not delete income', description: err instanceof Error ? err.message : 'Please try again.', tone: 'error' })
    } finally {
      setDeleting(false)
    }
  }

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    return items.filter((it) => {
      if (typeFilter !== 'all' && it.income_type !== typeFilter) return false
      if (categoryFilter !== 'all' && String(it.category_id) !== categoryFilter) return false
      if (q && !`${it.title} ${it.category_name || ''} ${it.description || ''}`.toLowerCase().includes(q)) return false
      return true
    })
  }, [items, search, typeFilter, categoryFilter])

  const pages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE))
  const safePage = Math.min(page, pages)
  const paged = filtered.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE)

  const itemCategories = useMemo(() => {
    const seen = new Map<string, string>()
    for (const it of items) if (it.category_name) seen.set(String(it.category_id), it.category_name)
    return Array.from(seen.entries())
  }, [items])

  if (loading) {
    return (
      <div>
        <PageHeader eyebrow="Money in" title="Income" subtitle="Record regular salary and extra income for your household. Total income also includes lent money." />
        <PageSkeleton />
      </div>
    )
  }

  return (
    <div>
      <PageHeader
        eyebrow="Money in"
        title="Income"
        subtitle={`Regular salary and extra income for ${monthLabel(month)}. Total income = regular income + extra income + lent money (original lent amount from Loans).`}
        actions={
          <>
            <MonthNav month={month} onChange={setMonth} />
            <Button onClick={openAdd}>
              <Plus className="h-4 w-4" /> Add income
            </Button>
          </>
        }
      />

      {error && (
        <div className="mb-5">
          <ErrorBanner message={error} onRetry={() => void load()} />
        </div>
      )}

      <section className="mb-5 grid gap-3 min-[520px]:grid-cols-2 lg:grid-cols-4" aria-label="Income summary">
        <SummaryTile
          label="Regular income"
          value={money(totals.regular_income)}
          hint="Salary, business and predictable income"
          icon={<ArrowDownLeft className="h-4 w-4" />}
        />
        <SummaryTile
          label="Extra income"
          value={money(totals.extra_income)}
          hint="Bonuses, side income and one-offs"
          icon={<TrendingUp className="h-4 w-4" />}
        />
        <SummaryTile
          label="Lent money"
          value={money(totals.lent_money)}
          hint={`Original amount lent in ${monthLabel(month)} - included in total income; returns are separate`}
          icon={<HandCoins className="h-4 w-4" />}
        />
        <SummaryTile
          label="Total income"
          value={money(totals.total_income)}
          hint={`${monthLabel(month)} - regular + extra + lent money`}
          icon={<Plus className="h-4 w-4" />}
        />
      </section>

      <Card padded={false}>
        <div className="flex flex-wrap items-center gap-3 border-b border-line px-4 py-4 sm:px-5">
          <SearchInput value={search} onChange={setSearch} placeholder="Search title, category or note…" className="w-full sm:w-72" />
          <Segmented
            ariaLabel="Filter by income type"
            value={typeFilter}
            onChange={setTypeFilter}
            size="sm"
            options={[
              { value: 'all', label: `All (${items.length})` },
              { value: 'regular', label: 'Regular' },
              { value: 'extra', label: 'Extra' },
            ]}
          />
          <Select
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            aria-label="Filter by category"
            className="h-9 w-auto min-w-[150px] text-xs"
          >
            <option value="all">All categories</option>
            {itemCategories.map(([id, name]) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </Select>
          <div className="ml-auto text-xs text-muted">{refreshing ? 'Refreshing…' : `${filtered.length} of ${items.length} shown`}</div>
        </div>

        {filtered.length === 0 ? (
          <EmptyState
            title={items.length === 0 ? 'No income recorded for this month' : 'No income matches your filters'}
            message={
              items.length === 0
                ? 'Add your salary, business income or any extra money you received to see it in reports and dashboards.'
                : 'Try a different search, type or category.'
            }
            action={
              items.length === 0 ? (
                <Button onClick={openAdd}>
                  <Plus className="h-4 w-4" /> Add income
                </Button>
              ) : (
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
              )
            }
          />
        ) : (
          <>
            <div className="divide-y divide-line md:hidden">
              {paged.map((it) => (
                <article key={it.id} className="min-w-0 p-4">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0 flex-1">
                      <h3 className="font-semibold break-words text-ink">{it.title}</h3>
                      {it.description && <p className="mt-0.5 line-clamp-2 text-xs break-words text-faint">{it.description}</p>}
                    </div>
                    <div className="shrink-0 text-right font-bold text-ink tabular-nums">+{money(it.amount)}</div>
                  </div>
                  <div className="mt-2 flex flex-wrap items-center gap-1.5 text-xs text-muted">
                    <Badge tone={it.income_type === 'regular' ? 'solid' : 'outline'}>
                      {it.income_type === 'regular' ? 'Regular' : 'Extra'}
                    </Badge>
                    <span>{it.category_name || '—'}</span>
                    <span aria-hidden="true">·</span>
                    <span>{formatDate(it.received_date)}</span>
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
            </div>
            <div className="table-scroll hidden md:block">
              <table className="table-base min-w-[760px]">
                <thead>
                  <tr>
                    <th>Title</th>
                    <th>Category</th>
                    <th>Type</th>
                    <th>Received on</th>
                    <th className="text-right">Amount</th>
                    <th className="text-right">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {paged.map((it) => (
                    <tr key={it.id}>
                      <td>
                        <div className="max-w-[260px] truncate font-semibold text-ink">{it.title}</div>
                        {it.description && <div className="max-w-[260px] truncate text-[11px] text-faint">{it.description}</div>}
                      </td>
                      <td className="text-xs text-muted">{it.category_name || '—'}</td>
                      <td>
                        <Badge tone={it.income_type === 'regular' ? 'solid' : 'outline'}>
                          {it.income_type === 'regular' ? 'Regular' : 'Extra'}
                        </Badge>
                      </td>
                      <td className="text-xs text-muted">{formatDate(it.received_date)}</td>
                      <td className="text-right font-bold text-ink tabular-nums">+{money(it.amount)}</td>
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
              </table>
            </div>
            <Pagination page={safePage} pageSize={PAGE_SIZE} total={filtered.length} onChange={setPage} />
          </>
        )}
      </Card>

      <Modal
        open={open}
        onClose={() => {
          if (!submitting) setOpen(false)
        }}
        title={editId ? 'Edit income' : 'Add income'}
        subtitle={editId ? 'Update this income record. Totals and reports recalculate automatically.' : `Record money received in ${monthLabel(month)}.`}
        size="md"
      >
        <form onSubmit={submit} className="space-y-4" noValidate>
          {formError && <ErrorBanner message={formError} />}
          {!editId && categories.length === 0 && (
            <ErrorBanner
              message="No active income categories found. Create one first from Categories."
            />
          )}
          <Field label="Title" required>
            <Input
              value={form.title}
              onChange={(e) => setForm({ ...form, title: e.target.value })}
              maxLength={200}
              placeholder="e.g. December salary, freelance project"
              autoFocus
            />
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Amount (PKR)" required>
              <Input
                type="number"
                inputMode="decimal"
                step="0.01"
                min="0.01"
                value={form.amount}
                onChange={(e) => setForm({ ...form, amount: e.target.value })}
                placeholder="0.00"
              />
            </Field>
            <Field label="Received on" required>
              <Input
                type="date"
                value={form.received_date}
                onChange={(e) => setForm({ ...form, received_date: e.target.value })}
              />
            </Field>
            <Field label="Income type" required hint="Total income = regular + extra + lent money (lent money is managed from Loans).">
              <Select
                value={form.income_type}
                onChange={(e) => setForm({ ...form, income_type: e.target.value as 'regular' | 'extra' })}
              >
                <option value="regular">Regular income</option>
                <option value="extra">Extra income</option>
              </Select>
            </Field>
            <Field label="Category" required>
              <Select
                value={form.category_id}
                onChange={(e) => setForm({ ...form, category_id: e.target.value })}
              >
                <option value="">Select a category</option>
                {categories.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
          <Field label="Description / note" hint="Optional. Shown on the dashboard transaction detail.">
            <Textarea
              value={form.description}
              onChange={(e) => setForm({ ...form, description: e.target.value })}
              maxLength={1000}
              placeholder="Optional details about this income"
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
              <Button type="submit" loading={submitting} disabled={!editId && categories.length === 0}>
                {editId ? 'Save changes' : 'Add income'}
              </Button>
            </div>
          </div>
        </form>
      </Modal>

      <ConfirmDialog
        open={delItem !== null}
        title="Delete income record?"
        message={
          delItem ? (
            <>
              Delete <strong className="text-ink">{delItem.title}</strong> ({money(delItem.amount)})? This removes it from income
              totals, reports and dashboards.
            </>
          ) : (
            ''
          )
        }
        confirmLabel="Delete income"
        loading={deleting}
        onConfirm={() => void confirmDelete()}
        onCancel={() => {
          if (!deleting) setDelItem(null)
        }}
      />
    </div>
  )
}
