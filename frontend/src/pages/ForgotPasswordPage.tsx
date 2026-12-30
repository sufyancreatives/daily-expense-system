import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { Link } from 'react-router-dom'
import { ArrowLeft, Mail, ShieldCheck } from 'lucide-react'
import AuthLayout from '../components/layout/AuthLayout'
import { Button, ErrorBanner, Field, Input } from '../components/ui'
import { forgotPasswordSchema } from '../schemas/auth'
import type { ForgotPasswordValues } from '../schemas/auth'
import { useAuth } from '../context/AuthContext'

export default function ForgotPasswordPage() {
  const { forgotPassword } = useAuth()
  const [sent, setSent] = useState(false)
  const [serverError, setServerError] = useState('')
  const [sentEmail, setSentEmail] = useState('')

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<ForgotPasswordValues>({
    resolver: zodResolver(forgotPasswordSchema),
    defaultValues: { email: '' },
  })

  const onSubmit = async (values: ForgotPasswordValues) => {
    setServerError('')
    try {
      await forgotPassword(values.email.trim())
      setSentEmail(values.email.trim())
      setSent(true)
    } catch (err) {
      setServerError(err instanceof Error ? err.message : 'Could not process the request. Please try again.')
    }
  }

  if (sent) {
    return (
      <AuthLayout
        title="Check your email"
        subtitle="Password reset instructions are on the way."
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
            <Mail className="h-5 w-5" />
          </div>
          <p className="text-sm leading-relaxed text-muted">
            If an account exists for <span className="font-semibold text-ink">{sentEmail}</span>, we sent a password reset
            link to it. The link is time-limited and can be used once.
          </p>
          <div className="rounded-lg border border-line bg-panel px-4 py-3 text-xs leading-relaxed text-muted">
            <ShieldCheck className="mr-1.5 inline h-3.5 w-3.5 text-ink" />
            For your protection we do not reveal whether an email is registered. Didn't get it? Check spam, or try again
            in a few minutes.
          </div>
          <Button type="button" variant="secondary" className="w-full" onClick={() => setSent(false)}>
            Try another email address
          </Button>
        </div>
      </AuthLayout>
    )
  }

  return (
    <AuthLayout
      title="Forgot your password?"
      subtitle="Enter your account email and we'll send you a secure reset link."
      footer={
        <p className="text-center text-xs text-muted">
          Remembered it?{' '}
          <Link to="/auth/login" className="font-semibold text-ink underline underline-offset-2">
            Back to sign in
          </Link>
        </p>
      }
    >
      <form onSubmit={handleSubmit(onSubmit)} className="space-y-4" noValidate>
        {serverError && <ErrorBanner message={serverError} />}
        <Field label="Email address" required error={errors.email?.message} htmlFor="forgot-email">
          <Input
            id="forgot-email"
            type="email"
            autoComplete="email"
            placeholder="you@example.com"
            aria-invalid={!!errors.email}
            {...register('email')}
          />
        </Field>
        <Button type="submit" size="lg" className="w-full" loading={isSubmitting}>
          {isSubmitting ? 'Sending reset link…' : 'Send reset link'}
        </Button>
      </form>
    </AuthLayout>
  )
}
