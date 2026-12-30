/* ------------------------------------------------------------------ */
/*  Super Admin authentication context                                */
/*                                                                    */
/*  Separate cookie pair (hf_admin_session / hf_admin_csrf).          */
/* ------------------------------------------------------------------ */

import { createContext, useContext, useEffect, useState, useCallback } from 'react'
import { api, type ApiError } from '../api'
import { useNavigate } from 'react-router-dom'

export interface Admin {
  id: number
  full_name: string
  email: string
  role: string
  is_active: boolean
  last_login_at: string | null
  created_at: string
}

interface AuthState {
  admin: Admin | null
  checking: boolean
}

interface AdminAuthContextType extends AuthState {
  login: (email: string, password: string) => Promise<Admin>
  logout: () => Promise<void>
  me: () => Promise<Admin>
}

const AdminAuthContext = createContext<AdminAuthContextType | null>(null)

export function useAdminAuth() {
  const ctx = useContext(AdminAuthContext)
  if (!ctx) throw new Error('useAdminAuth used outside AdminAuthProvider')
  return ctx
}

export function AdminAuthProvider({ children }: { children: React.ReactNode }) {
  const [state, setState] = useState<AuthState>({ admin: null, checking: true })
  const navigate = useNavigate()

  const setAdmin = (admin: Admin | null) => setState({ admin, checking: false })

  const boot = useCallback(async () => {
    try {
      const me = await api<Admin>('/admin/auth/me', { admin: true })
      setAdmin(me)
    } catch {
      setAdmin(null)
    }
  }, [])

  useEffect(() => {
    boot()
    const onUnauth = (event: Event) => {
      const detail = (event as CustomEvent<{ admin?: boolean }>).detail
      if (detail?.admin) setAdmin(null)
    }
    window.addEventListener('homeflow:unauthorized', onUnauth)
    return () => window.removeEventListener('homeflow:unauthorized', onUnauth)
  }, [boot])

  const login = useCallback(async (email: string, password: string) => {
    const data = await api<{ admin: Admin; expires_in: number }>('/admin/auth/login', {
      admin: true,
      method: 'POST',
      body: { email, password },
    })
    setAdmin(data.admin)
    return data.admin
  }, [])

  const logout = useCallback(async () => {
    try {
      await api('/admin/auth/logout', { admin: true, method: 'POST' })
    } finally {
      setAdmin(null)
      navigate('/admin/login', { replace: true })
    }
  }, [navigate])

  const me = useCallback(async () => {
    const data = await api<Admin>('/admin/auth/me', { admin: true })
    setAdmin(data)
    return data
  }, [])

  const value: AdminAuthContextType = { ...state, login, logout, me }
  return (
    <AdminAuthContext.Provider value={value}>
      {children}
    </AdminAuthContext.Provider>
  )
}
