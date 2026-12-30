import { Fragment, useCallback, useEffect, useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  Banknote,
  CalendarDays,
  ChevronDown,
  ChevronUp,
  HandCoins,
  Phone,
  Plus,
  Trash2,
  Wallet,
} from 'lucide-react'
import { api } from '../../api'
import { useToast } from '../../context/ToastContext'
import { addMonths, currentMonth, formatDate, money, monthLabel, toNumber } from '../../utils/format'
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
  Segmented,
  Select,
  SummaryTile,
} from '../../components/ui'

interface LoanTx {
  id: number
  transaction_type: 'repayment' | 'receipt'
  amount: string
  transaction_date: string
  notes: string | null
  created_at: string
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
  transactions: LoanTx[]
}

interface Totals {
  borrowed_original: string
  borrowed_repaid: string
  borrowed_outstanding: string
  lent_original: string
  lent_received: string
  lent_outstanding: string
  repayments_made_total: string
  receipts_received_total: string
}

const EMPTY_TOTALS: Totals = {
  borrowed_original: '0.00',
  borrowed_repaid: '0.00',
  borrowed_outstanding: '0.00',
  lent_original: '0.00',
  lent_received: '0.00',
  lent_outstanding: '0.00',
  repayments_made_total: '0.00',
  receipts_received_total: '0.00',
}

function statusLabel(status: string): string {
  if (status === 'partial') return 'Partially settled'
  if (status === 'settled') return 'Settled'
  return 'Outstanding'
}

function today(): string {
  return new Date().toISOString().slice(0, 10)
}

