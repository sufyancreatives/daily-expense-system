import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { ComponentType, ReactNode } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import {
  Bell,
  Check,
  ChevronDown,
  ChevronRight,
  Home,
  LogOut,
  Menu,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  ShieldCheck,
  Sun,
  X,
} from 'lucide-react'
import { api } from '../../api'
import { useTheme } from '../../context/ThemeContext'
import type { ThemePreference } from '../../context/ThemeContext'
import { useClickOutside } from '../../hooks/useClickOutside'
import { initials as makeInitials, formatDateTime } from '../../utils/format'
import { cn, Spinner } from '../ui'

type IconType = ComponentType<{ className?: string; strokeWidth?: number }>

export interface NavItem {
  to: string
  label: string
  icon: IconType
  end?: boolean
}

export interface SearchItem {
  label: string
  hint?: string
  to: string
  icon?: IconType
}

export interface ProfileAction {
  label: string
  icon?: IconType
  onClick: () => void
  danger?: boolean
  dividerBefore?: boolean
}

interface NotificationItem {
  id: number
  title: string
  message: string
  category: string
  created_at: string
  read_at: string | null
}

interface AppShellProps {
  variant?: 'user' | 'admin'
  brandSubtitle: string
  accentLabel?: string
  nav: NavItem[]
  user: { name: string; email: string }
  profileActions: ProfileAction[]
  searchItems: SearchItem[]
  notificationsEnabled?: boolean
  onThemeChange?: (theme: ThemePreference) => void
}

function LogoMark({ variant = 'user', className = '' }: { variant?: 'user' | 'admin'; className?: string }) {
  const Icon = variant === 'admin' ? ShieldCheck : Home
  return (
    <span
      className={cn(
        'flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-brand text-brand-ink shadow-sm',
        className,
      )}
    >
      <Icon className="h-[18px] w-[18px]" strokeWidth={2.2} />
    </span>
  )
}

function SearchBox({
  items,
  onNavigate,
  autoFocus = false,
  className = '',
}: {
  items: SearchItem[]
  onNavigate: (to: string) => void
  autoFocus?: boolean
  className?: string
}) {
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const wrapRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  const results = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return items.slice(0, 6)
    return items
      .filter((it) => `${it.label} ${it.hint || ''}`.toLowerCase().includes(q))
      .slice(0, 8)
  }, [items, query])

  useClickOutside([wrapRef], () => setOpen(false), open)

  useEffect(() => setActive(0), [query, open])

  useEffect(() => {
    if (autoFocus) inputRef.current?.focus()
  }, [autoFocus])

  const go = (to: string) => {
    setOpen(false)
    setQuery('')
    onNavigate(to)
  }

  const onKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setActive((a) => Math.min(results.length - 1, a + 1))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setActive((a) => Math.max(0, a - 1))
    } else if (e.key === 'Enter') {
      if (results[active]) {
        e.preventDefault()
        go(results[active].to)
      }
    } else if (e.key === 'Escape') {
      setOpen(false)
      inputRef.current?.blur()
    }
  }

  return (
    <div ref={wrapRef} className={cn('relative', className)}>
      <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-faint" />
      <input
        ref={inputRef}
        type="text"
        role="combobox"
        aria-expanded={open}
        aria-controls="hf-search-results"
        aria-autocomplete="list"
        value={query}
        onChange={(e) => {
          setQuery(e.target.value)
          setOpen(true)
        }}
        onFocus={() => setOpen(true)}
        onKeyDown={onKeyDown}
        placeholder="Search pages & actions…"
        className="h-10 w-full rounded-lg border border-line bg-panel pr-3 pl-9 text-[13px] text-ink transition outline-none placeholder:text-faint focus:border-brand focus:bg-surface focus:ring-2 focus:ring-brand/10"
      />
      {open && (
        <div
          id="hf-search-results"
          role="listbox"
          className="absolute top-full right-0 left-0 z-50 mt-2 max-h-[min(60vh,22rem)] overflow-y-auto rounded-xl border border-line bg-surface p-1.5 shadow-pop"
        >
          {results.length === 0 ? (
            <div className="px-3 py-4 text-center text-xs text-muted">No matching pages or actions.</div>
          ) : (
            results.map((r, i) => {
              const Icon = r.icon || Search
              return (
                <button
                  key={`${r.label}-${r.to}`}
                  type="button"
                  role="option"
                  aria-selected={i === active}
                  onMouseEnter={() => setActive(i)}
                  onClick={() => go(r.to)}
                  className={cn(
                    'flex w-full cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-[13px] transition',
                    i === active ? 'bg-soft text-ink' : 'text-muted hover:bg-hover hover:text-ink',
                  )}
                >
                  <Icon className="h-4 w-4 shrink-0" />
                  <span className="min-w-0 flex-1 truncate font-medium">{r.label}</span>
                  {r.hint && <span className="shrink-0 text-[10px] tracking-wide text-faint uppercase">{r.hint}</span>}
                </button>
              )
            })
          )}
        </div>
      )}
    </div>
  )
}

