import { useMemo } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Activity,
  DatabaseBackup,
  FileBarChart2,
  FileText,
  LayoutDashboard,
  LogOut,
  Megaphone,
  Settings,
  ShieldAlert,
  UserRound,
  Users,
} from 'lucide-react'
import AppShell from '../../components/layout/AppShell'
import type { NavItem, ProfileAction, SearchItem } from '../../components/layout/AppShell'
import { useAdminAuth } from '../../context/AdminAuthContext'

const NAV: NavItem[] = [
  { to: '/admin/dashboard', label: 'Overview', icon: LayoutDashboard },
  { to: '/admin/users', label: 'Users', icon: Users },
  { to: '/admin/activity', label: 'User Activity', icon: Activity },
  { to: '/admin/reports', label: 'Platform Reports', icon: FileBarChart2 },
  { to: '/admin/announcements', label: 'Announcements', icon: Megaphone },
  { to: '/admin/settings', label: 'Platform Settings', icon: Settings },
  { to: '/admin/support-access', label: 'Support Access', icon: ShieldAlert },
  { to: '/admin/audit-logs', label: 'Audit Logs', icon: FileText },
  { to: '/admin/backups', label: 'Backups', icon: DatabaseBackup },
  { to: '/admin/profile', label: 'Admin Profile', icon: UserRound },
]

export default function AdminLayout() {
  const { admin, logout } = useAdminAuth()
  const navigate = useNavigate()

  const searchItems = useMemo<SearchItem[]>(
    () =>
      NAV.map((n) => ({
        label: n.label,
        to: n.to,
        icon: n.icon,
        hint: 'Admin',
      })),
    [],
  )

  const profileActions = useMemo<ProfileAction[]>(
    () => [
      { label: 'Admin profile', icon: UserRound, onClick: () => navigate('/admin/profile') },
      { label: 'Platform settings', icon: Settings, onClick: () => navigate('/admin/settings') },
      {
        label: 'Sign out',
        icon: LogOut,
        danger: true,
        dividerBefore: true,
        onClick: () => {
          void logout()
        },
      },
    ],
    [navigate, logout],
  )

  return (
    <AppShell
      variant="admin"
      brandSubtitle="Super Admin Panel"
      accentLabel={admin?.role === 'super_admin' ? 'Super Administrator' : admin?.role || 'Administrator'}
      nav={NAV}
      user={{ name: admin?.full_name || 'Administrator', email: admin?.email || '' }}
      profileActions={profileActions}
      searchItems={searchItems}
      notificationsEnabled={false}
    />
  )
}
