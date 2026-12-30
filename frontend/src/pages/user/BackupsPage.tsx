import { useCallback, useEffect, useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import { Database, Download, HardDrive, LockKeyhole, RefreshCw, ShieldCheck } from 'lucide-react'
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
  InfoBanner,
  Modal,
  PageHeader,
  PageSkeleton,
  SummaryTile,
} from '../../components/ui'

interface BackupItem {
  filename: string
  size_bytes: number
  created_at: string
  counts?: Record<string, number>
}

function totalRecords(counts?: Record<string, number>): number | null {
  if (!counts) return null
  return Object.values(counts).reduce((a, b) => a + Number(b || 0), 0)
}

export default function BackupsPage() {
  const { toast } = useToast()
  const [items, setItems] = useState<BackupItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [creating, setCreating] = useState(false)
  const [downloading, setDownloading] = useState<string | null>(null)

  const [restoreTarget, setRestoreTarget] = useState<BackupItem | null>(null)
  const [restoreAck, setRestoreAck] = useState(false)
  const [restoreError, setRestoreError] = useState('')
  const [restoring, setRestoring] = useState(false)

  const load = useCallback(async (quiet = false) => {
    if (!quiet) setLoading(true)
    try {
      const data = await api<{ items: BackupItem[]; total: number }>('/backups')
      setItems(data.items || [])
      setError('')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load backups.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  const stats = useMemo(() => {
    const sorted = [...items].sort((a, b) => b.created_at.localeCompare(a.created_at))
    return {
      count: items.length,
      latest: sorted[0] || null,
      totalBytes: items.reduce((sum, it) => sum + Number(it.size_bytes || 0), 0),
    }
  }, [items])

  const create = async () => {
    setCreating(true)
    setError('')
    try {
      await api('/backups', { method: 'POST' })
      await load(true)
      toast({
        title: 'Encrypted backup created',
        description: 'Your categories, records and settings were saved to a new encrypted backup file.',
        tone: 'success',
      })
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Could not create backup.'
      setError(message)
      toast({ title: 'Backup failed', description: message, tone: 'error' })
    } finally {
      setCreating(false)
    }
  }

  const download = async (item: BackupItem) => {
    setDownloading(item.filename)
    try {
      const { blob, filename } = await apiDownload(`/backups/${encodeURIComponent(item.filename)}/download`)
      saveBlob(blob, filename)
      toast({ title: 'Backup downloaded', description: filename, tone: 'success' })
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Download failed.'
      toast({ title: 'Download failed', description: message, tone: 'error' })
    } finally {
      setDownloading(null)
    }
  }

  const openRestore = (item: BackupItem) => {
    setRestoreTarget(item)
    setRestoreAck(false)
    setRestoreError('')
  }

  const restore = async (e: FormEvent) => {
    e.preventDefault()
    if (!restoreTarget) return
    if (!restoreAck) {
      setRestoreError('Please confirm that you understand your current workspace data will be replaced.')
      return
    }
    setRestoring(true)
    setRestoreError('')
    try {
      await api('/backups/restore', { method: 'POST', body: { filename: restoreTarget.filename } })
      setRestoreTarget(null)
      toast({
        title: 'Backup restored',
        description: 'Your workspace data was replaced from the backup. Reloading your dashboard…',
        tone: 'success',
      })
      window.setTimeout(() => window.location.reload(), 900)
    } catch (err) {
      setRestoreError(err instanceof Error ? err.message : 'Restore failed.')
    } finally {
      setRestoring(false)
    }
  }

  if (loading) {
    return (
      <div>
        <PageHeader eyebrow="Data safety" title="Backups" subtitle="Create, download and restore encrypted household workspace backups." />
        <PageSkeleton />
      </div>
    )
  }

  return (
    <div>
      <PageHeader
        eyebrow="Data safety"
        title="Backups"
        subtitle="Encrypted snapshots of your household workspace — categories, income, expenses, bills, udhar, templates and settings. Only you can access your backups."
        actions={
          <Button onClick={() => void create()} loading={creating}>
            {!creating && <Database className="h-4 w-4" />} Create backup
          </Button>
        }
      />

      {error && (
        <div className="mb-5">
          <ErrorBanner message={error} onRetry={() => void load()} />
        </div>
      )}

      <div className="mb-5">
        <InfoBanner
          icon={<LockKeyhole className="h-4 w-4" />}
          message={
            <>
              Backups are encrypted at rest with Fernet using a key derived from your server secret. They contain your private financial
              data, so store downloaded copies safely and keep your backend <code className="font-mono text-[11px]">SECRET_KEY</code> secure.
            </>
          }
        />
      </div>

      <section className="mb-5 grid gap-3 min-[520px]:grid-cols-2 lg:grid-cols-4" aria-label="Backup summary">
        <SummaryTile
          label="Stored backups"
          value={stats.count}
          hint={stats.count === 0 ? 'No encrypted backups yet' : 'Available to download or restore'}
          icon={<Database className="h-4 w-4" />}
        />
        <SummaryTile
          label="Latest backup"
          value={stats.latest ? formatDateTime(stats.latest.created_at) : '—'}
          hint={stats.latest ? stats.latest.filename : 'Create your first backup'}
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
          value="Workspace data"
          hint="Account email and password are not changed"
          icon={<ShieldCheck className="h-4 w-4" />}
        />
      </section>

      <Card
        padded={false}
        title="Your backups"
        subtitle="Newest backups appear first. Download a copy for off-site safety, or restore to roll your workspace back."
        className="mb-5"
      >
        {items.length === 0 ? (
          <EmptyState
            icon={<Database className="h-5 w-5" />}
            title="No backups yet"
            message="Create your first encrypted backup to protect your household records. You can restore it at any time from this page."
            action={
              <Button onClick={() => void create()} loading={creating}>
                <Database className="h-4 w-4" /> Create your first backup
              </Button>
            }
          />
        ) : (
          <>
            <div className="divide-y divide-line md:hidden">
              {[...items]
                .sort((a, b) => b.created_at.localeCompare(a.created_at))
                .map((it) => {
                  const records = totalRecords(it.counts)
                  return (
                    <article key={it.filename} className="min-w-0 p-4">
                      <div className="flex items-start gap-2.5">
                        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-line bg-panel text-ink">
                          <LockKeyhole className="h-4 w-4" />
                        </span>
                        <div className="min-w-0 flex-1">
                          <h3 className="font-mono text-xs font-semibold break-all text-ink">{it.filename}</h3>
                          <p className="mt-0.5 text-[11px] text-faint">Encrypted workspace snapshot</p>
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
                          disabled={downloading !== null}
                          aria-label={`Download ${it.filename}`}
                        >
                          {downloading !== it.filename && <Download className="h-3.5 w-3.5" />} Download
                        </Button>
                        <Button size="sm" variant="secondary" onClick={() => openRestore(it)} aria-label={`Restore ${it.filename}`}>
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
                {[...items]
                  .sort((a, b) => b.created_at.localeCompare(a.created_at))
                  .map((it) => {
                    const records = totalRecords(it.counts)
                    return (
                      <tr key={it.filename}>
                        <td>
                          <div className="flex items-center gap-2">
                            <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-line bg-panel text-ink">
                              <LockKeyhole className="h-3.5 w-3.5" />
                            </span>
                            <div className="min-w-0">
                              <div className="max-w-[260px] truncate font-mono text-xs font-semibold text-ink">{it.filename}</div>
                              <div className="text-[11px] text-faint">Encrypted workspace snapshot</div>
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
                              disabled={downloading !== null}
                              aria-label={`Download ${it.filename}`}
                            >
                              {downloading !== it.filename && <Download className="h-3.5 w-3.5" />} Download
                            </Button>
                            <Button size="sm" variant="secondary" onClick={() => openRestore(it)} aria-label={`Restore ${it.filename}`}>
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

      <Card title="How restores work" subtitle="Safe, explicit and reversible if you keep a current backup">
        <ol className="grid gap-4 text-sm sm:grid-cols-3">
          <li className="rounded-xl border border-line bg-panel p-4">
            <div className="text-xs font-bold tracking-wide text-faint uppercase">Step 1</div>
            <div className="mt-1.5 font-semibold text-ink">Create a backup of your current data</div>
            <p className="mt-1 text-xs leading-relaxed text-muted">Before restoring an older snapshot, create a fresh backup so you can roll forward again if needed.</p>
          </li>
          <li className="rounded-xl border border-line bg-panel p-4">
            <div className="text-xs font-bold tracking-wide text-faint uppercase">Step 2</div>
            <div className="mt-1.5 font-semibold text-ink">Choose a backup and confirm</div>
            <p className="mt-1 text-xs leading-relaxed text-muted">Restoring replaces your categories, income, expenses, bills, udhar, templates and settings with the backup&apos;s contents.</p>
          </li>
          <li className="rounded-xl border border-line bg-panel p-4">
            <div className="text-xs font-bold tracking-wide text-faint uppercase">Step 3</div>
            <div className="mt-1.5 font-semibold text-ink">Your login stays the same</div>
            <p className="mt-1 text-xs leading-relaxed text-muted">Your account email, password and active session are not part of the workspace restore, so you stay signed in.</p>
          </li>
        </ol>
      </Card>

      <Modal
        open={restoreTarget !== null}
        onClose={() => {
          if (!restoring) setRestoreTarget(null)
        }}
        title="Restore workspace backup?"
        subtitle={restoreTarget ? restoreTarget.filename : undefined}
        size="md"
      >
        <form onSubmit={restore} className="space-y-4" noValidate>
          {restoreError && <ErrorBanner message={restoreError} />}
          {restoreTarget && (
            <div className="rounded-xl border border-line bg-panel p-3.5 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-mono break-all text-ink">{restoreTarget.filename}</span>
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
          <div className="rounded-xl border border-line bg-surface p-3.5 text-xs leading-relaxed text-muted">
            <strong className="text-ink">This replaces your current workspace data.</strong> Categories, income, expenses, fixed bills,
            templates, udhar records and financial settings will be overwritten with the backup&apos;s contents. Your account credentials are
            not changed. This cannot be undone unless you have another backup.
          </div>
          <Checkbox
            label="I understand my current workspace data will be replaced"
            description="If you might need to roll back, create a fresh backup from this page before restoring."
            checked={restoreAck}
            onChange={(e) => setRestoreAck(e.target.checked)}
          />
          <div className="flex justify-end gap-2 border-t border-line pt-4">
            <Button type="button" variant="secondary" onClick={() => setRestoreTarget(null)} disabled={restoring}>
              Cancel
            </Button>
            <Button type="submit" loading={restoring} disabled={!restoreAck}>
              Restore backup
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}
