export interface User {
  id: number
  full_name: string
  email: string
  email_verified: boolean
  is_active: boolean
  account_status: string
  permissions: string[]
  last_login_at: string | null
  created_at: string
}

export interface Admin {
  id: number
  full_name: string
  email: string
  role: string
  is_active: boolean
  last_login_at: string | null
  created_at: string
}

export interface Grant {
  id: number
  user_id: number
  user_email: string
  user_name: string
  admin_id: number
  admin_name: string
  admin_email: string
  reason: string
  expires_at: string | null
  revoked_at: string | null
  access_count: number
  last_accessed_at: string | null
  created_at: string
  is_active: boolean
  state: string
}

export interface PlatformSettings {
  platform_name: string
  platform_logo_url: string
  registration_enabled: boolean
  require_email_verification: boolean
  maintenance_mode: boolean
  announcement: string
  password_min_length: number
  password_require_upper: boolean
  password_require_lower: boolean
  password_require_digit: boolean
  password_require_symbol: boolean
  session_idle_minutes: number
  session_absolute_hours: number
  remember_me_days: number
  remember_me_idle_days: number
  max_failed_logins: number
  lockout_minutes: number
  support_access_enabled: boolean
  meta: {
    email_configured: boolean
    email_transport: string
    environment: string
    is_production: boolean
    is_dev: boolean
    frontend_url: string
  }
}

export interface AdminCardStats {
  total_users: number
  active_users: number
  inactive_users: number
  suspended_users: number
  pending_users: number
  verified_users: number
  unverified_users: number
  new_this_month: number
  new_today: number
}

export interface AdminUserRow {
  id: number
  full_name: string
  email: string
  email_verified: boolean
  is_active: boolean
  account_status: string
  last_login_at: string | null
  is_locked: boolean
  created_at: string
  updated_at: string
  counts: Record<string, number>
  activity_summary: {
    login_count: number
    failed_login_count: number
    last_login_at: string | null
    recent_actions: Array<{ action: string; entity_type: string | null; created_at: string }>
  }
}

export interface PlatformMonth {
  month: string
  label: string
  new_users: number
  verified_users: number
  active_users: number
  suspended_accounts: number
  deleted_accounts: number
}

export interface PlatformReport {
  year: number
  generated_at: string
  privacy_note: string
  summary: {
    total_users: number
    active_users: number
    inactive_users: number
    suspended_users: number
    pending_users: number
    verified_users: number
    unverified_users: number
    new_this_year: number
    new_this_month: number
    new_today: number
    suspensions_this_year: number
  }
  months: PlatformMonth[]
  status_breakdown: Record<string, number>
}

export interface Category {
  id: number
  name: string
  category_type: 'income' | 'fixed_expense' | 'daily_expense' | string
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface IncomeRecord {
  id: number
  title: string
  income_type: 'regular' | 'extra'
  amount: string
  received_date: string
  category_id: number | null
  category_name: string | null
  notes: string | null
  created_at: string
  updated_at: string
}

export interface Template {
  id: number
  category_id: number
  category_name: string | null
  title: string
  expected_amount: string
  due_day: number
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface Bill {
  id: number
  template_id: number | null
  category_id: number
  category_name: string | null
  title: string
  amount: string
  paid_amount: string
  remaining_amount: string
  billing_month: string | null
  expense_date: string
  due_date: string | null
  payment_status: 'unpaid' | 'partially_paid' | 'paid' | string
  paid_at: string | null
  notes: string | null
  created_at: string
  updated_at: string
}

export interface DailyExpense {
  id: number
  category_id: number
  category_name: string | null
  description: string
  amount: string
  expense_date: string
  payment_method: string | null
  notes: string | null
  created_at: string
  updated_at: string
}

export interface Repayment {
  id: number
  borrowing_id: number
  amount: string
  payment_date: string
  notes: string | null
  created_at: string
}

export interface Borrowing {
  id: number
  person_name: string
  original_amount: string
  repaid_amount: string
  outstanding_amount: string
  borrowed_date: string
  purpose: string | null
  status: 'outstanding' | 'partially_repaid' | 'fully_repaid' | string
  created_at: string
  updated_at: string
  repayments?: Repayment[]
}

export interface Receipt {
  id: number
  lending_id: number
  amount: string
  received_date: string
  notes: string | null
  created_at: string
}

export interface Lending {
  id: number
  person_name: string
  original_amount: string
  received_amount: string
  outstanding_amount: string
  lent_date: string
  purpose: string | null
  status: 'outstanding' | 'partially_returned' | 'fully_returned' | string
  created_at: string
  updated_at: string
  receipts?: Receipt[]
}

export interface AppSettings {
  household_name: string
  currency: string
  opening_cash_balance: string
  updated_at?: string
  can_manage?: boolean
}

export interface AuditEntry {
  id: number
  user_id: number | null
  username: string | null
  action: string
  entity_type: string | null
  entity_id: number | null
  details: string | null
  ip_address: string | null
  created_at: string
}

export interface BackupMeta {
  filename: string
  size_bytes: number
  created_at: string
  counts?: Record<string, number>
}

export interface Summary {
  month: string
  month_label: string
  opening_cash_balance: string
  available_balance: string | null
  regular_income: string
  extra_income: string
  lent_money: string
  total_income: string
  fixed_expenses_paid: string
  fixed_expenses_billed: string
  unpaid_fixed_bills: string
  daily_expenses: string
  borrowed_money: string
  total_expenses: string
  remaining_balance: string
  borrowing_repayments_made: string
  lending_receipts_received: string
  net_cash_flow: string
}

export interface TrendPoint {
  month: string
  label: string
  income: string
  expenses: string
  remaining_balance?: string
  net_cash_flow: string
}

export interface IncomeByCategory {
  category: string
  regular: string
  extra: string
  total: string
}

export interface DailyByCategory {
  category: string
  amount: string
  count: number
}

export interface ReportBill {
  id: number
  title: string
  category: string
  amount: string
  paid_amount: string
  remaining_amount: string
  payment_status: string
  due_date: string | null
  paid_at: string | null
}

export interface ReportIncome {
  id: number
  title: string
  income_type: string
  amount: string
  received_date: string
  category: string
  notes: string | null
}

export interface ReportDaily {
  id: number
  description: string
  category: string
  amount: string
  expense_date: string
  payment_method: string | null
  notes: string | null
}

export interface ReportLoanMovement {
  id: number
  person_name: string
  amount: string
  payment_date?: string
  received_date?: string
  notes: string | null
}

export interface MonthlyReport {
  month: string
  month_label: string
  household_name?: string
  summary: Summary
  income: ReportIncome[]
  income_by_category: IncomeByCategory[]
  fixed_bills: ReportBill[]
  daily_expenses: ReportDaily[]
  daily_by_category: DailyByCategory[]
  borrowing_repayments: ReportLoanMovement[]
  lending_receipts: ReportLoanMovement[]
  outstanding_borrowings: string
  outstanding_lending: string
  trend: TrendPoint[]
}

export interface RecentTransaction {
  kind: string
  label: string
  detail: string
  amount: string
  direction: 'in' | 'out'
  date: string
}

export interface DashboardData {
  month: string
  month_label: string
  household_name: string
  summary: Summary
  trend: TrendPoint[]
  income_by_category: IncomeByCategory[]
  daily_by_category: DailyByCategory[]
  unpaid_bills: ReportBill[]
  recent_transactions: RecentTransaction[]
  outstanding_borrowings: string
  outstanding_lending: string
}

export interface Paged<T> {
  items: T[]
  total: number
  limit?: number
  offset?: number
}
