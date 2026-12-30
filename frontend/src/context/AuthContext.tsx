/* ------------------------------------------------------------------ */
/*  User (household) authentication context                           */
/*                                                                    */
/*  Sessions are HttpOnly cookies (hf_session / hf_csrf). This context */
/*  bootstraps by calling /api/v1/auth/me and re-authenticates on     */
/*  401 responses anywhere in the app.                                */
/* ------------------------------------------------------------------ */

import { createContext, useContext, useEffect, useState, useCallback } from 'react'
import { api, type ApiError } from '../api'
import { useNavigate } from 'react-router-dom'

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

interface AuthState {
  user: User | null
  checking: boolean
}

interface AuthContextType extends AuthState {
  login: (email: string, password: string, rememberMe?: boolean) => Promise<User>
  logout: () => Promise<void>
  register: (data: {
    full_name: string
    email: string
    password: string
    confirm_password: string
    accept_terms: boolean
  }) => Promise<{ verification_required: boolean; dev_verification_url: string | null }>
  verifyEmail: (token: string) => Promise<void>
  resendVerification: (email: string) => Promise<void>
  forgotPassword: (email: string) => Promise<void>
  resetPassword: (token: string, new_password: string, confirm_password: string) => Promise<void>
  changePassword: (current_password: string, new_password: string, confirm_password: string) => Promise<void>
  changeEmail: (new_email: string, current_password: string) => Promise<{ pending_email: string; dev_verification_url: string | null }>
  verifyEmailChange: (token: string) => Promise<{ email: string }>
  updateProfile: (full_name: string) => Promise<User>
  updateSettings: (data: Record<string, unknown>) => Promise<void>
  getSettings: () => Promise<any>
  getSessions: () => Promise<any[]>
  revokeSession: (sessionId: number) => Promise<void>
  revokeOtherSessions: () => Promise<void>
  activity: (limit?: number) => Promise<any[]>
  revokeSupportGrant: (grantId: number) => Promise<void>
}

const AuthContext = createContext<AuthContextType | null>(null)

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth used outside AuthProvider')
  return ctx
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [state, setState] = useState<AuthState>({ user: null, checking: true })
  const navigate = useNavigate()

  const setUser = (user: User | null) => setState({ user, checking: false })

  const boot = useCallback(async () => {
    try {
      const me = await api<User>('/auth/me')
      setUser(me)
    } catch {
      setUser(null)
    }
  }, [])

  useEffect(() => {
    boot()
    const onUnauth = (event: Event) => {
      const detail = (event as CustomEvent<{ admin?: boolean }>).detail
      if (!detail?.admin) setUser(null)
    }
    window.addEventListener('homeflow:unauthorized', onUnauth)
    return () => window.removeEventListener('homeflow:unauthorized', onUnauth)
  }, [boot])

  const login = useCallback(async (email: string, password: string, rememberMe = false) => {
    const data = await api<{ user: User; expires_in: number }>('/auth/login', {
      method: 'POST',
      body: { email, password, remember_me: rememberMe },
    })
    setUser(data.user)
    return data.user
  }, [])

  const logout = useCallback(async () => {
    try {
      await api('/auth/logout', { method: 'POST' })
    } finally {
      setUser(null)
      navigate('/auth/login', { replace: true })
    }
  }, [navigate])

  const register = useCallback(async (data: {
    full_name: string
    email: string
    password: string
    confirm_password: string
    accept_terms: boolean
  }) => {
    return api<{ verification_required: boolean; dev_verification_url: string | null }>('/auth/register', {
      method: 'POST',
      body: data,
    })
  }, [])

  const verifyEmail = useCallback(async (token: string) => {
    await api('/auth/verify-email', { method: 'POST', body: { token } })
  }, [])

  const resendVerification = useCallback(async (email: string) => {
    await api('/auth/resend-verification', { method: 'POST', body: { email } })
  }, [])

  const forgotPassword = useCallback(async (email: string) => {
    await api('/auth/forgot-password', { method: 'POST', body: { email } })
  }, [])

  const resetPassword = useCallback(async (token: string, new_password: string, confirm_password: string) => {
    await api('/auth/reset-password', { method: 'POST', body: { token, new_password, confirm_password } })
  }, [])

  const changePassword = useCallback(async (current_password: string, new_password: string, confirm_password: string) => {
    await api('/auth/change-password', { method: 'POST', body: { current_password, new_password, confirm_password } })
    setUser(null)
  }, [])

  const changeEmail = useCallback(async (new_email: string, current_password: string) => {
    return api<{ pending_email: string; dev_verification_url: string | null }>('/auth/change-email', {
      method: 'POST',
      body: { new_email, current_password },
    })
  }, [])

  const verifyEmailChange = useCallback(async (token: string) => {
    const data = await api<{ email: string }>('/auth/verify-email-change', { method: 'POST', body: { token } })
    setUser(null)
    return data
  }, [])

  const updateProfile = useCallback(async (full_name: string) => {
    const data = await api<User>('/auth/profile', { method: 'PUT', body: { full_name } })
    setState((s) => ({ ...s, user: s.user ? { ...s.user, full_name } : null }))
    return data
  }, [])

  const updateSettings = useCallback(async (data: Record<string, unknown>) => {
    await api('/settings', { method: 'PUT', body: data })
  }, [])

  const getSettings = useCallback(async () => api('/settings'), [])

  const getSessions = useCallback(async () => {
    const data = await api<{ items: any[] }>('/auth/sessions')
    return data.items
  }, [])

  const revokeSession = useCallback(async (sessionId: number) => {
    await api(`/auth/sessions/${sessionId}`, { method: 'DELETE' })
  }, [])

  const revokeOtherSessions = useCallback(async () => {
    await api('/auth/sessions/revoke-others', { method: 'POST' })
  }, [])

  const activity = useCallback(async (limit = 30) => {
    const data = await api<{ items: any[] }>(`/auth/activity?limit=${limit}`)
    return data.items
  }, [])

  const revokeSupportGrant = useCallback(async (grantId: number) => {
    await api(`/support/grants/${grantId}/revoke`, { method: 'POST' })
  }, [])

  const value: AuthContextType = {
    ...state,
    login,
    logout,
    register,
    verifyEmail,
    resendVerification,
    forgotPassword,
    resetPassword,
    changePassword,
    changeEmail,
    verifyEmailChange,
    updateProfile,
    updateSettings,
    getSettings,
    getSessions,
    revokeSession,
    revokeOtherSessions,
    activity,
    revokeSupportGrant,
  }

  return (
    <AuthContext.Provider value={value}>
      {children}
    </AuthContext.Provider>
  )
}
