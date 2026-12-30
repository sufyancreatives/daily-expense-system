import { useEffect, useState } from 'react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { ArrowRight, ShieldCheck } from 'lucide-react'
import AuthLayout from '../components/layout/AuthLayout'
import { PasswordInput } from '../components/forms/PasswordInput'
import { Button, ErrorBanner, Field, Input } from '../components/ui'
import { loginSchema } from '../schemas/auth'
import type { LoginValues } from '../schemas/auth'
import { useAdminAuth } from '../context/AdminAuthContext'

export default function AdminLoginPage() {
  const { admin, login } = useAdminAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const state = location.state as { from?: string; message?: string } | null
  const [serverError, setServerError] = useState('')

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<LoginValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: { email: '', password: '', remember_me: false },
  })

  useEffect(() => {
    if (admin) navigate('/admin/dashboard', { replace: true })
  }, [admin, navigate])

  const onSubmit = async (values: LoginValues) => {
    setServerError('')
    try {
      await login(values.email.trim(), values.password)
      const from = state?.from
      const target = from && from.startsWith('/admin') && !from.startsWith('/admin/login') ? from : '/admin/dashboard'
      navigate(target, { replace: true })
    } catch (err) {
      setServerError(err instanceof Error ? err.message : 'Could not sign in. Please try again.')
    }
  }

  return (
    <AuthLayout
      variant="admin"
      title="Admin sign in"
      subtitle="Restricted access to the HomeFlow Super Admin Panel."
      footer={
        <div className="space-y-3">
          <p className="flex items-center justify-center gap-1.5 text-center text-[11px] text-faint">
            <ShieldCheck className="h-3 w-3" /> Separate admin session · audited access · rate limited
          </p>
          <p className="text-center text-[11px] text-faint">
            Looking for your household workspace?{' '}
            <Link to="/auth/login" className="font-semibold text-muted underline underline-offset-2 hover:text-ink">
              User sign in
            </Link>
          </p>
        </div>
      }
    >
      <form onSubmit={handleSubmit(onSubmit)} className="space-y-4" noValidate>
        {serverError && <ErrorBanner message={serverError} />}
        <Field label="Admin email" required error={errors.email?.message} htmlFor="admin-email">
          <Input
            id="admin-email"
            type="email"
            autoComplete="username"
            placeholder="admin@homeflow.app"
            aria-invalid={!!errors.email}
            {...register('email')}
          />
        </Field>
        <Field label="Password" required error={errors.password?.message} htmlFor="admin-password">
          <PasswordInput
            id="admin-password"
            autoComplete="current-password"
            placeholder="Enter your admin password"
            aria-invalid={!!errors.password}
            {...register('password')}
          />
        </Field>
        <Button type="submit" size="lg" className="w-full" loading={isSubmitting}>
          {isSubmitting ? 'Signing in…' : 'Sign in to admin panel'}
          {!isSubmitting && <ArrowRight className="h-4 w-4" />}
        </Button>
        <p className="rounded-lg border border-line bg-panel px-3.5 py-2.5 text-[11px] leading-relaxed text-muted">
          Admin accounts are provisioned from server configuration. Private user financial records are never accessible
          here without a user-consented, time-limited and audited support grant.
        </p>
      </form>
    </AuthLayout>
  )
}
