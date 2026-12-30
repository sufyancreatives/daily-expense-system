import { useCallback, useEffect, useState } from 'react'
import { Eye, FileText, RefreshCw, ShieldCheck, SlidersHorizontal, X } from 'lucide-react'
import { api } from '../../api'
import { useToast } from '../../context/ToastContext'
import { formatDateTime } from '../../utils/format'
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  Modal,
  PageHeader,
  PageSkeleton,
  Pagination,
  SearchInput,
  Select,
  SummaryTile,
} from '../../components/ui'

interface AuditLog {
  id: number
  admin_id: number | null
  admin_name: string | null
  admin_email: string | null
  action: string
  target_user_id: number | null
  target_email: string | null
  details: string | null
  ip_address: string | null
  created_at: string
}

const PAGE_SIZE = 20

function humanizeAction(action: string): string {
  if (!action) return 'Unknown action'
  const words = action.split(/[._-]+/).filter(Boolean)
  const text = words.join(' ')
  return text.charAt(0).toUpperCase() + text.slice(1)
}

function actionBadgeTone(action: string): 'solid' | 'outline' | 'gray' {
  const a = action.toLowerCase()
  if (a.includes('suspend') || a.includes('deleted') || a.includes('revok')) return 'solid'
  if (a.includes('created') || a.includes('granted') || a.includes('restored')) return 'outline'
  return 'gray'
}

