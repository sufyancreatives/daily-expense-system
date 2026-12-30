import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { ArrowRight, LockKeyhole } from 'lucide-react'
import AuthLayout from '../components/layout/AuthLayout'
import { PasswordInput } from '../components/forms/PasswordInput'
import { Button, Checkbox, ErrorBanner, Field, Input, SuccessBanner } from '../components/ui'
import { loginSchema } from '../schemas/auth'
import type { LoginValues } from '../schemas/auth'
import { useAuth } from '../context/AuthContext'

export default function LoginPage() {
  const { login } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const state = location.state as { from?: string; message?: string } | null
  const from = state?.from
  const [serverError, setServerError] = useState('')

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<LoginValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: { email: '', password: '', remember_me: false },
  })

  const onSubmit = async (values: LoginValues) => {
    setServerError('')
    try {
      await login(values.email.trim(), values.password, !!values.remember_me)
      const target = from && from.startsWith('/') && !from.startsWith('/admin') && !from.startsWith('/auth') ? from : '/dashboard'
      navigate(target, { replace: true })
    } catch (err) {
      setServerError(err instanceof Error ? err.message : 'Could not sign in. Please try again.')
    }
  }

  return (
    <AuthLayout
      title="Welcome back"
      subtitle="Sign in to your private household workspace."
      footer={
        <div className="space-y-4">
          <div className="relative flex items-center gap-3 text-[11px] font-medium tracking-wide text-faint uppercase">
            <span className="h-px flex-1 bg-line" />
            New to HomeFlow
            <span className="h-px flex-1 bg-line" />
          </div>
          <Button type="button" variant="secondary" className="w-full" onClick={() => navigate('/auth/register')}>
            Create an account
          </Button>
          <p className="flex items-center justify-center gap-1.5 text-center text-[11px] text-faint">
            <LockKeyhole className="h-3 w-3" /> Protected by secure sessions, CSRF protection and rate limiting.
          </p>
          <p className="text-center text-[11px] text-faint">
            Administrator?{' '}
            <Link to="/admin/login" className="font-semibold text-muted underline underline-offset-2 hover:text-ink">
              Open admin sign in
            </Link>
          </p>
        </div>
      }
    >
      <form onSubmit={handleSubmit(onSubmit)} className="space-y-4" noValidate>
        {state?.message && <SuccessBanner message={state.message} />}
        {serverError && (
          <div className="space-y-2">
            <ErrorBanner message={serverError} />
            {serverError.toLowerCase().includes('verif') && (
              <Link to="/auth/verify-email" className="inline-flex items-center gap-1 text-xs font-semibold text-ink underline underline-offset-2">
                Resend verification email <ArrowRight className="h-3 w-3" />
              </Link>
            )}
          </div>
        )}

        <Field label="Email address" required error={errors.email?.message} htmlFor="login-email">
          <Input
            id="login-email"
            type="email"
            autoComplete="email"
            placeholder="you@example.com"
            aria-invalid={!!errors.email}
            {...register('email')}
          />
        </Field>

        <Field label="Password" required error={errors.password?.message} htmlFor="login-password">
          <PasswordInput
            id="login-password"
            autoComplete="current-password"
            placeholder="Enter your password"
            aria-invalid={!!errors.password}
            {...register('password')}
          />
        </Field>

        <div className="flex items-center justify-between gap-3">
          <Checkbox label="Remember me" {...register('remember_me')} />
          <Link to="/auth/forgot-password" className="text-xs font-semibold text-muted underline-offset-2 hover:text-ink hover:underline">
            Forgot password?
          </Link>
        </div>

        <Button type="submit" size="lg" className="w-full" loading={isSubmitting}>
          {isSubmitting ? 'Signing in…' : 'Sign in'}
          {!isSubmitting && <ArrowRight className="h-4 w-4" />}
        </Button>
      </form>
    </AuthLayout>
  )
}
