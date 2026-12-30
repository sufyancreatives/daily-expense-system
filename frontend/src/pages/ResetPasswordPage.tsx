import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { ArrowLeft, CheckCircle2, KeyRound } from 'lucide-react'
import AuthLayout from '../components/layout/AuthLayout'
import { PasswordInput, PasswordStrength } from '../components/forms/PasswordInput'
import { Button, ErrorBanner, Field } from '../components/ui'
import { resetPasswordSchema } from '../schemas/auth'
import type { ResetPasswordValues } from '../schemas/auth'
import { useAuth } from '../context/AuthContext'

export default function ResetPasswordPage() {
  const [searchParams] = useSearchParams()
  const token = searchParams.get('token') || ''
  const navigate = useNavigate()
  const { resetPassword } = useAuth()
  const [done, setDone] = useState(false)
  const [serverError, setServerError] = useState('')

  const {
    register,
    handleSubmit,
    watch,
    formState: { errors, isSubmitting },
  } = useForm<ResetPasswordValues>({
    resolver: zodResolver(resetPasswordSchema),
    defaultValues: { new_password: '', confirm_password: '' },
  })
  const password = watch('new_password') || ''

  const onSubmit = async (values: ResetPasswordValues) => {
    setServerError('')
    try {
      await resetPassword(token, values.new_password, values.confirm_password)
      setDone(true)
    } catch (err) {
      setServerError(err instanceof Error ? err.message : 'Could not reset your password. Please request a new link.')
    }
  }

  if (!token) {
    return (
      <AuthLayout
        title="Reset link missing"
        subtitle="This page needs a valid password reset token."
        footer={
          <p className="text-center text-xs text-muted">
            <Link to="/auth/login" className="inline-flex items-center gap-1 font-semibold text-ink underline underline-offset-2">
              <ArrowLeft className="h-3 w-3" /> Back to sign in
            </Link>
          </p>
        }
      >
        <div className="space-y-5">
          <div className="flex h-12 w-12 items-center justify-center rounded-full border border-line bg-panel text-ink">
            <KeyRound className="h-5 w-5" />
          </div>
          <p className="text-sm leading-relaxed text-muted">
            The link you opened does not contain a reset token. Request a fresh link to continue.
          </p>
          <Button type="button" className="w-full" onClick={() => navigate('/auth/forgot-password')}>
            Request a new reset link
          </Button>
        </div>
      </AuthLayout>
    )
  }

  if (done) {
    return (
      <AuthLayout
        title="Password updated"
        subtitle="Your new password is active and existing sessions were signed out."
        footer={
          <p className="text-center text-xs text-muted">
            <Link to="/auth/login" className="font-semibold text-ink underline underline-offset-2">
              Sign in with your new password
            </Link>
          </p>
        }
      >
        <div className="space-y-5">
          <div className="flex h-12 w-12 items-center justify-center rounded-full border border-line bg-panel text-ink">
            <CheckCircle2 className="h-5 w-5" />
          </div>
          <p className="text-sm leading-relaxed text-muted">
            For your security, all previous sessions have been revoked. Sign in again to access your household workspace.
          </p>
          <Button type="button" className="w-full" onClick={() => navigate('/auth/login', { replace: true, state: { message: 'Password updated. Please sign in.' } })}>
            Continue to sign in
          </Button>
        </div>
      </AuthLayout>
    )
  }

  return (
    <AuthLayout
      title="Set a new password"
      subtitle="Choose a strong password you haven't used before."
      footer={
        <p className="text-center text-xs text-muted">
          <Link to="/auth/login" className="inline-flex items-center gap-1 font-semibold text-ink underline underline-offset-2">
            <ArrowLeft className="h-3 w-3" /> Back to sign in
          </Link>
        </p>
      }
    >
      <form onSubmit={handleSubmit(onSubmit)} className="space-y-4" noValidate>
        {serverError && <ErrorBanner message={serverError} />}
        <Field label="New password" required error={errors.new_password?.message} htmlFor="reset-password">
          <PasswordInput
            id="reset-password"
            autoComplete="new-password"
            placeholder="Enter a strong password"
            aria-invalid={!!errors.new_password}
            {...register('new_password')}
          />
          <PasswordStrength password={password} />
        </Field>
        <Field label="Confirm new password" required error={errors.confirm_password?.message} htmlFor="reset-confirm">
          <PasswordInput
            id="reset-confirm"
            autoComplete="new-password"
            placeholder="Re-enter your new password"
            aria-invalid={!!errors.confirm_password}
            {...register('confirm_password')}
          />
        </Field>
        <Button type="submit" size="lg" className="w-full" loading={isSubmitting}>
          {isSubmitting ? 'Updating password…' : 'Update password'}
        </Button>
      </form>
    </AuthLayout>
  )
}
