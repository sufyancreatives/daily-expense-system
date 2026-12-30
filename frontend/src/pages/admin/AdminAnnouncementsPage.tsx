import { useCallback, useEffect, useState } from 'react'
import { Megaphone, Save, Trash2 } from 'lucide-react'
import { api } from '../../api'
import { useToast } from '../../context/ToastContext'
import {
  Badge,
  Button,
  Card,
  ConfirmDialog,
  ErrorBanner,
  Field,
  InfoBanner,
  Loading,
  PageHeader,
  Textarea,
} from '../../components/ui'

interface PlatformSettings {
  platform_name: string
  announcement: string
}

export default function AdminAnnouncementsPage() {
  const { toast } = useToast()
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [announcement, setAnnouncement] = useState('')
  const [original, setOriginal] = useState('')
  const [platformName, setPlatformName] = useState('HomeFlow')
  const [saving, setSaving] = useState(false)
  const [confirmClear, setConfirmClear] = useState(false)

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const data = await api<PlatformSettings>('/admin/settings', { admin: true })
      setAnnouncement(data.announcement || '')
      setOriginal(data.announcement || '')
      setPlatformName(data.platform_name || 'HomeFlow')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load announcements.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  const save = async (value: string, successTitle: string) => {
    setSaving(true)
    try {
      await api('/admin/settings', { method: 'PUT', admin: true, body: { announcement: value } })
      setAnnouncement(value)
      setOriginal(value)
      setConfirmClear(false)
      toast({ title: successTitle, description: value ? 'The announcement is now live on the platform.' : 'The announcement has been cleared.', tone: 'success' })
    } catch (err) {
      toast({ title: 'Could not save announcement', description: err instanceof Error ? err.message : 'Please try again.', tone: 'error' })
    } finally {
      setSaving(false)
    }
  }

  const dirty = announcement !== original

  if (loading) {
    return (
      <div>
        <PageHeader eyebrow="Super Admin" title="Announcements" subtitle="Publish a platform-wide message for all HomeFlow users." />
        <Loading label="Loading announcement…" />
      </div>
    )
  }

  return (
    <div>
      <PageHeader
        eyebrow="Super Admin"
        title="Announcements"
        subtitle="Publish a platform-wide notice for users. Keep it short, accurate and actionable."
        actions={original ? <Badge tone="solid">Announcement live</Badge> : <Badge tone="gray">No active announcement</Badge>}
      />

      {error && (
        <div className="mb-5">
          <ErrorBanner message={error} onRetry={() => void load()} />
        </div>
      )}

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_360px]">
        <Card title="Edit announcement" subtitle="Shown at the top of user-facing pages when set. Leave empty to hide it.">
          <div className="space-y-4">
            <Field
              label="Announcement message"
              hint={`${announcement.length} / 1000 characters. Plain text only.`}
            >
              <Textarea
                value={announcement}
                onChange={(e) => setAnnouncement(e.target.value.slice(0, 1000))}
                rows={6}
                placeholder="e.g. Scheduled maintenance on Sunday 02:00–03:00 UTC. Reports may be briefly unavailable."
              />
            </Field>
            <InfoBanner message="Announcements are visible to signed-in users and are stored in platform settings. Changes are recorded in the admin audit log." icon={<Megaphone className="h-4 w-4" />} />
            <div className="flex flex-wrap items-center justify-end gap-2 border-t border-line pt-4">
              <Button type="button" variant="secondary" disabled={!dirty || saving} onClick={() => setAnnouncement(original)}>
                Discard changes
              </Button>
              {original && (
                <Button type="button" variant="secondary" disabled={saving} onClick={() => setConfirmClear(true)}>
                  <Trash2 className="h-4 w-4" /> Clear announcement
                </Button>
              )}
              <Button type="button" loading={saving} disabled={!dirty || announcement.trim().length === 0} onClick={() => void save(announcement.trim(), 'Announcement published')}>
                {!saving && <Save className="h-4 w-4" />} Publish announcement
              </Button>
            </div>
          </div>
        </Card>

        <div className="space-y-5">
          <Card title="Live preview" subtitle="How the announcement appears to users">
            {announcement.trim() ? (
              <div className="rounded-xl border border-line bg-panel p-4">
                <div className="flex items-start gap-3">
                  <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-brand text-brand-ink">
                    <Megaphone className="h-4 w-4" />
                  </span>
                  <div className="min-w-0">
                    <div className="text-[11px] font-semibold tracking-[0.12em] text-muted uppercase">{platformName} announcement</div>
                    <p className="mt-1 text-sm leading-relaxed whitespace-pre-wrap text-ink">{announcement.trim()}</p>
                  </div>
                </div>
              </div>
            ) : (
              <div className="rounded-xl border border-dashed border-line px-4 py-8 text-center text-xs leading-relaxed text-muted">
                Nothing to preview yet. Type a message and publish it to show it to users.
              </div>
            )}
          </Card>

          <Card title="Currently published" subtitle="Last saved announcement">
            {original ? (
              <p className="text-sm leading-relaxed whitespace-pre-wrap text-muted">{original}</p>
            ) : (
              <p className="text-sm text-muted">No announcement is currently published.</p>
            )}
          </Card>
        </div>
      </div>

      <ConfirmDialog
        open={confirmClear}
        title="Clear the announcement?"
        message="The current platform announcement will be removed immediately for all users."
        confirmLabel="Clear announcement"
        loading={saving}
        onConfirm={() => void save('', 'Announcement cleared')}
        onCancel={() => {
          if (!saving) setConfirmClear(false)
        }}
      />
    </div>
  )
}
