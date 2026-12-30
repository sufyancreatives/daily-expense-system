import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { CheckCircle2, Mail, ShieldAlert } from 'lucide-react'
import AuthLayout from '../components/layout/AuthLayout'
import { Button, ErrorBanner, Field, Input, Loading, SuccessBanner } from '../components/ui'
import { useAuth } from '../context/AuthContext'

export default function VerifyEmailPage() {
  const [searchParams] = useSearchParams()
  const token = searchParams.get('token') || ''
  const navigate = useNavigate()
  const { verifyEmail, resendVerification } = useAuth()
  const [state, setState] = useState<'verifying' | 'done' | 'error'>('verifying')
  const [error, setError] = useState('')

  const [email, setEmail] = useState('')
  const [resending, setResending] = useState(false)
  const [resendError, setResendError] = useState('')
  const [resendMessage, setResendMessage] = useState('')

  useEffect(() => {
    if (!token) {
      setError('No verification token found in this link. Enter your email below to request a new link.')
      setState('error')
      return
    }
    let cancelled = false
    setState('verifying')
    verifyEmail(token)
      .then(() => {
        if (!cancelled) setState('done')
      })
      .catch((err) => {
        if (cancelled) return
        setError(err instanceof Error ? err.message : 'Verification failed. The link may be invalid or expired.')
        setState('error')
      })
    return () => {
      cancelled = true
    }
  }, [token, verifyEmail])

  const resend = async (e: FormEvent) => {
    e.preventDefault()
    setResendError('')
    setResendMessage('')
    if (!email.trim()) {
      setResendError('Enter the email address you registered with.')
      return
    }
    setResending(true)
    try {
      await resendVerification(email.trim())
      setResendMessage('If the account exists and is unverified, a new verification email has been sent. Check your inbox and spam folder.')
    } catch (err) {
      setResendError(err instanceof Error ? err.message : 'Could not resend the verification email.')
    } finally {
      setResending(false)
    }
  }

  if (state === 'verifying') {
    return (
      <AuthLayout title="Verifying your email" subtitle="Hang tight — this only takes a moment.">
        <Loading label="Verifying email address…" />
      </AuthLayout>
    )
  }

  if (state === 'done') {
    return (
      <AuthLayout
        title="Email verified"
        subtitle="Your account is active. You can now sign in to your household workspace."
        footer={
          <p className="text-center text-xs text-muted">
            Need help? <Link to="/auth/login" className="font-semibold text-ink underline underline-offset-2">Back to sign in</Link>
          </p>
        }
      >
        <div className="space-y-5">
          <div className="flex h-12 w-12 items-center justify-center rounded-full border border-line bg-panel text-ink">
            <CheckCircle2 className="h-5 w-5" />
          </div>
          <p className="text-sm leading-relaxed text-muted">
            Thank you for confirming your email address. Sign in to start recording income, expenses and udhar.
          </p>
          <Button type="button" size="lg" className="w-full" onClick={() => navigate('/auth/login', { replace: true, state: { message: 'Email verified. Please sign in.' } })}>
            Continue to sign in
          </Button>
        </div>
      </AuthLayout>
    )
  }

  return (
    <AuthLayout
      title="Verification link problem"
      subtitle="The link may have expired or already been used. Request a fresh one below."
      footer={
        <p className="text-center text-xs text-muted">
          <Link to="/auth/login" className="font-semibold text-ink underline underline-offset-2">
            Back to sign in
          </Link>
        </p>
      }
    >
      <div className="space-y-5">
        <div className="flex h-12 w-12 items-center justify-center rounded-full border border-line bg-panel text-ink">
          <ShieldAlert className="h-5 w-5" />
        </div>
        <ErrorBanner message={error} />
        {resendMessage && <SuccessBanner message={resendMessage} />}
        {resendError && <ErrorBanner message={resendError} />}
        <form onSubmit={resend} className="space-y-4" noValidate>
          <Field label="Email address" required hint="We'll send a new verification link if the account is still unverified.">
            <div className="relative">
              <Mail className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-faint" />
              <Input
                type="email"
                autoComplete="email"
                placeholder="you@example.com"
                className="pl-9"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </div>
          </Field>
          <Button type="submit" className="w-full" loading={resending}>
            Resend verification email
          </Button>
        </form>
      </div>
    </AuthLayout>
  )
}