export default function LoansPage({ mode = 'borrowed' }: { mode?: 'borrowed' | 'lent' }) {
  const isBorrowed = mode === 'borrowed'
  const [searchParams, setSearchParams] = useSearchParams()
  const { toast } = useToast()
  const [month, setMonth] = useState(searchParams.get('month') || currentMonth())
  const [items, setItems] = useState<Loan[]>([])
  const [totals, setTotals] = useState<Totals>(EMPTY_TOTALS)
  const [monthTotals, setMonthTotals] = useState({ borrowed_money: '0.00', lent_money: '0.00', borrowed_repayments_made: '0.00', lending_receipts_received: '0.00' })
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState('')
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState<'all' | 'outstanding' | 'partial' | 'settled'>('all')
  const [expanded, setExpanded] = useState<number | null>(null)

  const [openLoan, setOpenLoan] = useState(false)
  const [openTx, setOpenTx] = useState(false)
  const [txLoan, setTxLoan] = useState<Loan | null>(null)
  const [loanForm, setLoanForm] = useState({
    person_name: '',
    contact_number: '',
    original_amount: '',
    loan_date: today(),
    expected_return_date: '',
    description: '',
  })
  const [txForm, setTxForm] = useState({ amount: '', transaction_date: today(), notes: '' })
  const [formError, setFormError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [delLoan, setDelLoan] = useState<Loan | null>(null)
  const [delTx, setDelTx] = useState<{ loan: Loan; tx: LoanTx } | null>(null)
  const [deleting, setDeleting] = useState(false)

  const load = useCallback(
    async (quiet = false) => {
      if (!quiet) setRefreshing(true)
      try {
        const data = await api<{ items: Loan[]; totals: Totals; month_totals: typeof monthTotals }>(
          `/loans?month=${encodeURIComponent(month)}`,
        )
        setItems(data.items || [])
        setTotals(data.totals || EMPTY_TOTALS)
        if (data.month_totals) setMonthTotals(data.month_totals)
        setError('')
      } catch (err) {
        setError(err instanceof Error ? err.message : `Could not load ${isBorrowed ? 'borrowed' : 'lent'} records.`)
      } finally {
        setRefreshing(false)
        setLoading(false)
      }
    },
    [month, isBorrowed],
  )

  useEffect(() => {
    void load()
  }, [load])

  // Open the add modal automatically for quick actions (?add=1), then remove the param.
  useEffect(() => {
    if (searchParams.get('add') === '1') {
      setOpenLoan(true)
      setFormError('')
      const next = new URLSearchParams(searchParams)
      next.delete('add')
      setSearchParams(next, { replace: true })
    }
  }, [searchParams, setSearchParams])

  const typeItems = useMemo(() => items.filter((l) => l.loan_type === mode), [items, mode])

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    return typeItems.filter((l) => {
      if (statusFilter !== 'all' && l.status !== statusFilter) return false
      if (q && !`${l.person_name} ${l.contact_number || ''} ${l.description || ''}`.toLowerCase().includes(q)) return false
      return true
    })
  }, [typeItems, search, statusFilter])

  const activeCount = typeItems.filter((l) => toNumber(l.outstanding_amount) > 0).length
  const settledCount = typeItems.filter((l) => l.status === 'settled').length

  const openAddLoan = () => {
    setLoanForm({
      person_name: '',
      contact_number: '',
      original_amount: '',
      loan_date: today(),
      expected_return_date: '',
      description: '',
    })
    setFormError('')
    setOpenLoan(true)
  }

  const createLoan = async (e: FormEvent) => {
    e.preventDefault()
    setFormError('')
    if (!loanForm.person_name.trim()) {
      setFormError('Enter the person or lender name.')
      return
    }
    if (!(toNumber(loanForm.original_amount) > 0)) {
      setFormError('Enter an original amount greater than zero.')
      return
    }
    if (!loanForm.loan_date) {
      setFormError('Select the loan date.')
      return
    }
    if (loanForm.expected_return_date && loanForm.expected_return_date < loanForm.loan_date) {
      setFormError('Expected return date cannot be earlier than the loan date.')
      return
    }
    setSubmitting(true)
    try {
      const body: Record<string, string> = {
        loan_type: mode,
        person_name: loanForm.person_name.trim(),
        original_amount: loanForm.original_amount.trim(),
        loan_date: loanForm.loan_date,
      }
      if (loanForm.contact_number.trim()) body.contact_number = loanForm.contact_number.trim()
      if (loanForm.expected_return_date) body.expected_return_date = loanForm.expected_return_date
      if (loanForm.description.trim()) body.description = loanForm.description.trim()
      await api('/loans', { method: 'POST', body })
      setOpenLoan(false)
      toast({
        title: isBorrowed ? 'Borrowed money added' : 'Lent money added',
        description: `${loanForm.person_name.trim()} · ${money(loanForm.original_amount)}`,
        tone: 'success',
      })
      await load(true)
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Could not save the record.')
    } finally {
      setSubmitting(false)
    }
  }

  const inputMode = isBorrowed ? 'Repayment' : 'Receipt'

  const openAddTx = (loan: Loan) => {
    setTxLoan(loan)
    setTxForm({ amount: loan.outstanding_amount, transaction_date: today(), notes: '' })
    setFormError('')
    setOpenTx(true)
  }

  const addTransaction = async (e: FormEvent) => {
    e.preventDefault()
    if (!txLoan) return
    setFormError('')
    const amt = toNumber(txForm.amount)
    if (!(amt > 0)) {
      setFormError(`Enter a ${inputMode.toLowerCase()} amount greater than zero.`)
      return
    }
    if (amt > toNumber(txLoan.outstanding_amount)) {
      setFormError(`${inputMode} cannot exceed the outstanding balance of ${money(txLoan.outstanding_amount)}.`)
      return
    }
    if (!txForm.transaction_date) {
      setFormError('Select the transaction date.')
      return
    }
    setSubmitting(true)
    try {
      await api(`/loans/${txLoan.id}/transactions`, {
        method: 'POST',
        body: {
          amount: txForm.amount.trim(),
          transaction_date: txForm.transaction_date,
          notes: txForm.notes.trim(),
        },
      })
      setOpenTx(false)
      setTxLoan(null)
      toast({
        title: isBorrowed ? 'Repayment recorded' : 'Receipt recorded',
        description: `${txLoan.person_name} · ${money(txForm.amount)}`,
        tone: 'success',
      })
      await load(true)
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Could not record the transaction.')
    } finally {
      setSubmitting(false)
    }
  }

  const confirmDeleteLoan = async () => {
    if (!delLoan) return
    setDeleting(true)
    try {
      await api(`/loans/${delLoan.id}`, { method: 'DELETE' })
      toast({ title: 'Record deleted', description: delLoan.person_name, tone: 'success' })
      setDelLoan(null)
      await load(true)
    } catch (err) {
      toast({
        title: 'Could not delete record',
        description: err instanceof Error ? err.message : 'Remove its transactions first.',
        tone: 'error',
      })
      setDelLoan(null)
    } finally {
      setDeleting(false)
    }
  }

  const confirmDeleteTx = async () => {
    if (!delTx) return
    setDeleting(true)
    try {
      await api(`/loans/${delTx.loan.id}/transactions/${delTx.tx.id}`, { method: 'DELETE' })
      toast({ title: `${delTx.tx.transaction_type === 'repayment' ? 'Repayment' : 'Receipt'} removed`, tone: 'success' })
      setDelTx(null)
      await load(true)
    } catch (err) {
      toast({ title: 'Could not remove transaction', description: err instanceof Error ? err.message : 'Please try again.', tone: 'error' })
    } finally {
      setDeleting(false)
    }
  }

  if (loading) {
    return (
      <div>
        <PageHeader
          eyebrow="Udhar"
          title={isBorrowed ? 'Borrowed Money' : 'Lent Money'}
          subtitle={isBorrowed ? 'Money you borrowed and owe back.' : 'Money you lent and expect to receive back.'}
        />
        <PageSkeleton />
      </div>
    )
  }

  return (
    <div>
      <PageHeader
        eyebrow="Udhar"
        title={isBorrowed ? 'Borrowed Money' : 'Lent Money'}
        subtitle={
          isBorrowed
            ? 'Track money you borrowed and record repayments. Borrowed money is included in total expenses; repayments only reduce the outstanding balance.'
            : 'Track money you lent and record partial or full returns. Lent money is included in total income; returns only reduce the outstanding balance.'
        }
        actions={
          <>
            <div className="inline-flex h-10 items-center rounded-lg border border-line bg-surface p-1 shadow-card">
              <button
                type="button"
                onClick={() => setMonth(addMonths(month, -1))}
                className="inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-md text-muted hover:bg-hover hover:text-ink"
                aria-label="Previous month"
              >
                <CalendarDays className="h-4 w-4" />
              </button>
              <select
                value={month}
                onChange={(e) => setMonth(e.target.value)}
                className="h-8 cursor-pointer rounded-md border-0 bg-transparent px-1.5 text-[13px] font-semibold text-ink outline-none"
                aria-label="Month"
              >
                {Array.from(new Set([addMonths(month, -1), month, addMonths(month, 1), currentMonth()])).map((m) => (
                  <option key={m} value={m}>
                    {monthLabel(m)}
                  </option>
                ))}
              </select>
              <button
                type="button"
                onClick={() => setMonth(addMonths(month, 1))}
                className="inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-md text-muted hover:bg-hover hover:text-ink"
                aria-label="Next month"
              >
                <CalendarDays className="h-4 w-4 rotate-180" />
              </button>
            </div>
            <Button onClick={openAddLoan}>
              <Plus className="h-4 w-4" /> {isBorrowed ? 'Add borrowed' : 'Add lent'}
            </Button>
          </>
        }
      />

      {error && (
        <div className="mb-5">
          <ErrorBanner message={error} onRetry={() => void load()} />
        </div>
      )}

      <section className="mb-5 grid gap-3 min-[520px]:grid-cols-2 lg:grid-cols-4" aria-label="Summary">
        {isBorrowed ? (
          <>
            <SummaryTile
              label="Outstanding you owe"
              value={money(totals.borrowed_outstanding)}
              hint={`Across ${activeCount} active ${activeCount === 1 ? 'loan' : 'loans'} - repayments reduce this only`}
              icon={<HandCoins className="h-4 w-4" />}
            />
            <SummaryTile
              label="Borrowed this month"
              value={money(monthTotals.borrowed_money)}
              hint={`${monthLabel(month)} - original amount borrowed, included in total expenses`}
              icon={<CalendarDays className="h-4 w-4" />}
            />
            <SummaryTile
              label="Repaid this month"
              value={money(monthTotals.borrowed_repayments_made)}
              hint={`${monthLabel(month)} - separate; not counted again as an expense`}
              icon={<Banknote className="h-4 w-4" />}
            />
            <SummaryTile
              label="Original borrowed"
              value={money(totals.borrowed_original)}
              hint={`${typeItems.length} total ${typeItems.length === 1 ? 'record' : 'records'} - ${settledCount} settled - ${money(totals.borrowed_repaid)} repaid lifetime`}
              icon={<Wallet className="h-4 w-4" />}
            />
          </>
        ) : (
          <>
            <SummaryTile
              label="Outstanding receivable"
              value={money(totals.lent_outstanding)}
              hint={`Across ${activeCount} active ${activeCount === 1 ? 'loan' : 'loans'} - returns reduce this only`}
              icon={<Banknote className="h-4 w-4" />}
            />
            <SummaryTile
              label="Lent this month"
              value={money(monthTotals.lent_money)}
              hint={`${monthLabel(month)} - original amount lent, included in total income`}
              icon={<CalendarDays className="h-4 w-4" />}
            />
            <SummaryTile
              label="Received this month"
              value={money(monthTotals.lending_receipts_received)}
              hint={`${monthLabel(month)} - separate; not counted again as income`}
              icon={<HandCoins className="h-4 w-4" />}
            />
            <SummaryTile
              label="Original lent"
              value={money(totals.lent_original)}
              hint={`${typeItems.length} total ${typeItems.length === 1 ? 'record' : 'records'} - ${settledCount} settled - ${money(totals.lent_received)} received back lifetime`}
              icon={<Wallet className="h-4 w-4" />}
            />
          </>
        )}
      </section>

      <Card padded={false}>
        <div className="flex flex-wrap items-center gap-3 border-b border-line px-4 py-4 sm:px-5">
          <SearchInput
            value={search}
            onChange={setSearch}
            placeholder={isBorrowed ? 'Search lender name, phone or description…' : 'Search borrower name, phone or description…'}
            className="w-full sm:w-80"
          />
          <Segmented
            ariaLabel="Filter by status"
            value={statusFilter}
            onChange={setStatusFilter}
            options={[
              { value: 'all', label: `All (${typeItems.length})` },
              { value: 'outstanding', label: 'Outstanding' },
              { value: 'partial', label: 'Partial' },
              { value: 'settled', label: 'Settled' },
            ]}
            size="sm"
          />
          <div className="ml-auto text-xs text-muted">
            {refreshing ? 'Refreshing…' : `${filtered.length} of ${typeItems.length} shown`}
          </div>
        </div>

        {filtered.length === 0 ? (
          <EmptyState
            icon={isBorrowed ? <HandCoins className="h-5 w-5" /> : <Banknote className="h-5 w-5" />}
            title={
              typeItems.length === 0
                ? isBorrowed
                  ? 'No borrowed money recorded yet'
                  : 'No lent money recorded yet'
                : 'No records match your filters'
            }
            message={
              typeItems.length === 0
                ? isBorrowed
                  ? 'Add money you borrowed to track what you owe and record repayments as you pay it back.'
                  : 'Add money you lent to track what is owed to you and record returns as you receive them.'
                : 'Try a different search or status filter.'
            }
            action={
              typeItems.length === 0 ? (
                <Button onClick={openAddLoan}>
                  <Plus className="h-4 w-4" /> {isBorrowed ? 'Add borrowed money' : 'Add lent money'}
                </Button>
              ) : (
                <Button
                  variant="secondary"
                  onClick={() => {
                    setSearch('')
                    setStatusFilter('all')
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
              {filtered.map((l) => {
                const isOpen = expanded === l.id
                const settled = l.status === 'settled'
                return (
                  <article key={l.id} className="min-w-0 p-4">
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0 flex-1">
                        <h3 className="font-semibold break-words text-ink">{l.person_name}</h3>
                        {l.contact_number && (
                          <div className="mt-0.5 flex items-center gap-1 text-[11px] text-muted">
                            <Phone className="h-3 w-3 shrink-0" /> {l.contact_number}
                          </div>
                        )}
                        {l.description && <p className="mt-1 line-clamp-2 text-xs break-words text-faint">{l.description}</p>}
                      </div>
                      <Badge tone={settled ? 'gray' : l.status === 'partial' ? 'outline' : 'solid'}>{statusLabel(l.status)}</Badge>
                    </div>

                    <dl className="mt-3 grid grid-cols-3 gap-2 rounded-lg border border-line bg-panel p-2.5 text-[11px]">
                      <div className="min-w-0">
                        <dt className="text-muted">Original</dt>
                        <dd className="mt-0.5 font-semibold break-words text-ink tabular-nums">{money(l.original_amount)}</dd>
                      </div>
                      <div className="min-w-0">
                        <dt className="text-muted">Settled</dt>
                        <dd className="mt-0.5 font-semibold break-words text-muted tabular-nums">{money(l.settled_amount)}</dd>
                      </div>
                      <div className="min-w-0">
                        <dt className="text-muted">Outstanding</dt>
                        <dd className="mt-0.5 font-bold break-words text-ink tabular-nums">{money(l.outstanding_amount)}</dd>
                      </div>
                    </dl>

                    <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-muted">
                      <span>Loan date: {formatDate(l.loan_date)}</span>
                      <span>Expected return: {l.expected_return_date ? formatDate(l.expected_return_date) : '—'}</span>
                    </div>

                    <div className="mt-3 flex flex-wrap items-center justify-end gap-2 border-t border-line pt-3">
                      <Button size="sm" onClick={() => openAddTx(l)} disabled={settled} title={settled ? 'Fully settled' : undefined}>
                        {settled ? 'Settled' : isBorrowed ? 'Repay' : 'Record receipt'}
                      </Button>
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => setExpanded(isOpen ? null : l.id)}
                        aria-expanded={isOpen}
                        aria-label={`${isOpen ? 'Hide' : 'Show'} transactions for ${l.person_name}`}
                      >
                        {isOpen ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
                        History ({l.transactions.length})
                      </Button>
                      <Button
                        size="sm"
                        variant="secondary"
                        aria-label={`Delete ${l.person_name}`}
                        title={l.transactions.length > 0 ? 'Remove recorded transactions first' : 'Delete record'}
                        disabled={l.transactions.length > 0}
                        onClick={() => setDelLoan(l)}
                      >
                        <Trash2 className="h-3.5 w-3.5" /> Delete
                      </Button>
                    </div>

                    {isOpen && (
                      <div className="mt-3 rounded-lg border border-line bg-panel px-3 py-3">
                        <div className="mb-2 text-[11px] font-semibold tracking-wide text-muted uppercase">
                          {isBorrowed ? 'Repayment history' : 'Receipt history'}
                        </div>
                        {l.transactions.length === 0 ? (
                          <p className="text-xs text-muted">No {isBorrowed ? 'repayments' : 'receipts'} recorded yet.</p>
                        ) : (
                          <ul className="space-y-1.5">
                            {[...l.transactions]
                              .sort((a, b) => b.transaction_date.localeCompare(a.transaction_date))
                              .map((t) => (
                                <li key={t.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-surface px-3 py-2 text-xs">
                                  <span className="min-w-0">
                                    <span className="flex flex-wrap items-center gap-2">
                                      <Badge tone="outline" dot={false}>
                                        {t.transaction_type === 'repayment' ? 'Repayment' : 'Receipt'}
                                      </Badge>
                                      <span className="text-muted">{formatDate(t.transaction_date)}</span>
                                    </span>
                                    {t.notes && <span className="mt-0.5 block break-words text-faint">{t.notes}</span>}
                                  </span>
                                  <span className="flex items-center gap-2">
                                    <span className="font-bold text-ink tabular-nums">{money(t.amount)}</span>
                                    <Button
                                      size="sm"
                                      variant="secondary"
                                      onClick={() => setDelTx({ loan: l, tx: t })}
                                      aria-label={`Remove ${t.transaction_type} of ${money(t.amount)}`}
                                    >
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
              <table className="table-base min-w-[980px]">
                <thead>
                  <tr>
                    <th>Person</th>
                    <th className="text-right">Original</th>
                    <th className="text-right">Settled</th>
                    <th className="text-right">Outstanding</th>
                    <th>Status</th>
                    <th>Loan date</th>
                    <th>Expected return</th>
                    <th className="text-right">Actions</th>
                  </tr>
                </thead>
              <tbody>
                {filtered.map((l) => {
                  const isOpen = expanded === l.id
                  const settled = l.status === 'settled'
                  return (
                    <Fragment key={l.id}>
                      <tr>
                        <td>
                          <div className="font-semibold text-ink">{l.person_name}</div>
                          {l.contact_number && (
                            <div className="mt-0.5 flex items-center gap-1 text-[11px] text-muted">
                              <Phone className="h-3 w-3" /> {l.contact_number}
                            </div>
                          )}
                          {l.description && <div className="mt-0.5 max-w-[220px] truncate text-[11px] text-faint">{l.description}</div>}
                        </td>
                        <td className="text-right font-medium text-ink tabular-nums">{money(l.original_amount)}</td>
                        <td className="text-right text-muted tabular-nums">{money(l.settled_amount)}</td>
                        <td className="text-right font-bold text-ink tabular-nums">{money(l.outstanding_amount)}</td>
                        <td>
                          <Badge tone={settled ? 'gray' : l.status === 'partial' ? 'outline' : 'solid'}>{statusLabel(l.status)}</Badge>
                        </td>
                        <td className="text-xs text-muted">{formatDate(l.loan_date)}</td>
                        <td className="text-xs text-muted">{l.expected_return_date ? formatDate(l.expected_return_date) : '—'}</td>
                        <td>
                          <div className="flex flex-wrap items-center justify-end gap-1.5">
                            <Button size="sm" onClick={() => openAddTx(l)} disabled={settled} title={settled ? 'Fully settled' : undefined}>
                              {settled ? 'Settled' : isBorrowed ? 'Repay' : 'Record receipt'}
                            </Button>
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() => setExpanded(isOpen ? null : l.id)}
                              aria-expanded={isOpen}
                              aria-label={`${isOpen ? 'Hide' : 'Show'} transactions for ${l.person_name}`}
                            >
                              {isOpen ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
                              {l.transactions.length}
                            </Button>
                            <Button
                              size="sm"
                              variant="secondary"
                              aria-label={`Delete ${l.person_name}`}
                              title={l.transactions.length > 0 ? 'Remove recorded transactions first' : 'Delete record'}
                              disabled={l.transactions.length > 0}
                              onClick={() => setDelLoan(l)}
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </Button>
                          </div>
                        </td>
                      </tr>
                      {isOpen && (
                        <tr className="bg-panel/60">
                          <td colSpan={8} className="px-5 py-4">
                            <div className="mb-2 text-xs font-semibold tracking-wide text-muted uppercase">
                              {isBorrowed ? 'Repayment history' : 'Receipt history'}
                            </div>
                            {l.transactions.length === 0 ? (
                              <p className="text-xs text-muted">No {isBorrowed ? 'repayments' : 'receipts'} recorded yet.</p>
                            ) : (
                              <ul className="space-y-1.5">
                                {[...l.transactions]
                                  .sort((a, b) => b.transaction_date.localeCompare(a.transaction_date))
                                  .map((t) => (
                                    <li
                                      key={t.id}
                                      className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-surface px-3 py-2 text-xs"
                                    >
                                      <span className="flex flex-wrap items-center gap-2">
                                        <Badge tone="outline" dot={false}>
                                          {t.transaction_type === 'repayment' ? 'Repayment' : 'Receipt'}
                                        </Badge>
                                        <span className="text-muted">{formatDate(t.transaction_date)}</span>
                                        {t.notes && <span className="max-w-[280px] truncate text-faint">{t.notes}</span>}
                                      </span>
                                      <span className="flex items-center gap-3">
                                        <span className="font-bold text-ink tabular-nums">{money(t.amount)}</span>
                                        <Button
                                          size="sm"
                                          variant="secondary"
                                          onClick={() => setDelTx({ loan: l, tx: t })}
                                          aria-label={`Remove ${t.transaction_type} of ${money(t.amount)}`}
                                        >
                                          <Trash2 className="h-3.5 w-3.5" /> Remove
                                        </Button>
                                      </span>
                                    </li>
                                  ))}
                              </ul>
                            )}
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  )
                })}
              </tbody>
            </table>
            </div>
          </>
        )}
      </Card>

      {/* Add borrowed/lent modal */}
      <Modal
        open={openLoan}
        onClose={() => {
          if (!submitting) setOpenLoan(false)
        }}
        title={isBorrowed ? 'Add borrowed money' : 'Add lent money'}
        subtitle={
          isBorrowed
            ? 'Money you received as a loan. The original borrowed amount is included in total expenses for its loan month.'
            : 'Money you gave as a loan. The original lent amount is included in total income for its loan month.'
        }
        size="md"
      >
        <form onSubmit={createLoan} className="space-y-4" noValidate>
          {formError && <ErrorBanner message={formError} />}
          <div className="rounded-lg border border-line bg-panel px-3.5 py-2.5 text-xs text-muted">
            Type:{' '}
            <strong className="text-ink">
              {isBorrowed ? 'Borrowed (udhar — you owe money)' : 'Lent (someone owes you money)'}
            </strong>
          </div>
          <Field label={isBorrowed ? 'Lender name' : 'Borrower name'} required>
            <Input
              value={loanForm.person_name}
              onChange={(e) => setLoanForm({ ...loanForm, person_name: e.target.value })}
              maxLength={120}
              placeholder="Person or business name"
              autoFocus
            />
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Original amount (PKR)" required>
              <Input
                type="number"
                inputMode="decimal"
                min="0"
                step="0.01"
                value={loanForm.original_amount}
                onChange={(e) => setLoanForm({ ...loanForm, original_amount: e.target.value })}
                placeholder="0.00"
              />
            </Field>
            <Field label="Contact number">
              <Input
                value={loanForm.contact_number}
                onChange={(e) => setLoanForm({ ...loanForm, contact_number: e.target.value })}
                placeholder="Optional phone number"
                maxLength={40}
              />
            </Field>
            <Field label="Loan date" required>
              <Input
                type="date"
                value={loanForm.loan_date}
                onChange={(e) => setLoanForm({ ...loanForm, loan_date: e.target.value })}
              />
            </Field>
            <Field label="Expected return date" hint="Optional reminder for when it should be settled.">
              <Input
                type="date"
                value={loanForm.expected_return_date}
                onChange={(e) => setLoanForm({ ...loanForm, expected_return_date: e.target.value })}
              />
            </Field>
          </div>
          <Field label="Description / purpose">
            <Input
              value={loanForm.description}
              onChange={(e) => setLoanForm({ ...loanForm, description: e.target.value })}
              maxLength={300}
              placeholder="Optional note, e.g. medical expense or short-term help"
            />
          </Field>
          <div className="flex justify-end gap-2 border-t border-line pt-4">
            <Button type="button" variant="secondary" onClick={() => setOpenLoan(false)} disabled={submitting}>
              Cancel
            </Button>
            <Button type="submit" loading={submitting}>
              {isBorrowed ? 'Add borrowed money' : 'Add lent money'}
            </Button>
          </div>
        </form>
      </Modal>

      {/* Repayment / receipt modal */}
      <Modal
        open={openTx && txLoan !== null}
        onClose={() => {
          if (!submitting) setOpenTx(false)
        }}
        title={isBorrowed ? 'Record repayment' : 'Record receipt'}
        subtitle={txLoan ? `${txLoan.person_name} · outstanding ${money(txLoan.outstanding_amount)}` : undefined}
        size="sm"
      >
        <form onSubmit={addTransaction} className="space-y-4" noValidate>
          {formError && <ErrorBanner message={formError} />}
          {txLoan && (
            <div className="grid grid-cols-2 gap-2 rounded-xl border border-line bg-panel p-3 text-xs">
              <div>
                <div className="text-faint">Original {isBorrowed ? 'borrowed' : 'lent'}</div>
                <div className="mt-0.5 font-bold text-ink tabular-nums">{money(txLoan.original_amount)}</div>
              </div>
              <div className="text-right">
                <div className="text-faint">Outstanding</div>
                <div className="mt-0.5 font-bold text-ink tabular-nums">{money(txLoan.outstanding_amount)}</div>
              </div>
            </div>
          )}
          <Field
            label={`${inputMode} amount (PKR)`}
            required
            hint={`Capped at the outstanding balance of ${txLoan ? money(txLoan.outstanding_amount) : '—'}.`}
          >
            <Input
              type="number"
              inputMode="decimal"
              min="0.01"
              step="0.01"
              max={txLoan ? txLoan.outstanding_amount : undefined}
              value={txForm.amount}
              onChange={(e) => setTxForm({ ...txForm, amount: e.target.value })}
            />
          </Field>
          <div className="flex flex-wrap gap-2">
            {txLoan && (
              <>
                <button
                  type="button"
                  onClick={() => setTxForm({ ...txForm, amount: txLoan.outstanding_amount })}
                  className="cursor-pointer rounded-md border border-line bg-surface px-2.5 py-1 text-[11px] font-semibold text-muted transition hover:bg-hover hover:text-ink"
                >
                  Full balance ({money(txLoan.outstanding_amount)})
                </button>
                <button
                  type="button"
                  onClick={() => setTxForm({ ...txForm, amount: (toNumber(txLoan.outstanding_amount) / 2).toFixed(2) })}
                  className="cursor-pointer rounded-md border border-line bg-surface px-2.5 py-1 text-[11px] font-semibold text-muted transition hover:bg-hover hover:text-ink"
                >
                  Half balance
                </button>
              </>
            )}
          </div>
          <Field label="Date" required>
            <Input
              type="date"
              value={txForm.transaction_date}
              onChange={(e) => setTxForm({ ...txForm, transaction_date: e.target.value })}
            />
          </Field>
          <Field label="Notes">
            <Input
              value={txForm.notes}
              onChange={(e) => setTxForm({ ...txForm, notes: e.target.value })}
              maxLength={300}
              placeholder="Optional note about this payment"
            />
          </Field>
          <div className="flex justify-end gap-2 border-t border-line pt-4">
            <Button type="button" variant="secondary" onClick={() => setOpenTx(false)} disabled={submitting}>
              Cancel
            </Button>
            <Button type="submit" loading={submitting}>
              Record {inputMode.toLowerCase()}
            </Button>
          </div>
        </form>
      </Modal>

      <ConfirmDialog
        open={delLoan !== null}
        title={isBorrowed ? 'Delete borrowed record?' : 'Delete lent record?'}
        message={
          delLoan ? (
            <>
              Delete <strong className="text-ink">{delLoan.person_name}</strong>&apos;s {isBorrowed ? 'borrowed' : 'lent'} record of{' '}
              {money(delLoan.original_amount)}? This cannot be undone.
            </>
          ) : (
            ''
          )
        }
        confirmLabel="Delete record"
        loading={deleting}
        onConfirm={() => void confirmDeleteLoan()}
        onCancel={() => {
          if (!deleting) setDelLoan(null)
        }}
      />

      <ConfirmDialog
        open={delTx !== null}
        title={`Remove ${isBorrowed ? 'repayment' : 'receipt'}?`}
        message={
          delTx ? (
            <>
              Remove the {delTx.tx.transaction_type === 'repayment' ? 'repayment' : 'receipt'} of{' '}
              <strong className="text-ink">{money(delTx.tx.amount)}</strong> dated {formatDate(delTx.tx.transaction_date)}? The
              outstanding balance for {delTx.loan.person_name} will be restored.
            </>
          ) : (
            ''
          )
        }
        confirmLabel="Remove transaction"
        loading={deleting}
        onConfirm={() => void confirmDeleteTx()}
        onCancel={() => {
          if (!deleting) setDelTx(null)
        }}
      />
    </div>
  )
}
