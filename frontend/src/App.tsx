import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { Loader2 } from 'lucide-react'
import type { ReactNode } from 'react'
import { AuthProvider, useAuth } from './context/AuthContext'
import { AdminAuthProvider, useAdminAuth } from './context/AdminAuthContext'
import { ThemeProvider } from './context/ThemeContext'
import { ToastProvider } from './context/ToastContext'

/* ------------------------------------------------------------------ */
/*  Pages                                                             */
/* ------------------------------------------------------------------ */
// Public
import LoginPage from './pages/LoginPage'
import RegisterPage from './pages/RegisterPage'
import VerifyEmailPage from './pages/VerifyEmailPage'
import ForgotPasswordPage from './pages/ForgotPasswordPage'
import ResetPasswordPage from './pages/ResetPasswordPage'
import VerifyEmailChangePage from './pages/VerifyEmailChangePage'
// Admin
import AdminLoginPage from './pages/AdminLoginPage'
import AdminLayout from './pages/admin/AdminLayout'
import AdminDashboardPage from './pages/admin/AdminDashboardPage'
import AdminUsersPage from './pages/admin/AdminUsersPage'
import AdminUserDetailPage from './pages/admin/AdminUserDetailPage'
import AdminActivityPage from './pages/admin/AdminActivityPage'
import AdminSettingsPage from './pages/admin/AdminSettingsPage'
import AdminAnnouncementsPage from './pages/admin/AdminAnnouncementsPage'
import AdminReportsPage from './pages/admin/AdminReportsPage'
import AdminAuditLogsPage from './pages/admin/AdminAuditLogsPage'
import AdminSupportAccessPage from './pages/admin/AdminSupportAccessPage'
import AdminBackupsPage from './pages/admin/AdminBackupsPage'
import AdminProfilePage from './pages/admin/AdminProfilePage'
// User
import UserLayout from './pages/user/UserLayout'
import DashboardPage from './pages/user/DashboardPage'
import IncomePage from './pages/user/IncomePage'
import FixedExpensesPage from './pages/user/FixedExpensesPage'
import DailyExpensesPage from './pages/user/DailyExpensesPage'
import LoansPage from './pages/user/LoansPage'
import ReportsPage from './pages/user/ReportsPage'
import HistoryPage from './pages/user/HistoryPage'
import CategoriesPage from './pages/user/CategoriesPage'
import SettingsPage from './pages/user/SettingsPage'
import BackupsPage from './pages/user/BackupsPage'
import AccountPage from './pages/user/AccountPage'
import NotFoundPage from './pages/NotFoundPage'

function FullScreenLoader() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-page">
      <div className="flex items-center gap-2.5 text-sm text-muted">
        <Loader2 className="h-5 w-5 animate-spin text-ink" /> Loading HomeFlow…
      </div>
    </div>
  )
}

function RequireAuth({ children }: { children: ReactNode }) {
  const { user, checking } = useAuth()
  const location = useLocation()
  if (checking) return <FullScreenLoader />
  if (!user) return <Navigate to="/auth/login" replace state={{ from: location.pathname }} />
  return <>{children}</>
}

function RequireAdminAuth({ children }: { children: ReactNode }) {
  const { admin, checking } = useAdminAuth()
  const location = useLocation()
  if (checking) return <FullScreenLoader />
  if (!admin) return <Navigate to="/admin/login" replace state={{ from: location.pathname }} />
  return <>{children}</>
}

function HomeRedirect() {
  const { user, checking } = useAuth()
  if (checking) return <FullScreenLoader />
  return <Navigate to={user ? '/dashboard' : '/auth/login'} replace />
}

export default function App() {
  return (
    <ThemeProvider>
      <ToastProvider>
        <BrowserRouter>
          <AuthProvider>
            <AdminAuthProvider>
              <Routes>
                {/* Root: dashboard when signed in, otherwise the user sign-in page */}
                <Route path="/" element={<HomeRedirect />} />

                {/* Public auth */}
                <Route path="/auth/login" element={<LoginPage />} />
                <Route path="/auth/register" element={<RegisterPage />} />
                <Route path="/auth/verify-email" element={<VerifyEmailPage />} />
                <Route path="/auth/forgot-password" element={<ForgotPasswordPage />} />
                <Route path="/auth/reset-password" element={<ResetPasswordPage />} />
                <Route path="/auth/verify-email-change" element={<VerifyEmailChangePage />} />

                {/* Admin */}
                <Route path="/admin/login" element={<AdminLoginPage />} />
                <Route
                  path="/admin"
                  element={
                    <RequireAdminAuth>
                      <AdminLayout />
                    </RequireAdminAuth>
                  }
                >
                  <Route index element={<Navigate to="/admin/dashboard" replace />} />
                  <Route path="dashboard" element={<AdminDashboardPage />} />
                  <Route path="users" element={<AdminUsersPage />} />
                  <Route path="users/:userId" element={<AdminUserDetailPage />} />
                  <Route path="activity" element={<AdminActivityPage />} />
                  <Route path="settings" element={<AdminSettingsPage />} />
                  <Route path="announcements" element={<AdminAnnouncementsPage />} />
                  <Route path="reports" element={<AdminReportsPage />} />
                  <Route path="audit-logs" element={<AdminAuditLogsPage />} />
                  <Route path="support-access" element={<AdminSupportAccessPage />} />
                  <Route path="backups" element={<AdminBackupsPage />} />
                  <Route path="profile" element={<AdminProfilePage />} />
                </Route>

                {/* User household workspace */}
                <Route
                  element={
                    <RequireAuth>
                      <UserLayout />
                    </RequireAuth>
                  }
                >
                  <Route path="dashboard" element={<DashboardPage />} />
                  <Route path="income" element={<IncomePage />} />
                  <Route path="fixed-expenses" element={<FixedExpensesPage />} />
                  <Route path="daily-expenses" element={<DailyExpensesPage />} />
                  <Route path="borrowed" element={<LoansPage mode="borrowed" />} />
                  <Route path="lent" element={<LoansPage mode="lent" />} />
                  <Route path="loans" element={<Navigate to="/borrowed" replace />} />
                  <Route path="reports" element={<ReportsPage />} />
                  <Route path="history" element={<HistoryPage />} />
                  <Route path="categories" element={<CategoriesPage />} />
                  <Route path="settings" element={<SettingsPage />} />
                  <Route path="backups" element={<BackupsPage />} />
                  <Route path="account" element={<AccountPage />} />
                </Route>

                <Route path="*" element={<NotFoundPage />} />
              </Routes>
            </AdminAuthProvider>
          </AuthProvider>
        </BrowserRouter>
      </ToastProvider>
    </ThemeProvider>
  )
}