function NotificationsMenu() {
  const [items, setItems] = useState<NotificationItem[]>([])
  const [unread, setUnread] = useState(0)
  const [open, setOpen] = useState(false)
  const [loading, setLoading] = useState(false)
  const wrapRef = useRef<HTMLDivElement>(null)
  const navigate = useNavigate()

  const load = useCallback(async (quiet = false) => {
    if (!quiet) setLoading(true)
    try {
      const data = await api<{ items: NotificationItem[]; unread_count: number }>('/notifications?unread_only=true&limit=8')
      setItems(data.items || [])
      setUnread(data.unread_count || 0)
    } catch {
      /* notifications are non-critical */
    } finally {
      if (!quiet) setLoading(false)
    }
  }, [])

  useEffect(() => {
    load(true)
    const t = window.setInterval(() => load(true), 45000)
    return () => window.clearInterval(t)
  }, [load])

  useClickOutside([wrapRef], () => setOpen(false), open)

  const toggle = () => {
    const next = !open
    setOpen(next)
    if (next) load(false)
  }

  const markAll = async () => {
    try {
      await api('/notifications/read-all', { method: 'POST' })
      setItems([])
      setUnread(0)
    } catch {
      /* ignore */
    }
  }

  const markOne = async (n: NotificationItem) => {
    if (!n.read_at) {
      try {
        await api(`/notifications/${n.id}/read`, { method: 'POST' })
      } catch {
        /* ignore */
      }
      setItems((prev) => prev.filter((it) => it.id !== n.id))
      setUnread((u) => Math.max(0, u - 1))
    }
  }

  return (
    <div ref={wrapRef} className="relative">
      <button
        type="button"
        onClick={toggle}
        aria-label={unread > 0 ? `Notifications, ${unread} unread` : 'Notifications'}
        aria-expanded={open}
        aria-haspopup="menu"
        className="relative inline-flex h-9 w-9 cursor-pointer items-center justify-center rounded-lg border border-line bg-surface text-ink transition hover:bg-hover"
      >
        <Bell className="h-4 w-4" />
        {unread > 0 && (
          <span className="absolute -top-1 -right-1 flex h-4.5 min-w-4.5 items-center justify-center rounded-full bg-brand px-1 text-[10px] font-bold text-brand-ink">
            {unread > 9 ? '9+' : unread}
          </span>
        )}
      </button>
      {open && (
        <div className="fixed top-[4.25rem] right-3 left-3 z-50 w-auto overflow-hidden rounded-xl border border-line bg-surface shadow-pop sm:absolute sm:top-full sm:right-0 sm:left-auto sm:mt-2 sm:w-[min(22rem,calc(100vw-2rem))]">
          <div className="flex items-center justify-between border-b border-line px-4 py-3">
            <div>
              <div className="text-sm font-bold text-ink">Notifications</div>
              <div className="text-[11px] text-muted">{unread > 0 ? `${unread} unread` : 'All caught up'}</div>
            </div>
            {unread > 0 && (
              <button
                type="button"
                onClick={markAll}
                className="inline-flex cursor-pointer items-center gap-1 rounded-md px-2 py-1 text-[11px] font-semibold text-muted transition hover:bg-soft hover:text-ink"
              >
                <Check className="h-3.5 w-3.5" /> Mark all read
              </button>
            )}
          </div>
          <div className="max-h-[320px] overflow-y-auto">
            {loading && items.length === 0 ? (
              <div className="flex items-center justify-center gap-2 py-8 text-xs text-muted">
                <Spinner className="h-4 w-4" /> Loading…
              </div>
            ) : items.length === 0 ? (
              <div className="px-4 py-8 text-center text-xs leading-relaxed text-muted">
                You have no unread notifications.
              </div>
            ) : (
              items.map((n) => (
                <button
                  key={n.id}
                  type="button"
                  onClick={() => markOne(n)}
                  className="flex w-full cursor-pointer items-start gap-2.5 border-b border-line px-4 py-3 text-left transition last:border-b-0 hover:bg-hover"
                >
                  <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-brand" />
                  <span className="min-w-0 flex-1">
                    <span className="block text-[13px] font-semibold text-ink">{n.title}</span>
                    <span className="mt-0.5 block text-xs leading-relaxed text-muted">{n.message}</span>
                    <span className="mt-1 block text-[10px] text-faint">{formatDateTime(n.created_at)}</span>
                  </span>
                </button>
              ))
            )}
          </div>
          <button
            type="button"
            onClick={() => {
              setOpen(false)
              navigate('/account')
            }}
            className="flex w-full cursor-pointer items-center justify-center gap-1 border-t border-line bg-panel/60 px-4 py-2.5 text-xs font-semibold text-ink transition hover:bg-hover"
          >
            Open account & activity <ChevronRight className="h-3.5 w-3.5" />
          </button>
        </div>
      )}
    </div>
  )
}

