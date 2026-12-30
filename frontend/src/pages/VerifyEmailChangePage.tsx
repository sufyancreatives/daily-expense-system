import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { CheckCircle2, ShieldAlert } from 'lucide-react'
import AuthLayout from '../components/layout/AuthLayout'
import { Button, ErrorBanner, Loading } from '../components/ui'
import { useAuth } from '../context/AuthContext'

export default function VerifyEmailChangePage() {
  const [searchParams] = useSearchParams()
  const token = searchParams.get('token') || ''
  const navigate = useNavigate()
  const { verifyEmailChange } = useAuth()
  const [state, setState] = useState<'verifying' | 'done' | 'error'>('verifying')
  const [error, setError] = useState('')

  useEffect(() => {
    if (!token) {
      setError('No confirmation token found in this link.')
      setState('error')
      return
    }
    let cancelled = false
    setState('verifying')
    verifyEmailChange(token)
      .then(() => {
        if (!cancelled) setState('done')
      })
      .catch((err) => {
        if (cancelled) return
        setError(err instanceof Error ? err.message : 'Email change failed. The link may be invalid or expired.')
        setState('error')
      })
    return () => {
      cancelled = true
    }
  }, [token, verifyEmailChange])

  if (state === 'verifying') {
    return (
      <AuthLayout title="Confirming email change" subtitle="Please wait while we verify the new address.">
        <Loading label="Confirming email change…" />
      </AuthLayout>
    )
  }

  if (state === 'done') {
    return (
      <AuthLayout
        title="Email address updated"
        subtitle="Your sign-in email has been changed and all sessions were signed out for your protection."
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
            <CheckCircle2 className="h-5 w-5" />
          </div>
          <p className="text-sm leading-relaxed text-muted">Sign in again using your new email address.</p>
          <Button type="button" size="lg" className="w-full" onClick={() => navigate('/auth/login', { replace: true, state: { message: 'Email address updated. Please sign in with your new email.' } })}>
            Continue to sign in
          </Button>
        </div>
      </AuthLayout>
    )
  }

  return (
    <AuthLayout
      title="Could not confirm email change"
      subtitle="This confirmation link is invalid or has expired."
      footer={
        <p className="text-center text-xs text-muted">
          <Link to="/auth/login" className="font-semibold text-ink underline underline-offset-2">
            Go to sign in
          </Link>
        </p>
      }
    >
      <div className="space-y-5">
        <div className="flex h-12 w-12 items-center justify-center rounded-full border border-line bg-panel text-ink">
          <ShieldAlert className="h-5 w-5" />
        </div>
        <ErrorBanner message={error} />
        <p className="text-sm leading-relaxed text-muted">
          Sign in and request a new email change from Account &amp; Security if you still need to update your address.
        </p>
        <Button type="button" className="w-full" onClick={() => navigate('/auth/login')}>
          Back to sign in
        </Button>
      </div>
    </AuthLayout>
  )
}
