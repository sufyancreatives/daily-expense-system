import { useCallback, useEffect, useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import {
  CalendarClock,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Pencil,
  Plus,
  ReceiptText,
  RefreshCw,
  Repeat,
  Trash2,
  Wallet,
} from 'lucide-react'
import { api } from '../../api'
import { useToast } from '../../context/ToastContext'
import { currentMonth, formatDate, money, monthLabel, toNumber, todayISO } from '../../utils/format'
import MonthNav from '../../components/MonthNav'
import {
  Badge,
  Button,
  Card,
  Checkbox,
  ConfirmDialog,
  EmptyState,
  ErrorBanner,
  Field,
  Input,
  Modal,
  PageHeader,
  PageSkeleton,
  SearchInput,
  SummaryTile,
  Textarea,
} from '../../components/ui'

interface BillPayment {
  id: number
  amount: string
  payment_date: string
  notes: string | null
  created_at: string
}

interface Bill {
  id: number
  template_id: number | null
  title: string
  category_id: number
  category_name: string | null
  amount: string
  expected_amount: string | null
  paid_amount: string
  remaining_amount: string
  billing_month: string | null
  expense_date: string
  due_date: string | null
  status: 'unpaid' | 'partially_paid' | 'paid'
  notes?: string | null
  payments: BillPayment[]
}

interface Template {
  id: number
  title: string
  category_id: number
  category_name: string | null
  expected_amount: string
  due_day: number
  is_active: boolean
}

interface Category {
  id: number
  name: string
  is_active?: boolean
}

function statusLabel(status: string): string {
  if (status === 'partially_paid') return 'Partially paid'
  if (status === 'paid') return 'Paid'
  return 'Unpaid'
}

function statusTone(status: string): 'solid' | 'outline' | 'gray' {
  if (status === 'paid') return 'solid'
  if (status === 'partially_paid') return 'outline'
  return 'gray'
}

export default function FixedExpensesPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const navigate = useNavigate()
  const { toast } = useToast()
  const month = searchParams.get('month') || currentMonth()

  const [bills, setBills] = useState<Bill[]>([])
  const [templates, setTemplates] = useState<Template[]>([])
  const [categories, setCategories] = useState<Category[]>([])
  const [totals, setTotals] = useState({ billed: '0.00', paid: '0.00', unpaid: '0.00' })
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState('')
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState<'all' | 'unpaid' | 'partially_paid' | 'paid'>('all')
  const [expanded, setExpanded] = useState<number | null>(null)

  const [openBill, setOpenBill] = useState(false)
  const [openPay, setOpenPay] = useState(false)
  const [payBill, setPayBill] = useState<Bill | null>(null)
  const [openTemplate, setOpenTemplate] = useState(false)
  const [editTemplateId, setEditTemplateId] = useState<number | null>(null)
  const [delTemplate, setDelTemplate] = useState<Template | null>(null)

  const [billForm, setBillForm] = useState({ title: '', category_id: '', amount: '', billing_month: month, due_date: '', notes: '' })
  const [payForm, setPayForm] = useState({ amount: '', payment_date: todayISO(), notes: '' })
  const [tplForm, setTplForm] = useState({ title: '', category_id: '', expected_amount: '', due_day: '5', is_active: true })
  const [formError, setFormError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [generating, setGenerating] = useState(false)

  const [delBill, setDelBill] = useState<Bill | null>(null)
  const [delPayment, setDelPayment] = useState<{ bill: Bill; payment: BillPayment } | null>(null)
  const [deleting, setDeleting] = useState(false)

  const setMonth = (next: string) => {
    if (!next) return
    setSearchParams({ month: next }, { replace: true })
  }

  const load = useCallback(
    async (quiet = false) => {
      if (!quiet) setRefreshing(true)
      try {
        const qs = new URLSearchParams({ month })
        if (search.trim()) qs.set('search', search.trim())
        const [bData, tData] = await Promise.all([
          api<{ items: Bill[]; totals: typeof totals }>(`/fixed-expenses?${qs.toString()}`),
          api<{ items: Template[] }>('/expense-templates'),
        ])
        setBills(bData.items || [])
        setTotals(bData.totals)
        setTemplates(tData.items || [])
        setError('')
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Could not load fixed expenses.')
      } finally {
        setRefreshing(false)
        setLoading(false)
      }
    },
    [month, search],
  )

  // Debounced reload when search changes.
  useEffect(() => {
    const t = window.setTimeout(() => void load(bills.length > 0), 250)
    return () => window.clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [load])

  useEffect(() => {
    api<{ expense_fixed: Category[] }>('/categories')
      .then((c) => setCategories((c.expense_fixed || []).filter((x) => x.is_active !== false)))
      .catch(() => {})
  }, [])

  const openAddBill = useCallback(() => {
    setBillForm({ title: '', category_id: '', amount: '', billing_month: month, due_date: '', notes: '' })
    setFormError('')
    setOpenBill(true)
  }, [month])

  useEffect(() => {
    if (searchParams.get('add') === '1') {
      openAddBill()
      const next = new URLSearchParams(searchParams)
      next.delete('add')
      setSearchParams(next, { replace: true })
    }
  }, [searchParams, setSearchParams, openAddBill])

  const filteredBills = useMemo(() => {
    if (statusFilter === 'all') return bills
    return bills.filter((b) => b.status === statusFilter)
  }, [bills, statusFilter])

  const counts = useMemo(
    () => ({
      all: bills.length,
      unpaid: bills.filter((b) => b.status === 'unpaid').length,
      partially_paid: bills.filter((b) => b.status === 'partially_paid').length,
      paid: bills.filter((b) => b.status === 'paid').length,
    }),
    [bills],
  )

  const activeTemplates = templates.filter((t) => t.is_active).length

  const createBill = async (e: FormEvent) => {
    e.preventDefault()
    setFormError('')
    if (!billForm.title.trim()) return setFormError('Enter a bill title.')
    if (!billForm.category_id) return setFormError('Select a fixed expense category.')
    if (!(toNumber(billForm.amount) > 0)) return setFormError('Enter an amount greater than zero.')
    if (!billForm.billing_month) return setFormError('Select the billing month.')
    setSubmitting(true)
    try {
      const body: Record<string, unknown> = {
        title: billForm.title.trim(),
        category_id: Number(billForm.category_id),
        amount: billForm.amount.trim(),
        billing_month: billForm.billing_month,
      }
      if (billForm.due_date) body.due_date = billForm.due_date
      if (billForm.notes.trim()) body.notes = billForm.notes.trim()
      await api('/fixed-expenses', { method: 'POST', body })
      setOpenBill(false)
      toast({ title: 'Fixed bill added', description: `${billForm.title.trim()} · ${money(billForm.amount)}`, tone: 'success' })
      if (billForm.billing_month !== month) setMonth(billForm.billing_month)
      await load(true)
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Could not add bill.')
    } finally {
      setSubmitting(false)
    }
  }

  const generate = async () => {
    setError('')
    setGenerating(true)
    try {
      const data = await api<{ created_count: number; skipped_count: number }>('/expense-templates/generate', {
        method: 'POST',
        body: { month },
      })
      await load(true)
      toast({
        title: data.created_count > 0 ? `Generated ${data.created_count} bill${data.created_count === 1 ? '' : 's'}` : 'No new bills to generate',
        description: `For ${monthLabel(month)}${data.skipped_count ? ` · ${data.skipped_count} already existed and ${data.skipped_count === 1 ? 'was' : 'were'} skipped` : ''}.`,
        tone: data.created_count > 0 ? 'success' : 'info',
      })
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Could not generate bills.'
      setError(message)
      toast({ title: 'Generation failed', description: message, tone: 'error' })
    } finally {
      setGenerating(false)
    }
  }

  const openPayModal = (b: Bill) => {
    setPayBill(b)
    setPayForm({ amount: b.remaining_amount, payment_date: todayISO(), notes: '' })
    setFormError('')
    setOpenPay(true)
  }

  const pay = async (e: FormEvent) => {
    e.preventDefault()
    if (!payBill) return
    setFormError('')
    const amt = toNumber(payForm.amount)
    if (!(amt > 0)) return setFormError('Enter a payment amount greater than zero.')
    if (amt > toNumber(payBill.remaining_amount)) {
      return setFormError(`Payment cannot exceed the remaining balance of ${money(payBill.remaining_amount)}.`)
    }
    if (!payForm.payment_date) return setFormError('Select the payment date.')
    setSubmitting(true)
    try {
      await api(`/fixed-expenses/${payBill.id}/payments`, {
        method: 'POST',
        body: { amount: payForm.amount.trim(), payment_date: payForm.payment_date, notes: payForm.notes.trim() || undefined },
      })
      setOpenPay(false)
      const title = payBill.title
      setPayBill(null)
      toast({ title: 'Payment recorded', description: `${title} · ${money(payForm.amount)}`, tone: 'success' })
      await load(true)
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Could not record payment.')
    } finally {
      setSubmitting(false)
    }
  }

  const markUnpaid = async (b: Bill) => {
    try {
      await api(`/fixed-expenses/${b.id}/mark-unpaid`, { method: 'POST' })
      toast({ title: 'Bill marked unpaid', description: `${b.title} is now unpaid.`, tone: 'success' })
      await load(true)
    } catch (err) {
      toast({ title: 'Could not update bill', description: err instanceof Error ? err.message : 'Please try again.', tone: 'error' })
    }
  }

  const confirmDeleteBill = async () => {
    if (!delBill) return
    setDeleting(true)
    try {
      await api(`/fixed-expenses/${delBill.id}`, { method: 'DELETE' })
      toast({ title: 'Fixed bill deleted', description: delBill.title, tone: 'success' })
      setDelBill(null)
      await load(true)
    } catch (err) {
      toast({ title: 'Could not delete bill', description: err instanceof Error ? err.message : 'Please try again.', tone: 'error' })
    } finally {
      setDeleting(false)
    }
  }

  const confirmDeletePayment = async () => {
    if (!delPayment) return
    setDeleting(true)
    try {
      await api(`/fixed-expenses/${delPayment.bill.id}/payments/${delPayment.payment.id}`, { method: 'DELETE' })
      toast({ title: 'Payment removed', description: `${delPayment.bill.title} · ${money(delPayment.payment.amount)}`, tone: 'success' })
      setDelPayment(null)
      await load(true)
    } catch (err) {
      toast({ title: 'Could not remove payment', description: err instanceof Error ? err.message : 'Please try again.', tone: 'error' })
    } finally {
      setDeleting(false)
    }
  }

  const openCreateTemplate = () => {
    setEditTemplateId(null)
    setTplForm({ title: '', category_id: '', expected_amount: '', due_day: '5', is_active: true })
    setFormError('')
    setOpenTemplate(true)
  }

  const openEditTemplate = (t: Template) => {
    setEditTemplateId(t.id)
    setTplForm({
      title: t.title,
      category_id: String(t.category_id),
      expected_amount: t.expected_amount,
      due_day: String(t.due_day),
      is_active: t.is_active,
    })
    setFormError('')
    setOpenTemplate(true)
  }

  const saveTemplate = async (e: FormEvent) => {
    e.preventDefault()
    setFormError('')
    if (!tplForm.title.trim()) return setFormError('Enter a template title.')
    if (!tplForm.category_id) return setFormError('Select a category.')
    if (!(toNumber(tplForm.expected_amount) > 0)) return setFormError('Enter an expected amount greater than zero.')
    const day = Number(tplForm.due_day)
    if (!Number.isInteger(day) || day < 1 || day > 31) return setFormError('Due day must be a whole number between 1 and 31.')
    setSubmitting(true)
    try {
      const body = {
        title: tplForm.title.trim(),
        category_id: Number(tplForm.category_id),
        expected_amount: tplForm.expected_amount.trim(),
        due_day: day,
        is_active: tplForm.is_active,
      }
      if (editTemplateId) {
        await api(`/expense-templates/${editTemplateId}`, { method: 'PUT', body })
        toast({ title: 'Template updated', description: tplForm.title.trim(), tone: 'success' })
      } else {
        await api('/expense-templates', { method: 'POST', body })
        toast({ title: 'Recurring template added', description: tplForm.title.trim(), tone: 'success' })
      }
      setOpenTemplate(false)
      setEditTemplateId(null)
      await load(true)
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Could not save template.')
    } finally {
      setSubmitting(false)
    }
  }

  const toggleTemplate = async (t: Template) => {
    try {
      await api(`/expense-templates/${t.id}`, {
        method: 'PUT',
        body: {
          title: t.title,
          category_id: t.category_id,
          expected_amount: t.expected_amount,
          due_day: t.due_day,
          is_active: !t.is_active,
        },
      })
      toast({ title: !t.is_active ? 'Template activated' : 'Template deactivated', description: t.title, tone: 'success' })
      await load(true)
    } catch (err) {
      toast({ title: 'Could not update template', description: err instanceof Error ? err.message : 'Please try again.', tone: 'error' })
    }
  }

  const deleteTemplate = async () => {
    if (!delTemplate) return
    setDeleting(true)
    try {
      await api(`/expense-templates/${delTemplate.id}`, { method: 'DELETE' })
      toast({ title: 'Template deleted', description: delTemplate.title, tone: 'success' })
      setDelTemplate(null)
      await load(true)
    } catch (err) {
      toast({
        title: 'Could not delete template',
        description: err instanceof Error ? err.message : 'It may have already generated bills — deactivate it instead.',
        tone: 'error',
      })
      setDelTemplate(null)
    } finally {
      setDeleting(false)
    }
  }

  if (loading) {
    return (
      <div>
        <PageHeader eyebrow="Recurring bills" title="Fixed Expenses" subtitle="Recurring monthly bills, templates and partial payments." />
        <PageSkeleton />
      </div>
    )
  }

  return (
    <div>
      <PageHeader
        eyebrow="Recurring bills"
        title="Fixed Expenses"
        subtitle={`Monthly recurring bills and partial payments for ${monthLabel(month)}. Bills are paid from templates only when you generate them.`}
        actions={
          <>
            <MonthNav month={month} onChange={setMonth} />
            <Button variant="secondary" onClick={() => void generate()} loading={generating} disabled={activeTemplates === 0} title={activeTemplates === 0 ? 'Add and activate a recurring template first' : undefined}>
              {!generating && <Repeat className="h-4 w-4" />} Generate bills from templates
            </Button>
            <Button onClick={openAddBill}>
              <Plus className="h-4 w-4" /> Add bill
            </Button>
          </>
        }
      />

      {error && (
        <div className="mb-5">
          <ErrorBanner message={error} onRetry={() => void load()} />
        </div>
      )}

      <section className="mb-5 grid gap-3 min-[520px]:grid-cols-2 lg:grid-cols-3" aria-label="Fixed expense summary">
        <SummaryTile
          label="Billed this month"
          value={money(totals.billed)}
          hint={`${bills.length} fixed ${bills.length === 1 ? 'bill' : 'bills'} · ${monthLabel(month)}`}
          icon={<ReceiptText className="h-4 w-4" />}
        />
        <SummaryTile
          label="Paid so far"
          value={money(totals.paid)}
          hint={toNumber(totals.billed) > 0 ? `${Math.round((toNumber(totals.paid) / toNumber(totals.billed)) * 100)}% of billed amount` : 'No bills billed yet'}
          icon={<CheckCircle2 className="h-4 w-4" />}
        />
        <SummaryTile
          label="Unpaid / remaining"
          value={money(totals.unpaid)}
          hint={`${counts.unpaid + counts.partially_paid} unsettled ${counts.unpaid + counts.partially_paid === 1 ? 'bill' : 'bills'}`}
          icon={<Wallet className="h-4 w-4" />}
        />
      </section>

      <Card padded={false} className="mb-5">
        <div className="flex flex-wrap items-center gap-3 border-b border-line px-4 py-4 sm:px-5">
          <SearchInput value={search} onChange={setSearch} placeholder="Search bill title or category…" className="w-full sm:w-72" />
          <div className="flex flex-wrap gap-1.5">
            {(
              [
                ['all', `All ${counts.all}`],
                ['unpaid', `Unpaid ${counts.unpaid}`],
                ['partially_paid', `Partial ${counts.partially_paid}`],
                ['paid', `Paid ${counts.paid}`],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => setStatusFilter(key)}
                className={`cursor-pointer rounded-lg border px-2.5 py-1 text-[11px] font-semibold transition ${
                  statusFilter === key ? 'border-brand bg-brand text-brand-ink' : 'border-line bg-surface text-muted hover:bg-hover hover:text-ink'
                }`}
              >
                {label}
              </button>
            ))}
          </div>
          <div className="ml-auto text-xs text-muted">{refreshing ? 'Refreshing…' : `${filteredBills.length} shown`}</div>
        </div>

        {filteredBills.length === 0 ? (
          <EmptyState
            icon={<CalendarClock className="h-5 w-5" />}
            title={bills.length === 0 ? `No fixed bills for ${monthLabel(month)}` : 'No bills match this filter'}
            message={
              bills.length === 0
                ? 'Generate bills from your recurring templates or add a fixed bill manually.'
                : 'Try another status filter or clear the search.'
            }
            action={
              bills.length === 0 ? (
                <div className="flex flex-wrap justify-center gap-2">
                  {activeTemplates > 0 && (
                    <Button onClick={() => void generate()} loading={generating}>
                      <Repeat className="h-4 w-4" /> Generate from templates
                    </Button>
                  )}
                  <Button variant="secondary" onClick={openAddBill}>
                    <Plus className="h-4 w-4" /> Add manual bill
                  </Button>
                </div>
              ) : (
                <Button variant="secondary" onClick={() => { setStatusFilter('all'); setSearch('') }}>
                  Clear filters
                </Button>
              )
            }
          />
        ) : (
          <>
            <div className="divide-y divide-line md:hidden">
              {filteredBills.map((b) => {
                const isOpen = expanded === b.id
                return (
                  <article key={b.id} className="min-w-0 p-4">
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0 flex-1">
                        <h3 className="font-semibold break-words text-ink">{b.title}</h3>
                        <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11px] text-faint">
                          <span>{b.category_name || '—'}</span>
                          <span aria-hidden="true">·</span>
                          <span>Due {b.due_date ? formatDate(b.due_date) : formatDate(b.expense_date)}</span>
                          <span aria-hidden="true">·</span>
                          <span>{b.template_id ? 'From recurring template' : 'Manual bill'}</span>
                        </div>
                        {b.notes && <p className="mt-1 line-clamp-2 text-xs break-words text-faint">{b.notes}</p>}
                      </div>
                      <Badge tone={statusTone(b.status)}>{statusLabel(b.status)}</Badge>
                    </div>

                    <dl className="mt-3 grid grid-cols-3 gap-2 rounded-lg border border-line bg-panel p-2.5 text-[11px]">
                      <div className="min-w-0">
                        <dt className="text-muted">Amount</dt>
                        <dd className="mt-0.5 font-semibold break-words text-ink tabular-nums">{money(b.amount)}</dd>
                      </div>
                      <div className="min-w-0">
                        <dt className="text-muted">Paid</dt>
                        <dd className="mt-0.5 font-semibold break-words text-muted tabular-nums">{money(b.paid_amount)}</dd>
                      </div>
                      <div className="min-w-0">
                        <dt className="text-muted">Remaining</dt>
                        <dd className="mt-0.5 font-bold break-words text-ink tabular-nums">{money(b.remaining_amount)}</dd>
                      </div>
                    </dl>

                    <div className="mt-3 flex flex-wrap items-center justify-end gap-2 border-t border-line pt-3">
                      {b.status !== 'paid' ? (
                        <Button size="sm" onClick={() => openPayModal(b)}>
                          Pay
                        </Button>
                      ) : (
                        <Button size="sm" variant="secondary" onClick={() => void markUnpaid(b)}>
                          Mark unpaid
                        </Button>
                      )}
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => setExpanded(isOpen ? null : b.id)}
                        aria-expanded={isOpen}
                        aria-label={`${isOpen ? 'Hide' : 'Show'} payment history for ${b.title}`}
                      >
                        {isOpen ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
                        History ({b.payments.length})
                      </Button>
                      <Button size="sm" variant="secondary" onClick={() => setDelBill(b)} aria-label={`Delete ${b.title}`}>
                        <Trash2 className="h-3.5 w-3.5" /> Delete
                      </Button>
                    </div>

                    {isOpen && (
                      <div className="mt-3 rounded-lg border border-line bg-panel px-3 py-3">
                        <div className="mb-2 text-[11px] font-semibold tracking-wide text-muted uppercase">Payment history</div>
                        {b.payments.length === 0 ? (
                          <p className="text-xs text-muted">No payments recorded yet.</p>
                        ) : (
                          <ul className="space-y-1.5">
                            {[...b.payments]
                              .sort((a, c) => c.payment_date.localeCompare(a.payment_date))
                              .map((p) => (
                                <li key={p.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-surface px-3 py-2 text-xs">
                                  <span className="min-w-0">
                                    <span className="block text-muted">{formatDate(p.payment_date)}</span>
                                    {p.notes && <span className="mt-0.5 block break-words text-faint">{p.notes}</span>}
                                  </span>
                                  <span className="flex items-center gap-2">
                                    <span className="font-bold text-ink tabular-nums">{money(p.amount)}</span>
                                    <Button size="sm" variant="secondary" onClick={() => setDelPayment({ bill: b, payment: p })}>
                                      <Trash2 className="h-3.5 w-3.5" /> Remove
                                    </Button>
                                  </span>
                                </li>
                              ))}
                          </ul>
                        )}
                      </div>
                    )}
                  </article>
                )
              })}
            </div>
            <div className="table-scroll hidden md:block">
              <table className="table-base min-w-[940px]">
                <thead>
                  <tr>
                    <th>Bill</th>
                    <th>Category</th>
                    <th>Due date</th>
                    <th className="text-right">Amount</th>
                    <th className="text-right">Paid</th>
                    <th className="text-right">Remaining</th>
                    <th>Status</th>
                    <th className="text-right">Actions</th>
                  </tr>
                </thead>
              <tbody>
                {filteredBills.map((b) => {
                  const isOpen = expanded === b.id
                  return (
                    <tr key={b.id}>
                      <td>
                        <div className="max-w-[220px] truncate font-semibold text-ink">{b.title}</div>
                        <div className="mt-0.5 flex items-center gap-1.5 text-[11px] text-faint">
                          {b.template_id ? (
                            <>
                              <Repeat className="h-3 w-3" /> From recurring template
                            </>
                          ) : (
                            'Manual bill'
                          )}
                          {b.notes && <span className="max-w-[120px] truncate">· {b.notes}</span>}
                        </div>
                      </td>
                      <td className="text-xs text-muted">{b.category_name || '—'}</td>
                      <td className="text-xs text-muted">{b.due_date ? formatDate(b.due_date) : formatDate(b.expense_date)}</td>
                      <td className="text-right font-medium text-ink tabular-nums">{money(b.amount)}</td>
                      <td className="text-right text-muted tabular-nums">{money(b.paid_amount)}</td>
                      <td className="text-right font-bold text-ink tabular-nums">{money(b.remaining_amount)}</td>
                      <td>
                        <Badge tone={statusTone(b.status)}>{statusLabel(b.status)}</Badge>
                      </td>
                      <td>
                        <div className="flex flex-wrap items-center justify-end gap-1.5">
                          {b.status !== 'paid' ? (
                            <Button size="sm" onClick={() => openPayModal(b)}>
                              Pay
                            </Button>
                          ) : (
                            <Button size="sm" variant="secondary" onClick={() => void markUnpaid(b)}>
                              Mark unpaid
                            </Button>
                          )}
                          <Button
                            size="sm"
                            variant="secondary"
                            onClick={() => setExpanded(isOpen ? null : b.id)}
                            aria-expanded={isOpen}
                            aria-label={`${isOpen ? 'Hide' : 'Show'} payment history for ${b.title}`}
                          >
                            {isOpen ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
                            {b.payments.length}
                          </Button>
                          <Button size="sm" variant="secondary" onClick={() => setDelBill(b)} aria-label={`Delete ${b.title}`}>
                            <Trash2 className="h-3.5 w-3.5" />
                          </Button>
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
            {expanded !== null && filteredBills.some((b) => b.id === expanded) && (
              <div className="border-t border-line bg-panel px-5 py-4">
                {(() => {
                  const b = filteredBills.find((x) => x.id === expanded)!
                  return (
                    <>
                      <div className="mb-2 text-xs font-semibold tracking-wide text-muted uppercase">
                        Payment history · {b.title}
                      </div>
                      {b.payments.length === 0 ? (
                        <p className="text-xs text-muted">No payments recorded yet.</p>
                      ) : (
                        <ul className="space-y-1.5">
                          {[...b.payments]
                            .sort((a, c) => c.payment_date.localeCompare(a.payment_date))
                            .map((p) => (
                              <li key={p.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-surface px-3 py-2 text-xs">
                                <span className="flex flex-wrap items-center gap-2">
                                  <span className="text-muted">{formatDate(p.payment_date)}</span>
                                  {p.notes && <span className="max-w-[280px] truncate text-faint">{p.notes}</span>}
                                </span>
                                <span className="flex items-center gap-3">
                                  <span className="font-bold text-ink tabular-nums">{money(p.amount)}</span>
                                  <Button size="sm" variant="secondary" onClick={() => setDelPayment({ bill: b, payment: p })}>
                                    <Trash2 className="h-3.5 w-3.5" /> Remove
                                  </Button>
                                </span>
                              </li>
                            ))}
                        </ul>
                      )}
                    </>
                  )
                })()}
              </div>
            )}
            </div>
          </>
        )}
      </Card>

      {/* Recurring templates */}
      <Card
        title="Recurring templates"
        subtitle="Bills are generated only when you click “Generate bills from templates” — never automatically, and never twice for the same month."
        action={
          <Button size="sm" variant="secondary" onClick={openCreateTemplate}>
            <Plus className="h-3.5 w-3.5" /> Add template
          </Button>
        }
      >
        {templates.length === 0 ? (
          <EmptyState
            icon={<Repeat className="h-5 w-5" />}
            title="No recurring templates yet"
            message="Add templates for bills you pay every month — rent, utilities, internet, subscriptions — then generate them in one click each month."
            action={
              <Button size="sm" onClick={openCreateTemplate}>
                <Plus className="h-4 w-4" /> Add your first template
              </Button>
            }
            className="py-8"
          />
        ) : (
          <>
            <div className="mb-3 flex flex-wrap items-center gap-2 text-xs text-muted">
              <Badge tone="solid">{activeTemplates} active</Badge>
              <Badge tone="gray">{templates.length - activeTemplates} inactive</Badge>
              <span>Duplicate prevention is enforced per template, month and bill title.</span>
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {templates.map((t) => (
                <div
                  key={t.id}
                  className={`flex flex-col rounded-xl border border-line bg-panel p-4 transition ${t.is_active ? '' : 'opacity-70'}`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <Badge tone="gray">{t.category_name || 'Uncategorised'}</Badge>
                    <Badge tone={t.is_active ? 'solid' : 'gray'}>{t.is_active ? 'Active' : 'Inactive'}</Badge>
                  </div>
                  <div className="mt-2.5 text-sm font-bold text-ink">{t.title}</div>
                  <div className="mt-0.5 text-xs leading-relaxed text-muted">
                    {money(t.expected_amount)} · due day {t.due_day} each month
                  </div>
                  <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-line pt-3">
                    <Button size="sm" variant="secondary" onClick={() => openEditTemplate(t)}>
                      <Pencil className="h-3.5 w-3.5" /> Edit
                    </Button>
                    <Button size="sm" variant="secondary" onClick={() => void toggleTemplate(t)}>
                      {t.is_active ? 'Deactivate' : 'Activate'}
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      className="ml-auto"
                      onClick={() => setDelTemplate(t)}
                      aria-label={`Delete template ${t.title}`}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          </>
        )}
      </Card>

      <div className="mt-4 flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
        <span>Need to change categories or due defaults? Manage fixed expense categories.</span>
        <Button size="sm" variant="ghost" onClick={() => navigate('/categories')}>
          Open categories
        </Button>
      </div>

      {/* Add fixed bill modal */}
      <Modal
        open={openBill}
        onClose={() => {
          if (!submitting) setOpenBill(false)
        }}
        title="Add fixed bill"
        subtitle={`Create a one-off fixed bill for ${monthLabel(billForm.billing_month || month)}.`}
        size="md"
      >
        <form onSubmit={createBill} className="space-y-4" noValidate>
          {formError && <ErrorBanner message={formError} />}
          {categories.length === 0 && (
            <ErrorBanner message="No active fixed expense categories found. Create one first from Categories." />
          )}
          <Field label="Bill title" required>
            <Input
              value={billForm.title}
              onChange={(e) => setBillForm({ ...billForm, title: e.target.value })}
              maxLength={200}
              placeholder="e.g. House rent, electricity bill"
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
                value={billForm.amount}
                onChange={(e) => setBillForm({ ...billForm, amount: e.target.value })}
                placeholder="0.00"
              />
            </Field>
            <Field label="Category" required>
              <select
                className="input-base h-10"
                value={billForm.category_id}
                onChange={(e) => setBillForm({ ...billForm, category_id: e.target.value })}
              >
                <option value="">Select a category</option>
                {categories.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Billing month" required>
              <Input
                type="month"
                value={billForm.billing_month}
                onChange={(e) => setBillForm({ ...billForm, billing_month: e.target.value })}
              />
            </Field>
            <Field label="Due date" hint="Optional. Leave blank for no specific due date.">
              <Input
                type="date"
                value={billForm.due_date}
                onChange={(e) => setBillForm({ ...billForm, due_date: e.target.value })}
              />
            </Field>
          </div>
          <Field label="Notes">
            <Textarea
              value={billForm.notes}
              onChange={(e) => setBillForm({ ...billForm, notes: e.target.value })}
              maxLength={1000}
              placeholder="Optional note about this bill"
              className="min-h-[70px]"
            />
          </Field>
          <div className="flex justify-end gap-2 border-t border-line pt-4">
            <Button type="button" variant="secondary" onClick={() => setOpenBill(false)} disabled={submitting}>
              Cancel
            </Button>
            <Button type="submit" loading={submitting} disabled={categories.length === 0}>
              Add bill
            </Button>
          </div>
        </form>
      </Modal>

      {/* Template modal */}
      <Modal
        open={openTemplate}
        onClose={() => {
          if (!submitting) setOpenTemplate(false)
        }}
        title={editTemplateId ? 'Edit recurring template' : 'Add recurring template'}
        subtitle="Templates describe a bill you expect every month. They never create bills on their own."
        size="md"
      >
        <form onSubmit={saveTemplate} className="space-y-4" noValidate>
          {formError && <ErrorBanner message={formError} />}
          {categories.length === 0 && (
            <ErrorBanner message="No active fixed expense categories found. Create one first from Categories." />
          )}
          <Field label="Template title" required>
            <Input
              value={tplForm.title}
              onChange={(e) => setTplForm({ ...tplForm, title: e.target.value })}
              maxLength={200}
              placeholder="e.g. House rent"
              autoFocus
            />
          </Field>
          <div className="grid gap-4 sm:grid-cols-3">
            <Field label="Expected amount (PKR)" required>
              <Input
                type="number"
                inputMode="decimal"
                min="0.01"
                step="0.01"
                value={tplForm.expected_amount}
                onChange={(e) => setTplForm({ ...tplForm, expected_amount: e.target.value })}
                placeholder="0.00"
              />
            </Field>
            <Field label="Category" required>
              <select
                className="input-base h-10"
                value={tplForm.category_id}
                onChange={(e) => setTplForm({ ...tplForm, category_id: e.target.value })}
              >
                <option value="">Select a category</option>
                {categories.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Due day" required hint="1–31, clamped to shorter months.">
              <Input
                type="number"
                min={1}
                max={31}
                value={tplForm.due_day}
                onChange={(e) => setTplForm({ ...tplForm, due_day: e.target.value })}
              />
            </Field>
          </div>
          <Checkbox
            label="Active — include this template when generating bills"
            checked={tplForm.is_active}
            onChange={(e) => setTplForm({ ...tplForm, is_active: e.target.checked })}
          />
          <div className="flex justify-end gap-2 border-t border-line pt-4">
            <Button type="button" variant="secondary" onClick={() => setOpenTemplate(false)} disabled={submitting}>
              Cancel
            </Button>
            <Button type="submit" loading={submitting} disabled={categories.length === 0}>
              {editTemplateId ? 'Save template' : 'Add template'}
            </Button>
          </div>
        </form>
      </Modal>

      {/* Payment modal */}
      <Modal
        open={openPay && payBill !== null}
        onClose={() => {
          if (!submitting) setOpenPay(false)
        }}
        title="Record payment"
        subtitle={payBill ? `${payBill.title} · remaining ${money(payBill.remaining_amount)}` : undefined}
        size="sm"
      >
        <form onSubmit={pay} className="space-y-4" noValidate>
          {formError && <ErrorBanner message={formError} />}
          {payBill && (
            <div className="grid grid-cols-3 gap-2 rounded-xl border border-line bg-panel p-3 text-xs">
              <div>
                <div className="text-faint">Bill amount</div>
                <div className="mt-0.5 font-bold text-ink tabular-nums">{money(payBill.amount)}</div>
              </div>
              <div>
                <div className="text-faint">Paid</div>
                <div className="mt-0.5 font-bold text-ink tabular-nums">{money(payBill.paid_amount)}</div>
              </div>
              <div className="text-right">
                <div className="text-faint">Remaining</div>
                <div className="mt-0.5 font-bold text-ink tabular-nums">{money(payBill.remaining_amount)}</div>
              </div>
            </div>
          )}
          <Field label="Payment amount (PKR)" required hint="Partial payments are allowed. Cannot exceed the remaining balance.">
            <Input
              type="number"
              inputMode="decimal"
              min="0.01"
              step="0.01"
              max={payBill ? payBill.remaining_amount : undefined}
              value={payForm.amount}
              onChange={(e) => setPayForm({ ...payForm, amount: e.target.value })}
              autoFocus
            />
          </Field>
          {payBill && (
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => setPayForm({ ...payForm, amount: payBill.remaining_amount })}
                className="cursor-pointer rounded-md border border-line bg-surface px-2.5 py-1 text-[11px] font-semibold text-muted transition hover:bg-hover hover:text-ink"
              >
                Full remaining ({money(payBill.remaining_amount)})
              </button>
              {toNumber(payBill.remaining_amount) > 1 && (
                <button
                  type="button"
                  onClick={() => setPayForm({ ...payForm, amount: (toNumber(payBill.remaining_amount) / 2).toFixed(2) })}
                  className="cursor-pointer rounded-md border border-line bg-surface px-2.5 py-1 text-[11px] font-semibold text-muted transition hover:bg-hover hover:text-ink"
                >
                  Half ({money(toNumber(payBill.remaining_amount) / 2)})
                </button>
              )}
            </div>
          )}
          <Field label="Payment date" required>
            <Input
              type="date"
              value={payForm.payment_date}
              onChange={(e) => setPayForm({ ...payForm, payment_date: e.target.value })}
            />
          </Field>
          <Field label="Notes">
            <Input
              value={payForm.notes}
              onChange={(e) => setPayForm({ ...payForm, notes: e.target.value })}
              maxLength={500}
              placeholder="Optional payment reference or note"
            />
          </Field>
          <div className="flex justify-end gap-2 border-t border-line pt-4">
            <Button type="button" variant="secondary" onClick={() => setOpenPay(false)} disabled={submitting}>
              Cancel
            </Button>
            <Button type="submit" loading={submitting}>
              Record payment
            </Button>
          </div>
        </form>
      </Modal>

      <ConfirmDialog
        open={delBill !== null}
        title="Delete fixed bill?"
        message={
          delBill ? (
            <>
              Delete <strong className="text-ink">{delBill.title}</strong> ({money(delBill.amount)})?
              {delBill.payments.length > 0 && (
                <span className="mt-2 block text-xs">
                  {delBill.payments.length} payment{delBill.payments.length === 1 ? '' : 's'} totaling {money(delBill.paid_amount)} will
                  also be removed from fixed expenses, totals and reports.
                </span>
              )}
            </>
          ) : (
            ''
          )
        }
        confirmLabel="Delete bill"
        loading={deleting}
        onConfirm={() => void confirmDeleteBill()}
        onCancel={() => {
          if (!deleting) setDelBill(null)
        }}
      />

      <ConfirmDialog
        open={delPayment !== null}
        title="Remove payment?"
        message={
          delPayment ? (
            <>
              Remove the payment of <strong className="text-ink">{money(delPayment.payment.amount)}</strong> dated{' '}
              {formatDate(delPayment.payment.payment_date)} from {delPayment.bill.title}? The bill will return to its previous
              unpaid or partially paid status.
            </>
          ) : (
            ''
          )
        }
        confirmLabel="Remove payment"
        loading={deleting}
        onConfirm={() => void confirmDeletePayment()}
        onCancel={() => {
          if (!deleting) setDelPayment(null)
        }}
      />

      <ConfirmDialog
        open={delTemplate !== null}
        title="Delete recurring template?"
        message={
          delTemplate ? (
            <>
              Delete the template <strong className="text-ink">{delTemplate.title}</strong>? This only works if it has never
              generated a bill. If it has generated bills before, deactivate it instead so history stays intact.
            </>
          ) : (
            ''
          )
        }
        confirmLabel="Delete template"
        loading={deleting}
        onConfirm={() => void deleteTemplate()}
        onCancel={() => {
          if (!deleting) setDelTemplate(null)
        }}
      />
    </div>
  )
}
