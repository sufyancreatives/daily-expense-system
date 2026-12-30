import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Banknote,
  DatabaseBackup,
  FileBarChart2,
  HandCoins,
  History,
  LayoutDashboard,
  LogOut,
  ReceiptText,
  Settings,
  ShoppingBasket,
  Tags,
  UserRound,
  Wallet,
} from 'lucide-react'
import AppShell from '../../components/layout/AppShell'
import type { NavItem, ProfileAction, SearchItem } from '../../components/layout/AppShell'
import { api } from '../../api'
import { useAuth } from '../../context/AuthContext'
import { useTheme } from '../../context/ThemeContext'
import type { ThemePreference } from '../../context/ThemeContext'
import { useToast } from '../../context/ToastContext'

const NAV: NavItem[] = [
  { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/income', label: 'Income', icon: Wallet },
  { to: '/fixed-expenses', label: 'Fixed Expenses', icon: ReceiptText },
  { to: '/daily-expenses', label: 'Daily Expenses', icon: ShoppingBasket },
  { to: '/borrowed', label: 'Borrowed Money', icon: HandCoins },
  { to: '/lent', label: 'Lent Money', icon: Banknote },
  { to: '/reports', label: 'Reports & Analytics', icon: FileBarChart2 },
  { to: '/history', label: 'Monthly History', icon: History },
  { to: '/categories', label: 'Categories', icon: Tags },
  { to: '/settings', label: 'Settings', icon: Settings },
  { to: '/backups', label: 'Backups', icon: DatabaseBackup },
  { to: '/account', label: 'Account & Security', icon: UserRound },
]

export default function UserLayout() {
  const { user, logout } = useAuth()
  const { setTheme } = useTheme()
  const { toast } = useToast()
  const navigate = useNavigate()
  const [household, setHousehold] = useState('')

  // Load server-side appearance preference once per signed-in user.
  useEffect(() => {
    if (!user) return
    let cancelled = false
    api<{ theme?: ThemePreference; household_name?: string }>('/settings')
      .then((data) => {
        if (cancelled) return
        if (data.theme) setTheme(data.theme)
        if (data.household_name) setHousehold(data.household_name)
      })
      .catch(() => {
        /* non-critical: local preference remains */
      })
    return () => {
      cancelled = true
    }
  }, [user?.id, setTheme])

  const searchItems = useMemo<SearchItem[]>(() => {
    const pages: SearchItem[] = NAV.map((n) => ({ label: n.label, to: n.to, icon: n.icon, hint: 'Page' }))
    return [
      ...pages,
      { label: 'Add income', to: '/income?add=1', icon: Wallet, hint: 'Action' },
      { label: 'Add daily expense', to: '/daily-expenses?add=1', icon: ShoppingBasket, hint: 'Action' },
      { label: 'Add fixed bill', to: '/fixed-expenses?add=1', icon: ReceiptText, hint: 'Action' },
      { label: 'Add borrowed money', to: '/borrowed?add=1', icon: HandCoins, hint: 'Action' },
      { label: 'Add lent money', to: '/lent?add=1', icon: Banknote, hint: 'Action' },
    ]
  }, [])

  const profileActions = useMemo<ProfileAction[]>(
    () => [
      { label: 'Account & security', icon: UserRound, onClick: () => navigate('/account') },
      { label: 'Settings', icon: Settings, onClick: () => navigate('/settings') },
      { label: 'Backups', icon: DatabaseBackup, onClick: () => navigate('/backups') },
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

  const onThemeChange = (theme: ThemePreference) => {
    void api('/settings', { method: 'PUT', body: { theme } }).catch(() => {
      toast({ title: 'Theme applied locally', description: 'Could not save the preference to your account right now.', tone: 'info' })
    })
  }

  return (
    <AppShell
      variant="user"
      brandSubtitle="Household workspace"
      accentLabel={household || user?.full_name || 'My household'}
      nav={NAV}
      user={{ name: user?.full_name || 'Account', email: user?.email || '' }}
      profileActions={profileActions}
      searchItems={searchItems}
      notificationsEnabled
      onThemeChange={onThemeChange}
    />
  )
}