export default function AppShell({
  variant = 'user',
  brandSubtitle,
  accentLabel,
  nav,
  user,
  profileActions,
  searchItems,
  notificationsEnabled = false,
  onThemeChange,
}: AppShellProps) {
  const location = useLocation()
  const navigate = useNavigate()
  const { sidebarCollapsed, toggleSidebar, toggleTheme, resolvedTheme } = useTheme()
  const [mobileOpen, setMobileOpen] = useState(false)
  const [mobileSearch, setMobileSearch] = useState(false)
  const [profileOpen, setProfileOpen] = useState(false)
  const profileRef = useRef<HTMLDivElement>(null)

  useClickOutside([profileRef], () => setProfileOpen(false), profileOpen)

  useEffect(() => {
    setMobileOpen(false)
    setMobileSearch(false)
    setProfileOpen(false)
  }, [location.pathname])

  useEffect(() => {
    const locked = mobileOpen || mobileSearch
    document.body.style.overflow = locked ? 'hidden' : ''
    return () => {
      document.body.style.overflow = ''
    }
  }, [mobileOpen, mobileSearch])

  useEffect(() => {
    if (!mobileOpen && !mobileSearch && !profileOpen) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return
      if (mobileSearch) setMobileSearch(false)
      else if (profileOpen) setProfileOpen(false)
      else setMobileOpen(false)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [mobileOpen, mobileSearch, profileOpen])

  const activeItem = useMemo(() => {
    const path = location.pathname
    const sorted = [...nav].sort((a, b) => b.to.length - a.to.length)
    return sorted.find((item) => path === item.to || path.startsWith(`${item.to}/`))
  }, [location.pathname, nav])

  const sectionLabel = variant === 'admin' ? 'Super Admin' : 'Workspace'
  const pageTitle = activeItem?.label || 'HomeFlow'

  const handleThemeToggle = () => {
    const next = toggleTheme()
    onThemeChange?.(next)
  }

  const handleNavigate = (to: string) => {
    navigate(to)
    setMobileOpen(false)
    setMobileSearch(false)
  }

  const renderNav = (onNavigate?: () => void, collapsed = false) => (
    <nav className="min-h-0 flex-1 space-y-0.5 overflow-y-auto px-3 py-4" aria-label={accentLabel || brandSubtitle}>
      {nav.map((item) => {
        const Icon = item.icon
        return (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            onClick={onNavigate}
            title={collapsed ? item.label : undefined}
            className={({ isActive }) =>
              cn(
                'hf-nav-link group flex min-h-11 items-center gap-3 rounded-lg text-[13.5px] font-medium transition-colors duration-150',
                collapsed ? 'justify-center px-0' : 'px-3',
                isActive
                  ? 'bg-brand text-brand-ink shadow-sm'
                  : 'text-muted hover:bg-hover hover:text-ink',
              )
            }
          >
            <Icon className="h-[18px] w-[18px] shrink-0" strokeWidth={1.9} />
            <span className={cn('truncate', collapsed ? 'sr-only' : 'block')}>{item.label}</span>
          </NavLink>
        )
      })}
    </nav>
  )

  const sidebarInner = (mobile = false) => (
    <div className="flex h-full min-h-0 flex-col">
      <div className={cn('flex h-16 shrink-0 items-center gap-2.5 border-b border-line', sidebarCollapsed && !mobile ? 'justify-center px-0' : 'px-4 sm:px-5')}>
        <LogoMark variant={variant} />
        {(mobile || !sidebarCollapsed) && (
          <div className="min-w-0 flex-1">
            <div className="text-[16px] leading-none font-extrabold tracking-tight text-ink">HomeFlow</div>
            <div className="mt-1 truncate text-[10.5px] font-medium tracking-wide text-faint">{brandSubtitle}</div>
          </div>
        )}
        {mobile && (
          <button
            type="button"
            onClick={() => setMobileOpen(false)}
            className="inline-flex h-11 w-11 shrink-0 cursor-pointer items-center justify-center rounded-lg text-muted transition hover:bg-soft hover:text-ink"
            aria-label="Close navigation menu"
          >
            <X className="h-5 w-5" />
          </button>
        )}
      </div>

      {mobile && (
        <div className="shrink-0 px-3 pt-3">
          <button
            type="button"
            onClick={() => {
              setMobileOpen(false)
              setMobileSearch(true)
            }}
            className="flex w-full cursor-pointer items-center gap-2.5 rounded-lg border border-line bg-panel px-3 text-left text-[13px] font-medium text-muted transition hover:bg-hover hover:text-ink"
          >
            <Search className="h-4 w-4 shrink-0" />
            <span className="min-w-0 flex-1 truncate">Search pages &amp; actions</span>
          </button>
        </div>
      )}

      {accentLabel && (mobile || !sidebarCollapsed) && (
        <div className="shrink-0 px-4 pt-4 sm:px-5">
          <div className="rounded-lg border border-line bg-panel px-3 py-2">
            <div className="text-[10px] font-semibold tracking-[0.14em] text-faint uppercase">{variant === 'admin' ? 'Access level' : 'Signed in as'}</div>
            <div className="mt-0.5 truncate text-xs font-semibold text-ink">{accentLabel}</div>
          </div>
        </div>
      )}

      {renderNav(mobile ? () => setMobileOpen(false) : undefined, mobile ? false : sidebarCollapsed)}

      <div className="shrink-0 border-t border-line p-3">
        {mobile && (
          <button
            type="button"
            onClick={handleThemeToggle}
            title={resolvedTheme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
            aria-label={resolvedTheme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
            className="flex w-full cursor-pointer items-center gap-2.5 rounded-lg px-3 text-[13px] font-medium text-muted transition hover:bg-soft hover:text-ink"
          >
            {resolvedTheme === 'dark' ? <Sun className="h-4 w-4 shrink-0" /> : <Moon className="h-4 w-4 shrink-0" />}
            <span>{resolvedTheme === 'dark' ? 'Light mode' : 'Dark mode'}</span>
          </button>
        )}
        {!mobile && (
          <button
            type="button"
            onClick={toggleSidebar}
            className={cn(
              'flex min-h-11 w-full cursor-pointer items-center gap-2.5 rounded-lg text-xs font-medium text-muted transition hover:bg-soft hover:text-ink',
              sidebarCollapsed ? 'justify-center px-0' : 'px-3',
            )}
            title={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            aria-label={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          >
            {sidebarCollapsed ? <PanelLeftOpen className="h-4 w-4" /> : <PanelLeftClose className="h-4 w-4" />}
            {!sidebarCollapsed && <span>Collapse sidebar</span>}
          </button>
        )}
        {(mobile || !sidebarCollapsed) && (
          <div className={cn('mt-2 px-3 text-[10px] tracking-wide text-faint', mobile && 'mt-3 text-center')}>HomeFlow · secure household finance</div>
        )}
      </div>
    </div>
  )

  return (
    <div className="min-h-screen bg-page text-ink">
      <a
        href="#main-content"
        className="sr-only z-[100] rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-brand-ink focus:not-sr-only focus:fixed focus:top-3 focus:left-3"
      >
        Skip to main content
      </a>

      {/* Desktop sidebar */}
      <aside
        className={cn(
          'fixed inset-y-0 left-0 z-40 hidden border-r border-line bg-surface transition-[width] duration-200 lg:block',
          sidebarCollapsed ? 'w-[76px]' : 'w-[250px]',
        )}
        aria-label="Main navigation"
      >
        {sidebarInner(false)}
      </aside>

      {/* Tablet / mobile overlay drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden" role="dialog" aria-modal="true" aria-label="Navigation menu">
          <div
            className="absolute inset-0 bg-black/55 backdrop-blur-[2px]"
            aria-hidden="true"
            onClick={() => setMobileOpen(false)}
          />
          <aside
            className="absolute inset-y-0 left-0 w-[272px] max-w-[85vw] border-r border-line bg-surface shadow-pop"
            aria-label="Main navigation"
          >
            {sidebarInner(true)}
          </aside>
        </div>
      )}

      <div className={cn('flex min-h-screen min-w-0 flex-col transition-[padding] duration-200', sidebarCollapsed ? 'lg:pl-[76px]' : 'lg:pl-[250px]')}>
        <header className="no-print sticky top-0 z-30 border-b border-line bg-surface/85 backdrop-blur-md">
          <div className="flex h-16 items-center gap-2 px-3 sm:gap-3 sm:px-6 lg:px-8">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              className="inline-flex h-11 w-11 shrink-0 cursor-pointer items-center justify-center rounded-lg border border-line bg-surface text-ink transition hover:bg-hover lg:hidden"
              aria-label="Open navigation menu"
            >
              <Menu className="h-5 w-5" />
            </button>

            <div className="min-w-0 flex-1">
              <div className="hidden items-center gap-1.5 text-[11px] font-medium text-faint sm:flex">
                <span>{sectionLabel}</span>
                <ChevronRight className="h-3 w-3" />
                <span className="truncate text-muted">{pageTitle}</span>
              </div>
              <div className="truncate text-[15px] leading-tight font-bold tracking-tight text-ink sm:text-[16px]">{pageTitle}</div>
            </div>

            <SearchBox items={searchItems} onNavigate={handleNavigate} className="hidden w-56 md:block lg:w-72" />

            <button
              type="button"
              onClick={() => setMobileSearch(true)}
              className="hidden h-11 w-11 shrink-0 cursor-pointer items-center justify-center rounded-lg border border-line bg-surface text-ink transition hover:bg-hover sm:inline-flex md:hidden"
              aria-label="Search pages and actions"
            >
              <Search className="h-4 w-4" />
            </button>

            {notificationsEnabled && <NotificationsMenu />}

            <button
              type="button"
              onClick={handleThemeToggle}
              title={resolvedTheme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
              aria-label={resolvedTheme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
              className="hidden h-9 w-9 shrink-0 cursor-pointer items-center justify-center rounded-lg border border-line bg-surface text-ink transition hover:bg-hover sm:inline-flex"
            >
              {resolvedTheme === 'dark' ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>

            <div ref={profileRef} className="relative shrink-0">
              <button
                type="button"
                onClick={() => setProfileOpen((v) => !v)}
                aria-haspopup="menu"
                aria-expanded={profileOpen}
                aria-label={`Account menu for ${user.name}`}
                className="flex cursor-pointer items-center gap-1.5 rounded-lg border border-line bg-surface py-1 pr-2 pl-1 transition hover:bg-hover sm:gap-2"
              >
                <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-brand text-[11px] font-bold text-brand-ink">
                  {makeInitials(user.name)}
                </span>
                <span className="hidden min-w-0 text-left xl:block">
                  <span className="block max-w-[120px] truncate text-xs leading-tight font-semibold text-ink">{user.name}</span>
                  <span className="block max-w-[120px] truncate text-[10px] leading-tight text-faint">{user.email}</span>
                </span>
                <ChevronDown className="h-3.5 w-3.5 shrink-0 text-faint" />
              </button>
              {profileOpen && (
                <div
                  role="menu"
                  className="absolute top-full right-0 z-50 mt-2 w-60 max-w-[calc(100vw-1.5rem)] overflow-hidden rounded-xl border border-line bg-surface shadow-pop"
                >
                  <div className="border-b border-line px-4 py-3">
                    <div className="truncate text-sm font-bold text-ink">{user.name}</div>
                    <div className="truncate text-xs text-muted">{user.email}</div>
                  </div>
                  <div className="p-1.5">
                    {profileActions.map((action, i) => {
                      const Icon = action.icon
                      return (
                        <div key={`${action.label}-${i}`}>
                          {action.dividerBefore && <div className="my-1.5 border-t border-line" />}
                          <button
                            type="button"
                            role="menuitem"
                            onClick={() => {
                              setProfileOpen(false)
                              action.onClick()
                            }}
                            className={cn(
                              'flex min-h-11 w-full cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-[13px] font-medium transition',
                              action.danger ? 'text-ink hover:bg-soft' : 'text-muted hover:bg-hover hover:text-ink',
                            )}
                          >
                            {Icon && <Icon className="h-4 w-4 shrink-0" />}
                            {action.label}
                            {action.danger && <LogOut className="ml-auto h-3.5 w-3.5" />}
                          </button>
                        </div>
                      )
                    })}
                  </div>
                </div>
              )}
            </div>
          </div>
        </header>

        <main id="main-content" className="mx-auto w-full min-w-0 max-w-[1440px] flex-1 px-3 py-5 sm:px-6 sm:py-6 lg:px-8">
          <Outlet />
        </main>

        <footer className="no-print mx-auto flex w-full max-w-[1440px] flex-wrap items-center justify-between gap-2 px-3 pb-6 text-[11px] text-faint sm:px-6 lg:px-8">
          <span>© {new Date().getFullYear()} HomeFlow</span>
          <span>{variant === 'admin' ? 'Super Admin Panel' : 'Private household workspace'} · all amounts in PKR (Rs.)</span>
        </footer>
      </div>

      {/* Mobile search overlay */}
      {mobileSearch && (
        <div
          className="fixed inset-0 z-[70] bg-black/55 backdrop-blur-[2px] lg:hidden"
          role="dialog"
          aria-modal="true"
          aria-label="Search pages and actions"
          onClick={() => setMobileSearch(false)}
        >
          <div className="border-b border-line bg-surface p-3 shadow-pop sm:p-4" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center gap-2">
              <SearchBox items={searchItems} onNavigate={handleNavigate} autoFocus className="min-w-0 flex-1" />
              <button
                type="button"
                onClick={() => setMobileSearch(false)}
                className="inline-flex h-11 w-11 shrink-0 cursor-pointer items-center justify-center rounded-lg border border-line bg-surface text-ink"
                aria-label="Close search"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
