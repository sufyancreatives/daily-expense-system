import { useCallback, useEffect, useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import { FolderKanban, Pencil, Plus, Power, Trash2 } from 'lucide-react'
import { api } from '../../api'
import { useToast } from '../../context/ToastContext'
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
  Segmented,
  Select,
} from '../../components/ui'

interface Category {
  id: number
  name: string
  is_active: boolean
  expense_type?: 'fixed' | 'daily'
}

type Kind = 'income' | 'expense_fixed' | 'expense_daily'
type StatusFilter = 'all' | 'active' | 'inactive'

const KIND_LABELS: Record<Kind, string> = {
  income: 'Income',
  expense_fixed: 'Fixed expenses',
  expense_daily: 'Daily expenses',
}

const KIND_DESCRIPTIONS: Record<Kind, string> = {
  income: 'Income categories group salary, business, freelance and other money you receive.',
  expense_fixed: 'Fixed categories are used for recurring monthly bills such as rent, utilities and subscriptions.',
  expense_daily: 'Daily categories are used for everyday and one-off spending such as groceries, transport and dining.',
}

export default function CategoriesPage() {
  const { toast } = useToast()
  const [data, setData] = useState<{ income: Category[]; expense_fixed: Category[]; expense_daily: Category[] } | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [kind, setKind] = useState<Kind>('income')
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('all')

  const [open, setOpen] = useState(false)
  const [editId, setEditId] = useState<number | null>(null)
  const [form, setForm] = useState<{ name: string; expense_type: 'fixed' | 'daily'; is_active: boolean }>({
    name: '',
    expense_type: 'fixed',
    is_active: true,
  })
  const [formError, setFormError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [togglingId, setTogglingId] = useState<number | null>(null)

  const [delCategory, setDelCategory] = useState<{ id: number; name: string; kind: Kind } | null>(null)
  const [deleting, setDeleting] = useState(false)

  const load = useCallback(async (quiet = false) => {
    if (!quiet) setLoading(true)
    try {
      const d = await api<{ income: Category[]; expense_fixed: Category[]; expense_daily: Category[] }>(
        '/categories?include_inactive=true',
      )
      setData({
        income: d.income || [],
        expense_fixed: d.expense_fixed || [],
        expense_daily: d.expense_daily || [],
      })
      setError('')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load categories.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  useEffect(() => {
    setSearch('')
    setStatusFilter('all')
  }, [kind])

  const allForKind: Category[] = useMemo(() => data?.[kind] || [], [data, kind])

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    return allForKind.filter((c) => {
      if (statusFilter === 'active' && !c.is_active) return false
      if (statusFilter === 'inactive' && c.is_active) return false
      if (q && !c.name.toLowerCase().includes(q)) return false
      return true
    })
  }, [allForKind, search, statusFilter])

  const counts = useMemo(
    () => ({
      income: data?.income.length || 0,
      expense_fixed: data?.expense_fixed.length || 0,
      expense_daily: data?.expense_daily.length || 0,
    }),
    [data],
  )

  const activeInKind = allForKind.filter((c) => c.is_active).length

  const openAdd = () => {
    setEditId(null)
    setForm({
      name: '',
      expense_type: kind === 'expense_daily' ? 'daily' : 'fixed',
      is_active: true,
    })
    setFormError('')
    setOpen(true)
  }

  const openEdit = (c: Category) => {
    setEditId(c.id)
    setForm({
      name: c.name,
      expense_type: c.expense_type || (kind === 'expense_daily' ? 'daily' : 'fixed'),
      is_active: c.is_active,
    })
    setFormError('')
    setOpen(true)
  }

  const save = async (e: FormEvent) => {
    e.preventDefault()
    setFormError('')
    const name = form.name.trim()
    if (!name) {
      setFormError('Enter a category name.')
      return
    }
    if (name.length > 100) {
      setFormError('Category name must be 100 characters or fewer.')
      return
    }
    setSubmitting(true)
    try {
      if (kind === 'income') {
        const body: Record<string, unknown> = { name }
        if (editId != null) body.is_active = form.is_active
        if (editId != null) await api(`/categories/income/${editId}`, { method: 'PUT', body })
        else await api('/categories/income', { method: 'POST', body })
      } else {
        const body: Record<string, unknown> = { name, expense_type: form.expense_type }
        if (editId != null) body.is_active = form.is_active
        if (editId != null) await api(`/categories/expense/${editId}`, { method: 'PUT', body })
        else await api('/categories/expense', { method: 'POST', body })
      }
      toast({
        title: editId != null ? 'Category updated' : 'Category added',
        description: `${name} · ${KIND_LABELS[kind]}`,
        tone: 'success',
      })
      setOpen(false)
      setEditId(null)
      await load(true)
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Could not save the category.')
    } finally {
      setSubmitting(false)
    }
  }

  const toggle = async (c: Category) => {
    setTogglingId(c.id)
    try {
      const path = kind === 'income' ? 'income' : 'expense'
      const body: Record<string, unknown> = { name: c.name, is_active: !c.is_active }
      if (kind !== 'income') body.expense_type = c.expense_type || (kind === 'expense_daily' ? 'daily' : 'fixed')
      await api(`/categories/${path}/${c.id}`, { method: 'PUT', body })
      toast({
        title: c.is_active ? 'Category deactivated' : 'Category activated',
        description: `${c.name} is now ${c.is_active ? 'inactive and hidden from new records' : 'active and available for new records'}.`,
        tone: 'success',
      })
      await load(true)
    } catch (err) {
      toast({ title: 'Could not update category', description: err instanceof Error ? err.message : 'Please try again.', tone: 'error' })
    } finally {
      setTogglingId(null)
    }
  }

  const confirmDelete = async () => {
    if (!delCategory) return
    setDeleting(true)
    try {
      const path = delCategory.kind === 'income' ? 'income' : 'expense'
      await api(`/categories/${path}/${delCategory.id}`, { method: 'DELETE' })
      toast({ title: 'Category deleted', description: `${delCategory.name} was removed.`, tone: 'success' })
      setDelCategory(null)
      await load(true)
    } catch (err) {
      const message = err instanceof Error ? err.message : 'This category is in use. Deactivate it instead.'
      toast({ title: 'Could not delete category', description: message, tone: 'error' })
      setDelCategory(null)
    } finally {
      setDeleting(false)
    }
  }

  if (loading) {
    return (
      <div>
        <PageHeader eyebrow="Organisation" title="Categories" subtitle="Organize income and expenses with safe, workspace-scoped categories." />
        <PageSkeleton />
      </div>
    )
  }

  return (
    <div>
      <PageHeader
        eyebrow="Organisation"
        title="Categories"
        subtitle="Income, fixed expense and daily expense categories for your household. Inactive categories stay on historical records but cannot be selected for new ones."
        actions={
          <Button onClick={openAdd}>
            <Plus className="h-4 w-4" /> Add {kind === 'income' ? 'income' : kind === 'expense_fixed' ? 'fixed' : 'daily'} category
          </Button>
        }
      />

      {error && (
        <div className="mb-5">
          <ErrorBanner message={error} onRetry={() => void load()} />
        </div>
      )}

      <div className="mb-5 grid gap-3 min-[520px]:grid-cols-3" role="tablist" aria-label="Category groups">
        {(Object.keys(KIND_LABELS) as Kind[]).map((k) => {
          const active = kind === k
          return (
            <button
              key={k}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setKind(k)}
              className={`cursor-pointer rounded-xl border px-4 py-3.5 text-left transition ${
                active
                  ? 'border-brand bg-brand text-brand-ink shadow-card'
                  : 'border-line bg-surface text-ink hover:border-brand/30 hover:bg-hover'
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-sm font-bold tracking-tight">{KIND_LABELS[k]}</span>
                <span
                  className={`rounded-full px-2 py-0.5 text-[11px] font-bold tabular-nums ${
                    active ? 'bg-brand-ink/15 text-brand-ink' : 'bg-soft text-muted'
                  }`}
                >
                  {counts[k]}
                </span>
              </div>
              <p className={`mt-1 text-[11px] leading-relaxed ${active ? 'opacity-80' : 'text-muted'}`}>
                {KIND_DESCRIPTIONS[k]}
              </p>
            </button>
          )
        })}
      </div>

      <Card padded={false}>
        <div className="flex flex-wrap items-center gap-3 border-b border-line px-4 py-4 sm:px-5">
          <SearchInput
            value={search}
            onChange={setSearch}
            placeholder={`Search ${KIND_LABELS[kind].toLowerCase()}…`}
            className="w-full sm:w-72"
          />
          <Segmented
            ariaLabel="Filter by status"
            value={statusFilter}
            onChange={setStatusFilter}
            size="sm"
            options={[
              { value: 'all', label: `All (${allForKind.length})` },
              { value: 'active', label: `Active (${activeInKind})` },
              { value: 'inactive', label: `Inactive (${allForKind.length - activeInKind})` },
            ]}
          />
          <div className="ml-auto text-xs text-muted">
            {filtered.length} of {allForKind.length} shown
          </div>
        </div>

        {filtered.length === 0 ? (
          <EmptyState
            icon={<FolderKanban className="h-5 w-5" />}
            title={
              allForKind.length === 0
                ? `No ${KIND_LABELS[kind].toLowerCase()} categories yet`
                : 'No categories match your search'
            }
            message={
              allForKind.length === 0
                ? `${KIND_DESCRIPTIONS[kind]} Add your first category to start recording records.`
                : 'Try a different search term or status filter.'
            }
            action={
              allForKind.length === 0 ? (
                <Button onClick={openAdd}>
                  <Plus className="h-4 w-4" /> Add category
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
              {filtered.map((c) => (
                <article key={c.id} className="min-w-0 p-4">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0 flex-1">
                      <h3 className={`font-semibold break-words ${c.is_active ? 'text-ink' : 'text-muted line-through decoration-line'}`}>{c.name}</h3>
                      {kind !== 'income' && (
                        <div className="mt-1 text-xs text-muted">
                          {c.expense_type === 'daily' || kind === 'expense_daily' ? 'Daily expense' : 'Fixed expense'}
                        </div>
                      )}
                    </div>
                    {c.is_active ? (
                      <Badge tone="solid">Active</Badge>
                    ) : (
                      <Badge tone="gray" dot={false}>
                        Inactive
                      </Badge>
                    )}
                  </div>
                  <div className="mt-3 flex flex-wrap justify-end gap-2 border-t border-line pt-3">
                    <Button size="sm" variant="secondary" onClick={() => openEdit(c)} aria-label={`Edit ${c.name}`}>
                      <Pencil className="h-3.5 w-3.5" /> Edit
                    </Button>
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => void toggle(c)}
                      loading={togglingId === c.id}
                      disabled={togglingId !== null}
                      aria-label={`${c.is_active ? 'Deactivate' : 'Activate'} ${c.name}`}
                    >
                      {togglingId !== c.id && <Power className="h-3.5 w-3.5" />}
                      {c.is_active ? 'Deactivate' : 'Activate'}
                    </Button>
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => setDelCategory({ id: c.id, name: c.name, kind })}
                      aria-label={`Delete ${c.name}`}
                      title="Delete is only allowed when the category is not used by any record"
                    >
                      <Trash2 className="h-3.5 w-3.5" /> Delete
                    </Button>
                  </div>
                </article>
              ))}
            </div>
            <div className="table-scroll hidden md:block">
              <table className="table-base min-w-[560px]">
                <thead>
                  <tr>
                    <th>Category</th>
                    {kind !== 'income' && <th>Type</th>}
                    <th>Status</th>
                    <th className="text-right">Actions</th>
                  </tr>
                </thead>
              <tbody>
                {filtered.map((c) => (
                  <tr key={c.id}>
                    <td>
                      <span className={`font-semibold ${c.is_active ? 'text-ink' : 'text-muted line-through decoration-line'}`}>
                        {c.name}
                      </span>
                    </td>
                    {kind !== 'income' && (
                      <td className="text-xs text-muted">
                        {c.expense_type === 'daily' || kind === 'expense_daily' ? 'Daily expense' : 'Fixed expense'}
                      </td>
                    )}
                    <td>
                      {c.is_active ? (
                        <Badge tone="solid">Active</Badge>
                      ) : (
                        <Badge tone="gray" dot={false}>
                          Inactive
                        </Badge>
                      )}
                    </td>
                    <td>
                      <div className="flex flex-wrap items-center justify-end gap-1.5">
                        <Button size="sm" variant="secondary" onClick={() => openEdit(c)} aria-label={`Edit ${c.name}`}>
                          <Pencil className="h-3.5 w-3.5" /> Edit
                        </Button>
                        <Button
                          size="sm"
                          variant="secondary"
                          onClick={() => void toggle(c)}
                          loading={togglingId === c.id}
                          disabled={togglingId !== null}
                          aria-label={`${c.is_active ? 'Deactivate' : 'Activate'} ${c.name}`}
                        >
                          {togglingId !== c.id && <Power className="h-3.5 w-3.5" />}
                          {c.is_active ? 'Deactivate' : 'Activate'}
                        </Button>
                        <Button
                          size="sm"
                          variant="secondary"
                          onClick={() => setDelCategory({ id: c.id, name: c.name, kind })}
                          aria-label={`Delete ${c.name}`}
                          title="Delete is only allowed when the category is not used by any record"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            </div>
          </>
        )}
      </Card>

      <p className="mt-4 text-[11px] leading-relaxed text-faint">
        Safe delete: categories that are referenced by any income, expense or recurring template cannot be deleted. The server rejects the
        delete request and keeps your history intact — deactivate the category instead to hide it from new entries.
      </p>

      <Modal
        open={open}
        onClose={() => {
          if (!submitting) setOpen(false)
        }}
        title={editId != null ? 'Edit category' : `Add ${kind === 'income' ? 'income' : kind === 'expense_fixed' ? 'fixed expense' : 'daily expense'} category`}
        subtitle={KIND_DESCRIPTIONS[kind]}
        size="sm"
      >
        <form onSubmit={save} className="space-y-4" noValidate>
          {formError && <ErrorBanner message={formError} />}
          <Field label="Category name" required>
            <Input
              value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
              maxLength={100}
              placeholder={kind === 'income' ? 'e.g. Salary, Freelance' : kind === 'expense_fixed' ? 'e.g. Rent, Electricity' : 'e.g. Groceries, Fuel'}
              autoFocus
            />
          </Field>
          {kind !== 'income' && (
            <Field
              label="Expense type"
              required
              hint="Fixed categories are used for monthly bills and templates; daily categories are used for everyday spending. Changing the type is only allowed if the category is not used by any record."
            >
              <Select
                value={form.expense_type}
                onChange={(e) => setForm({ ...form, expense_type: e.target.value as 'fixed' | 'daily' })}
              >
                <option value="fixed">Fixed — recurring monthly bills</option>
                <option value="daily">Daily — everyday / extra spending</option>
              </Select>
            </Field>
          )}
          <Checkbox
            label="Active"
            description={
              form.is_active
                ? 'This category can be selected when adding new records.'
                : 'Inactive categories stay on existing records but are hidden from new entries.'
            }
            checked={form.is_active}
            onChange={(e) => setForm({ ...form, is_active: e.target.checked })}
          />
          <div className="flex justify-end gap-2 border-t border-line pt-4">
            <Button type="button" variant="secondary" onClick={() => setOpen(false)} disabled={submitting}>
              Cancel
            </Button>
            <Button type="submit" loading={submitting}>
              {editId != null ? 'Save changes' : 'Add category'}
            </Button>
          </div>
        </form>
      </Modal>

      <ConfirmDialog
        open={delCategory !== null}
        title="Delete category?"
        message={
          delCategory ? (
            <>
              Delete <strong className="text-ink">{delCategory.name}</strong> from {KIND_LABELS[delCategory.kind].toLowerCase()}? This only
              succeeds if no income, expense or template references it. Categories in use are protected — you will be asked to deactivate
              them instead.
            </>
          ) : (
            ''
          )
        }
        confirmLabel="Delete category"
        loading={deleting}
        onConfirm={() => void confirmDelete()}
        onCancel={() => {
          if (!deleting) setDelCategory(null)
        }}
      />
    </div>
  )
}