export default function AdminAuditLogsPage() {
  const { toast } = useToast()
  const [logs, setLogs] = useState<AuditLog[]>([])
  const [total, setTotal] = useState(0)
  const [actions, setActions] = useState<string[]>([])
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState('')

  const [searchInput, setSearchInput] = useState('')
  const [search, setSearch] = useState('')
  const [action, setAction] = useState('')
  const [page, setPage] = useState(1)
  const [selected, setSelected] = useState<AuditLog | null>(null)
  const [filtersOpen, setFiltersOpen] = useState(false)

  // Debounce the search box so the API is not queried on every keystroke.
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setSearch(searchInput.trim())
      setPage(1)
    }, 350)
    return () => window.clearTimeout(timer)
  }, [searchInput])

  useEffect(() => {
    setPage(1)
  }, [action])

  const load = useCallback(
    async (quiet = false) => {
      if (quiet) setRefreshing(true)
      else setLoading(true)
      const qs = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) })
      if (search) qs.set('search', search)
      if (action) qs.set('action', action)
      try {
        const data = await api<{
          items: AuditLog[]
          total: number
          page: number
          page_size: number
          pages: number
          actions: string[]
        }>(`/admin/audit-logs?${qs.toString()}`, { admin: true })
        setLogs(data.items || [])
        setTotal(data.total || 0)
        if (Array.isArray(data.actions)) setActions(data.actions)
        if (data.pages && page > data.pages) setPage(data.pages)
        setError('')
      } catch (err) {
        const message = err instanceof Error ? err.message : 'Could not load audit logs.'
        setError(message)
        if (quiet) toast({ title: 'Refresh failed', description: message, tone: 'error' })
      } finally {
        setLoading(false)
        setRefreshing(false)
      }
    },
    [page, search, action, toast],
  )

  useEffect(() => {
    void load()
  }, [load])

  const filtersActive = Boolean(search || action)

  const clearFilters = () => {
    setSearchInput('')
    setSearch('')
    setAction('')
    setPage(1)
  }

  return (
    <div>
      <PageHeader
        eyebrow="Super Admin"
        title="Audit Logs"
        subtitle="Every administrative action across the platform is recorded here with the actor, target, reason or details, IP address and timestamp. Audit entries cannot be edited or deleted."
        actions={
          <Button variant="secondary" onClick={() => void load(true)} loading={refreshing}>
            {!refreshing && <RefreshCw className="h-4 w-4" />} Refresh
          </Button>
        }
      />

      {error && (
        <div className="mb-5">
          <ErrorBanner message={error} onRetry={() => void load()} />
        </div>
      )}

      <section className="mb-5 grid gap-3 min-[520px]:grid-cols-2 lg:grid-cols-3" aria-label="Audit log summary">
        <SummaryTile
          label="Matching entries"
          value={total.toLocaleString('en-GB')}
          hint={filtersActive ? 'Filtered by search and/or action' : 'All recorded admin actions'}
          icon={<FileText className="h-4 w-4" />}
        />
        <SummaryTile
          label="Action types"
          value={actions.length}
          hint="Distinct audit actions recorded on the platform"
          icon={<ShieldCheck className="h-4 w-4" />}
        />
        <SummaryTile
          label="Current page"
          value={`${page} of ${Math.max(1, Math.ceil(total / PAGE_SIZE))}`}
          hint={`${PAGE_SIZE} entries per page, newest first`}
          icon={<Eye className="h-4 w-4" />}
        />
      </section>

      <Card padded={false}>
        <div className="flex flex-wrap items-center gap-2.5 border-b border-line px-4 py-4 sm:px-5">
          <SearchInput
            value={searchInput}
            onChange={setSearchInput}
            placeholder="Search action, admin, target or details…"
            className="w-full sm:w-80"
          />
          <Button
            type="button"
            size="sm"
            variant="secondary"
            className="w-full sm:w-auto md:hidden"
            onClick={() => setFiltersOpen((v) => !v)}
            aria-expanded={filtersOpen}
            aria-controls="admin-audit-advanced-filters"
          >
            <SlidersHorizontal className="h-3.5 w-3.5" /> Filters{action ? ' (active)' : ''}
          </Button>
          <div
            id="admin-audit-advanced-filters"
            className={`w-full flex-col gap-2.5 sm:flex-row sm:flex-wrap sm:items-center md:flex md:w-auto md:flex-row ${
              filtersOpen ? 'flex' : 'hidden'
            }`}
          >
            <Select
              value={action}
              onChange={(e) => setAction(e.target.value)}
              aria-label="Filter by action type"
              className="h-10 w-full text-xs sm:w-auto sm:min-w-[190px]"
            >
              <option value="">All actions</option>
              {actions.map((a) => (
                <option key={a} value={a}>
                  {humanizeAction(a)}
                </option>
              ))}
            </Select>
            {filtersActive && (
              <Button size="sm" variant="ghost" onClick={clearFilters} className="w-full sm:w-auto">
                <X className="h-3.5 w-3.5" /> Clear filters
              </Button>
            )}
          </div>
          <div className="ml-auto text-xs text-muted">
            {refreshing ? 'Refreshing…' : `${logs.length} of ${total} entries on this page`}
          </div>
        </div>

        {loading ? (
          <div className="space-y-2 p-5" role="status" aria-label="Loading audit logs">
            {Array.from({ length: 7 }).map((_, i) => (
              <div key={i} className="flex items-center gap-4">
                <div className="hf-skeleton h-4 w-28 rounded" />
                <div className="hf-skeleton h-4 flex-1 rounded" />
                <div className="hf-skeleton h-4 w-32 rounded" />
                <div className="hf-skeleton h-8 w-16 rounded-lg" />
              </div>
            ))}
          </div>
        ) : logs.length === 0 ? (
          <EmptyState
            icon={<FileText className="h-5 w-5" />}
            title={filtersActive ? 'No audit entries match these filters' : 'No audit log entries yet'}
            message={
              filtersActive
                ? 'Try a different search term or action type.'
                : 'Administrative actions such as user changes, support access, settings updates and backups will be recorded here.'
            }
            action={
              filtersActive ? (
                <Button variant="secondary" onClick={clearFilters}>
                  Clear all filters
                </Button>
              ) : undefined
            }
          />
        ) : (
          <>
            <div className="divide-y divide-line md:hidden">
              {logs.map((l) => (
                <article key={l.id} className="min-w-0 p-4">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <Badge tone={actionBadgeTone(l.action)} dot={false}>
                      {humanizeAction(l.action)}
                    </Badge>
                    <span className="text-[11px] text-muted">{formatDateTime(l.created_at)}</span>
                  </div>
                  <div className="mt-2 text-sm font-medium break-words text-ink">{l.admin_name || l.admin_email || 'System'}</div>
                  {l.admin_name && l.admin_email && <div className="mt-0.5 text-[11px] break-all text-faint">{l.admin_email}</div>}
                  <dl className="mt-3 grid gap-2 text-xs">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <dt className="text-muted">Target user</dt>
                      <dd className="min-w-0 text-right break-all text-muted">
                        {l.target_email || (l.target_user_id ? `User #${l.target_user_id}` : '—')}
                      </dd>
                    </div>
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <dt className="text-muted">IP address</dt>
                      <dd className="font-mono text-[11px] text-muted">{l.ip_address || '—'}</dd>
                    </div>
                    <div>
                      <dt className="text-muted">Details</dt>
                      <dd className="mt-0.5 line-clamp-3 break-words text-muted">{l.details || '—'}</dd>
                    </div>
                  </dl>
                  <div className="mt-3 flex justify-end border-t border-line pt-3">
                    <Button size="sm" variant="secondary" onClick={() => setSelected(l)} aria-label="View audit entry details">
                      <Eye className="h-3.5 w-3.5" /> View details
                    </Button>
                  </div>
                </article>
              ))}
            </div>
            <div className="table-scroll hidden md:block">
              <table className="table-base min-w-[1060px]">
                <thead>
                  <tr>
                    <th>When</th>
                    <th>Administrator</th>
                    <th>Action</th>
                    <th>Target user</th>
                    <th>Details</th>
                    <th>IP address</th>
                    <th className="text-right">View</th>
                  </tr>
                </thead>
                <tbody>
                  {logs.map((l) => (
                    <tr key={l.id}>
                      <td className="text-xs whitespace-nowrap text-muted">{formatDateTime(l.created_at)}</td>
                      <td>
                        <div className="max-w-[190px] truncate text-sm font-medium text-ink">
                          {l.admin_name || l.admin_email || 'System'}
                        </div>
                        {l.admin_name && l.admin_email && (
                          <div className="max-w-[190px] truncate text-[11px] text-faint">{l.admin_email}</div>
                        )}
                      </td>
                      <td>
                        <Badge tone={actionBadgeTone(l.action)} dot={false}>
                          {humanizeAction(l.action)}
                        </Badge>
                      </td>
                      <td className="max-w-[220px] truncate text-xs text-muted">
                        {l.target_email || (l.target_user_id ? `User #${l.target_user_id}` : '—')}
                      </td>
                      <td className="max-w-[280px] truncate text-xs text-muted" title={l.details || ''}>
                        {l.details || '—'}
                      </td>
                      <td className="font-mono text-[11px] whitespace-nowrap text-muted">{l.ip_address || '—'}</td>
                      <td className="text-right">
                        <Button size="sm" variant="secondary" onClick={() => setSelected(l)} aria-label="View audit entry details">
                          <Eye className="h-3.5 w-3.5" /> View
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pagination page={page} pageSize={PAGE_SIZE} total={total} onChange={setPage} />
          </>
        )}
      </Card>

      <p className="mt-4 text-[11px] leading-relaxed text-faint">
        Audit logs include platform administration events only. They never contain user passwords, session tokens, backup keys or private
        household financial records. Support-access views are recorded as individual audit entries with the grant reference.
      </p>

      <Modal
        open={selected !== null}
        onClose={() => setSelected(null)}
        title="Audit log entry"
        subtitle={selected ? `Entry #${selected.id} · ${formatDateTime(selected.created_at)}` : undefined}
        size="md"
      >
        {selected && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={actionBadgeTone(selected.action)} dot={false}>
                {humanizeAction(selected.action)}
              </Badge>
              <span className="font-mono text-[11px] text-faint">{selected.action}</span>
            </div>
            <dl className="grid gap-3 text-sm sm:grid-cols-2">
              <div className="rounded-xl border border-line bg-panel px-3.5 py-3">
                <dt className="text-[10px] font-semibold tracking-wide text-faint uppercase">Administrator</dt>
                <dd className="mt-1 font-medium text-ink">{selected.admin_name || 'Unknown administrator'}</dd>
                {selected.admin_email && <dd className="text-xs text-muted">{selected.admin_email}</dd>}
                {selected.admin_id != null && <dd className="mt-0.5 font-mono text-[11px] text-faint">Admin #{selected.admin_id}</dd>}
              </div>
              <div className="rounded-xl border border-line bg-panel px-3.5 py-3">
                <dt className="text-[10px] font-semibold tracking-wide text-faint uppercase">Target user</dt>
                <dd className="mt-1 font-medium text-ink">{selected.target_email || 'No target user'}</dd>
                {selected.target_user_id != null && (
                  <dd className="mt-0.5 font-mono text-[11px] text-faint">User #{selected.target_user_id}</dd>
                )}
              </div>
              <div className="rounded-xl border border-line bg-panel px-3.5 py-3">
                <dt className="text-[10px] font-semibold tracking-wide text-faint uppercase">When (local time)</dt>
                <dd className="mt-1 font-medium text-ink">{formatDateTime(selected.created_at)}</dd>
                <dd className="mt-0.5 font-mono text-[11px] text-faint">{selected.created_at}</dd>
              </div>
              <div className="rounded-xl border border-line bg-panel px-3.5 py-3">
                <dt className="text-[10px] font-semibold tracking-wide text-faint uppercase">IP address</dt>
                <dd className="mt-1 font-mono text-xs font-medium text-ink">{selected.ip_address || 'Not recorded'}</dd>
              </div>
            </dl>
            <div className="rounded-xl border border-line bg-surface px-3.5 py-3">
              <div className="text-[10px] font-semibold tracking-wide text-faint uppercase">Details</div>
              <p className="mt-1 text-sm leading-relaxed break-words whitespace-pre-wrap text-ink">{selected.details || 'No additional details recorded.'}</p>
            </div>
            <div className="flex justify-end border-t border-line pt-4">
              <Button variant="secondary" onClick={() => setSelected(null)}>
                Close
              </Button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  )
}
