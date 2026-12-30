import { useCallback, useEffect, useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import {
  Database,
  Download,
  HardDrive,
  LockKeyhole,
  RefreshCw,
  ShieldAlert,
  Users,
} from 'lucide-react'
import { api, apiDownload, saveBlob } from '../../api'
import { useToast } from '../../context/ToastContext'
import { formatBytes, formatDateTime } from '../../utils/format'
import {
  Badge,
  Button,
  Card,
  Checkbox,
  EmptyState,
  ErrorBanner,
  Field,
  InfoBanner,
  Input,
  Modal,
  PageHeader,
  PageSkeleton,
  SummaryTile,
} from '../../components/ui'

interface AdminBackupItem {
  filename: string
  size_bytes: number
  created_at: string
  counts?: Record<string, number>
}

function totalRecords(counts?: Record<string, number>): number | null {
  if (!counts) return null
  return Object.values(counts).reduce((a, b) => a + Number(b || 0), 0)
}

export default function AdminBackupsPage() {
  const { toast } = useToast()

  const [items, setItems] = useState<AdminBackupItem[]>([])
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState('')
  const [creating, setCreating] = useState(false)
  const [downloading, setDownloading] = useState<string | null>(null)

  const [restoreTarget, setRestoreTarget] = useState<AdminBackupItem | null>(null)
  const [restoreAck, setRestoreAck] = useState(false)
  const [restoreText, setRestoreText] = useState('')
  const [restoreError, setRestoreError] = useState('')
  const [restoring, setRestoring] = useState(false)

  const load = useCallback(
    async (quiet = false) => {
      if (quiet) setRefreshing(true)
      else setLoading(true)
      try {
        const data = await api<{ items: AdminBackupItem[]; total: number }>('/admin/backups', { admin: true })
        setItems(data.items || [])
        setError('')
      } catch (err) {
        const message = err instanceof Error ? err.message : 'Could not load platform backups.'
        setError(message)
        if (quiet) toast({ title: 'Refresh failed', description: message, tone: 'error' })
      } finally {
        setLoading(false)
        setRefreshing(false)
      }
    },
    [toast],
  )

  useEffect(() => {
    void load()
  }, [load])

  const sorted = useMemo(
    () => [...items].sort((a, b) => String(b.created_at).localeCompare(String(a.created_at))),
    [items],
  )

  const stats = useMemo(
    () => ({
      count: items.length,
      latest: sorted[0] || null,
      totalBytes: items.reduce((sum, it) => sum + Number(it.size_bytes || 0), 0),
    }),
    [items, sorted],
  )

  const create = async () => {
    setCreating(true)
    setError('')
    try {
      const meta = await api<{ filename?: string }>('/admin/backups', { admin: true, method: 'POST' })
      await load(true)
      toast({
        title: 'Encrypted platform backup created',
        description: meta?.filename
          ? `${meta.filename} now contains every tenant workspace and platform configuration.`
          : 'Every tenant workspace and platform configuration was saved in a new encrypted backup.',
        tone: 'success',
      })
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Could not create platform backup.'
      setError(message)
      toast({ title: 'Backup failed', description: message, tone: 'error' })
    } finally {
      setCreating(false)
    }
  }

  const download = async (item: AdminBackupItem) => {
    setDownloading(item.filename)
    try {
      const { blob, filename } = await apiDownload(`/admin/backups/${encodeURIComponent(item.filename)}/download`, true)
      saveBlob(blob, filename)
      toast({ title: 'Platform backup downloaded', description: filename, tone: 'success' })
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Download failed.'
      toast({ title: 'Download failed', description: message, tone: 'error' })
    } finally {
      setDownloading(null)
    }
  }

  const openRestore = (item: AdminBackupItem) => {
    setRestoreTarget(item)
    setRestoreAck(false)
    setRestoreText('')
    setRestoreError('')
  }

  const restore = async (e: FormEvent) => {
    e.preventDefault()
    if (!restoreTarget) return
    if (restoreText.trim() !== 'RESTORE') {
      setRestoreError('Type RESTORE exactly to confirm you understand this wipes the entire platform.')
      return
    }
    if (!restoreAck) {
      setRestoreError('Please confirm that you understand all platform data will be replaced and everyone will be signed out.')
      return
    }
    setRestoring(true)
    setRestoreError('')
    try {
      const res = await api<{ message?: string; requires_relogin?: boolean }>('/admin/backups/restore', {
        admin: true,
        method: 'POST',
        body: { filename: restoreTarget.filename },
      })
      setRestoreTarget(null)
      toast({
        title: 'Platform backup restored',
        description: res?.message || 'All sessions were signed out. Redirecting to administrator sign-in…',
        tone: 'success',
      })
      // Cookies are cleared by the server; a full navigation resets admin state and shows the login page.
      window.setTimeout(() => {
        window.location.assign('/admin/login')
      }, 1400)
    } catch (err) {
      setRestoreError(err instanceof Error ? err.message : 'Restore failed.')
    } finally {
      setRestoring(false)
    }
  }

  if (loading) {
    return (
      <div>
        <PageHeader
          eyebrow="Super Admin"
          title="Platform Backups"
          subtitle="Encrypted full-platform snapshots. Restoring replaces all tenant data and signs everyone out."
        />
        <PageSkeleton />
      </div>
    )
  }

  return (
    <div>
      <PageHeader
        eyebrow="Super Admin"
        title="Platform Backups"
        subtitle="Encrypted full-platform snapshots containing every household workspace plus platform configuration. Restoring a backup wipes all current data and revokes every session."
        actions={
          <>
            <Button variant="secondary" onClick={() => void load(true)} loading={refreshing} disabled={creating}>
              {!refreshing && <RefreshCw className="h-4 w-4" />} Refresh
            </Button>
            <Button onClick={() => void create()} loading={creating}>
              {!creating && <Database className="h-4 w-4" />} Create backup
            </Button>
          </>
        }
      />

      {error && (
        <div className="mb-5">
          <ErrorBanner message={error} onRetry={() => void load()} />
        </div>
      )}

      <div className="mb-5">
        <InfoBanner
          icon={<ShieldAlert className="h-4 w-4" />}
          message={
            <>
              <strong className="text-ink">High-impact data.</strong> Platform backups contain every user&apos;s private household records and
              all administrator accounts, encrypted with Fernet using a key derived from the backend <code className="font-mono text-[11px]">SECRET_KEY</code>.
              Store downloaded files securely. Restoring wipes all current data and signs out every user and administrator — including you.
            </>
          }
        />
      </div>

      <section className="mb-5 grid gap-3 min-[520px]:grid-cols-2 lg:grid-cols-4" aria-label="Platform backup summary">
        <SummaryTile
          label="Stored platform backups"
          value={stats.count}
          hint={stats.count === 0 ? 'No encrypted snapshots yet' : 'Available to download or restore'}
          icon={<Database className="h-4 w-4" />}
        />
        <SummaryTile
          label="Latest backup"
          value={stats.latest ? formatDateTime(stats.latest.created_at) : '—'}
          hint={stats.latest ? stats.latest.filename : 'Create your first snapshot'}
          icon={<RefreshCw className="h-4 w-4" />}
        />
        <SummaryTile
          label="Total backup size"
          value={formatBytes(stats.totalBytes)}
          hint="Encrypted files stored by the backend"
          icon={<HardDrive className="h-4 w-4" />}
        />
        <SummaryTile
          label="Restore scope"
          value="Entire platform"
          hint="All tenants + admin accounts + configuration"
          icon={<Users className="h-4 w-4" />}
        />
      </section>

      <Card
        padded={false}
        title="Platform backups"
        subtitle="Newest snapshots first. Create a fresh backup before restoring an older one so you keep a rollback point."
        className="mb-5"
      >
        {sorted.length === 0 ? (
          <EmptyState
            icon={<Database className="h-5 w-5" />}
            title="No platform backups yet"
            message="Create an encrypted snapshot to protect every tenant workspace and platform setting. Backups are stored by the backend and downloadable from here."
            action={
              <Button onClick={() => void create()} loading={creating}>
                <Database className="h-4 w-4" /> Create your first backup
              </Button>
            }
          />
        ) : (
          <>
            <div className="divide-y divide-line md:hidden">
              {sorted.map((it) => {
                const records = totalRecords(it.counts)
                return (
                  <article key={it.filename} className="min-w-0 p-4">
                    <div className="flex items-start gap-2.5">
                      <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-line bg-panel text-ink">
                        <LockKeyhole className="h-4 w-4" />
                      </span>
                      <div className="min-w-0 flex-1">
                        <h3 className="font-mono text-xs font-semibold break-all text-ink">{it.filename}</h3>
                        <p className="mt-0.5 text-[11px] text-faint">Encrypted full-platform snapshot</p>
                      </div>
                    </div>
                    <div className="mt-3 flex flex-wrap items-center gap-1.5 text-xs text-muted">
                      <span>{formatBytes(Number(it.size_bytes || 0))}</span>
                      <span aria-hidden="true">·</span>
                      <span>{formatDateTime(it.created_at)}</span>
                      {records != null && (
                        <Badge tone="outline" dot={false}>
                          {records} {records === 1 ? 'record' : 'records'}
                        </Badge>
                      )}
                    </div>
                    <div className="mt-3 flex flex-wrap justify-end gap-2 border-t border-line pt-3">
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => void download(it)}
                        loading={downloading === it.filename}
                        disabled={downloading !== null || restoring}
                        aria-label={`Download ${it.filename}`}
                      >
                        {downloading !== it.filename && <Download className="h-3.5 w-3.5" />} Download
                      </Button>
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => openRestore(it)}
                        disabled={restoring || creating}
                        aria-label={`Restore ${it.filename}`}
                      >
                        <RefreshCw className="h-3.5 w-3.5" /> Restore
                      </Button>
                    </div>
                  </article>
                )
              })}
            </div>
            <div className="table-scroll hidden md:block">
              <table className="table-base min-w-[760px]">
                <thead>
                  <tr>
                    <th>Backup file</th>
                    <th>Size</th>
                    <th>Created</th>
                    <th>Records</th>
                    <th className="text-right">Actions</th>
                  </tr>
                </thead>
              <tbody>
                {sorted.map((it) => {
                  const records = totalRecords(it.counts)
                  return (
                    <tr key={it.filename}>
                      <td>
                        <div className="flex items-center gap-2.5">
                          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-line bg-panel text-ink">
                            <LockKeyhole className="h-4 w-4" />
                          </span>
                          <div className="min-w-0">
                            <div className="max-w-[300px] truncate font-mono text-xs font-semibold text-ink">{it.filename}</div>
                            <div className="text-[11px] text-faint">Encrypted full-platform snapshot</div>
                          </div>
                        </div>
                      </td>
                      <td className="text-xs whitespace-nowrap text-muted">{formatBytes(Number(it.size_bytes || 0))}</td>
                      <td className="text-xs whitespace-nowrap text-muted">{formatDateTime(it.created_at)}</td>
                      <td>
                        {records != null ? (
                          <Badge tone="outline" dot={false}>
                            {records} {records === 1 ? 'record' : 'records'}
                          </Badge>
                        ) : (
                          <span className="text-xs text-faint">—</span>
                        )}
                      </td>
                      <td>
                        <div className="flex flex-wrap items-center justify-end gap-1.5">
                          <Button
                            size="sm"
                            variant="secondary"
                            onClick={() => void download(it)}
                            loading={downloading === it.filename}
                            disabled={downloading !== null || restoring}
                            aria-label={`Download ${it.filename}`}
                          >
                            {downloading !== it.filename && <Download className="h-3.5 w-3.5" />} Download
                          </Button>
                          <Button
                            size="sm"
                            variant="secondary"
                            onClick={() => openRestore(it)}
                            disabled={restoring || creating}
                            aria-label={`Restore ${it.filename}`}
                          >
                            <RefreshCw className="h-3.5 w-3.5" /> Restore
                          </Button>
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
            </div>
          </>
        )}
      </Card>

      <Card title="How platform restores work" subtitle="Understand the impact before restoring">
        <ol className="grid gap-4 text-sm sm:grid-cols-3">
          <li className="rounded-xl border border-line bg-panel p-4">
            <div className="text-xs font-bold tracking-wide text-faint uppercase">Step 1</div>
            <div className="mt-1.5 font-semibold text-ink">Create a current backup first</div>
            <p className="mt-1 text-xs leading-relaxed text-muted">
              Create a fresh backup before restoring an older one so you can roll forward again if the older snapshot is not what you expected.
            </p>
          </li>
          <li className="rounded-xl border border-line bg-panel p-4">
            <div className="text-xs font-bold tracking-wide text-faint uppercase">Step 2</div>
            <div className="mt-1.5 font-semibold text-ink">Every tenant is replaced</div>
            <p className="mt-1 text-xs leading-relaxed text-muted">
              All user workspaces, platform settings, administrator accounts and their password hashes are overwritten with the backup&apos;s
              contents.
            </p>
          </li>
          <li className="rounded-xl border border-line bg-panel p-4">
            <div className="text-xs font-bold tracking-wide text-faint uppercase">Step 3</div>
            <div className="mt-1.5 font-semibold text-ink">Everyone is signed out</div>
            <p className="mt-1 text-xs leading-relaxed text-muted">
              Every active user and administrator session is revoked immediately after the restore. You must sign in again using the
              administrator credentials stored in the restored backup.
            </p>
          </li>
        </ol>
      </Card>

      <Modal
        open={restoreTarget !== null}
        onClose={() => {
          if (!restoring) setRestoreTarget(null)
        }}
        title="Restore platform backup?"
        subtitle={restoreTarget ? restoreTarget.filename : undefined}
        size="md"
      >
        <form onSubmit={restore} className="space-y-4" noValidate>
          {restoreError && <ErrorBanner message={restoreError} />}
          {restoreTarget && (
            <div className="rounded-xl border border-line bg-panel px-3.5 py-3 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-mono break-all font-semibold text-ink">{restoreTarget.filename}</span>
                <Badge tone="outline" dot={false}>
                  {formatBytes(Number(restoreTarget.size_bytes || 0))}
                </Badge>
              </div>
              <div className="mt-2 text-muted">
                Created {formatDateTime(restoreTarget.created_at)}
                {totalRecords(restoreTarget.counts) != null && ` · ${totalRecords(restoreTarget.counts)} records`}
              </div>
            </div>
          )}
          <div className="rounded-xl border border-line bg-surface px-3.5 py-3 text-xs leading-relaxed text-muted">
            <strong className="text-ink">This wipes the entire current platform.</strong> Every user workspace, administrator account,
            platform setting and active session will be overwritten with the snapshot. You will be signed out and must sign in again with the
            credentials from the restored backup. This cannot be undone unless you created another backup.
          </div>
          <Checkbox
            label="I understand all platform data will be replaced and everyone will be signed out"
            description="Create a fresh backup from this page first if you may need to roll back."
            checked={restoreAck}
            onChange={(e) => setRestoreAck(e.target.checked)}
          />
          <Field label="Type RESTORE to confirm" required hint="This extra confirmation prevents accidental restores.">
            <Input
              value={restoreText}
              onChange={(e) => setRestoreText(e.target.value)}
              placeholder="RESTORE"
              autoComplete="off"
              aria-label="Type RESTORE to confirm"
            />
          </Field>
          <div className="flex flex-wrap justify-end gap-2 border-t border-line pt-4">
            <Button type="button" variant="secondary" onClick={() => setRestoreTarget(null)} disabled={restoring}>
              Cancel
            </Button>
            <Button
              type="submit"
              variant="danger"
              loading={restoring}
              disabled={!restoreAck || restoreText.trim() !== 'RESTORE'}
            >
              Restore platform backup
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}
