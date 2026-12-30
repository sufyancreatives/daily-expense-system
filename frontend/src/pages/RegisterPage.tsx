import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { Link, useNavigate } from 'react-router-dom'
import { ArrowRight, CheckCircle2, Mail, ShieldCheck } from 'lucide-react'
import AuthLayout from '../components/layout/AuthLayout'
import { PasswordInput, PasswordStrength } from '../components/forms/PasswordInput'
import { Button, Checkbox, ErrorBanner, Field, InfoBanner, Input, Modal, SuccessBanner } from '../components/ui'
import { registerSchema } from '../schemas/auth'
import type { RegisterValues } from '../schemas/auth'
import { useAuth } from '../context/AuthContext'

export default function RegisterPage() {
  const { register: registerUser, resendVerification } = useAuth()
  const navigate = useNavigate()
  const [serverError, setServerError] = useState('')
  const [sent, setSent] = useState(false)
  const [devUrl, setDevUrl] = useState<string | null>(null)
  const [registeredEmail, setRegisteredEmail] = useState('')
  const [termsOpen, setTermsOpen] = useState(false)
  const [resending, setResending] = useState(false)
  const [resendMessage, setResendMessage] = useState('')

  const {
    register,
    handleSubmit,
    watch,
    formState: { errors, isSubmitting },
  } = useForm<RegisterValues>({
    resolver: zodResolver(registerSchema),
    defaultValues: {
      full_name: '',
      email: '',
      password: '',
      confirm_password: '',
      accept_terms: false,
    },
  })

  const password = watch('password') || ''
  const email = watch('email') || ''

  const onSubmit = async (values: RegisterValues) => {
    setServerError('')
    try {
      const result = await registerUser({
        full_name: values.full_name.trim(),
        email: values.email.trim(),
        password: values.password,
        confirm_password: values.confirm_password,
        accept_terms: values.accept_terms,
      })
      if (result.verification_required) {
        setRegisteredEmail(values.email.trim())
        setDevUrl(result.dev_verification_url)
        setSent(true)
      } else {
        navigate('/auth/login', { replace: true, state: { message: 'Account created. Please sign in to continue.' } })
      }
    } catch (err) {
      setServerError(err instanceof Error ? err.message : 'Could not create your account. Please try again.')
    }
  }

  const resend = async () => {
    if (!registeredEmail) return
    setResending(true)
    setResendMessage('')
    try {
      await resendVerification(registeredEmail)
      setResendMessage('Verification email sent. Please check your inbox (and spam folder).')
    } catch (err) {
      setResendMessage(err instanceof Error ? err.message : 'Could not resend the verification email.')
    } finally {
      setResending(false)
    }
  }

  if (sent) {
    return (
      <AuthLayout
        title="Check your inbox"
        subtitle="One more step to activate your private household workspace."
        footer={
          <p className="text-center text-xs text-muted">
            Already verified?{' '}
            <Link to="/auth/login" className="font-semibold text-ink underline underline-offset-2">
              Sign in
            </Link>
          </p>
        }
      >
        <div className="space-y-5">
          <div className="flex h-12 w-12 items-center justify-center rounded-full border border-line bg-panel text-ink">
            <Mail className="h-5 w-5" />
          </div>
          <div className="space-y-2 text-sm leading-relaxed text-muted">
            <p>
              We sent a verification link to <span className="font-semibold text-ink">{registeredEmail}</span>. Click the
              link in that email to verify your address, then sign in.
            </p>
            <p className="text-xs">The link expires soon for your security. Check your spam folder if it does not arrive.</p>
          </div>
          {resendMessage && <SuccessBanner message={resendMessage} />}
          {devUrl && (
            <InfoBanner
              icon={<ShieldCheck className="h-4 w-4" />}
              message={
                <span>
                  Development mode: email delivery is not configured, so you can{' '}
                  <a href={devUrl} className="font-semibold text-ink underline underline-offset-2">
                    verify this address directly
                  </a>
                  .
                </span>
              }
            />
          )}
          <div className="space-y-2">
            {devUrl && (
              <Button asChild size="lg" className="w-full">
                <a href={devUrl}>
                  <CheckCircle2 className="h-4 w-4" /> Verify email now
                </a>
              </Button>
            )}
            <Button type="button" variant="secondary" className="w-full" loading={resending} onClick={resend}>
              Resend verification email
            </Button>
            <Button type="button" variant="ghost" className="w-full" onClick={() => navigate('/auth/login')}>
              Back to sign in <ArrowRight className="h-4 w-4" />
            </Button>
          </div>
        </div>
      </AuthLayout>
    )
  }

  return (
    <AuthLayout
      title="Create your account"
      subtitle="Set up a private, verified household workspace in under a minute."
      footer={
        <p className="text-center text-xs text-muted">
          Already have an account?{' '}
          <Link to="/auth/login" className="font-semibold text-ink underline underline-offset-2">
            Sign in
          </Link>
        </p>
      }
    >
      <form onSubmit={handleSubmit(onSubmit)} className="space-y-4" noValidate>
        {serverError && <ErrorBanner message={serverError} />}

        <Field label="Full name" required error={errors.full_name?.message} htmlFor="register-name">
          <Input
            id="register-name"
            autoComplete="name"
            placeholder="e.g. Muhammad Sufyan"
            aria-invalid={!!errors.full_name}
            {...register('full_name')}
          />
        </Field>

        <Field
          label="Email address"
          required
          error={errors.email?.message}
          hint="We'll send a verification link to this address."
          htmlFor="register-email"
        >
          <Input
            id="register-email"
            type="email"
            autoComplete="email"
            placeholder="you@example.com"
            aria-invalid={!!errors.email}
            {...register('email')}
          />
        </Field>

        <Field label="Password" required error={errors.password?.message} htmlFor="register-password">
          <PasswordInput
            id="register-password"
            autoComplete="new-password"
            placeholder="Create a strong password"
            aria-invalid={!!errors.password}
            {...register('password')}
          />
          <PasswordStrength password={password} />
        </Field>

        <Field label="Confirm password" required error={errors.confirm_password?.message} htmlFor="register-confirm">
          <PasswordInput
            id="register-confirm"
            autoComplete="new-password"
            placeholder="Re-enter your password"
            aria-invalid={!!errors.confirm_password}
            {...register('confirm_password')}
          />
        </Field>

        <div>
          <Checkbox
            label={
              <span>
                I agree to the{' '}
                <button
                  type="button"
                  className="cursor-pointer font-semibold underline underline-offset-2"
                  onClick={(e) => {
                    e.preventDefault()
                    setTermsOpen(true)
                  }}
                >
                  Terms of Use
                </button>{' '}
                and{' '}
                <button
                  type="button"
                  className="cursor-pointer font-semibold underline underline-offset-2"
                  onClick={(e) => {
                    e.preventDefault()
                    setTermsOpen(true)
                  }}
                >
                  Privacy Policy
                </button>
                .
              </span>
            }
            {...register('accept_terms')}
          />
          {errors.accept_terms && (
            <p className="mt-1.5 text-xs font-medium text-ink" role="alert">
              {errors.accept_terms.message}
            </p>
          )}
        </div>

        <Button type="submit" size="lg" className="w-full" loading={isSubmitting}>
          {isSubmitting ? 'Creating account…' : 'Create account'}
          {!isSubmitting && <ArrowRight className="h-4 w-4" />}
        </Button>

        <p className="text-center text-[11px] leading-relaxed text-faint">
          Your household data is isolated to your account. Every action is protected by verified sessions and CSRF
          protection.
        </p>
      </form>

      <Modal
        open={termsOpen}
        onClose={() => setTermsOpen(false)}
        title="Terms of Use & Privacy Policy"
        subtitle="The short version — plain language, no surprises."
        size="md"
        footer={
          <Button
            type="button"
            onClick={() => {
              setTermsOpen(false)
            }}
          >
            Close
          </Button>
        }
      >
        <div className="space-y-4 text-sm leading-relaxed text-muted">
          <p>
            <strong className="text-ink">Your workspace is private.</strong> Income, expenses, bills, udhar records and
            reports you add are visible only to you and stored under your account.
          </p>
          <p>
            <strong className="text-ink">We keep the books accurate.</strong> HomeFlow tracks money as entered and does
            not connect to your bank. Always review your records before making financial decisions.
          </p>
          <p>
            <strong className="text-ink">Support access is consent-based.</strong> Platform administrators cannot open
            your workspace unless you explicitly grant time-limited, read-only support access from Settings, and every
            access is logged.
          </p>
          <p>
            <strong className="text-ink">Security.</strong> Passwords are stored as Argon2id hashes, sessions use
            secure cookies with CSRF protection, and repeated failed logins are rate limited. You can review sessions
            and account activity in Account &amp; Security.
          </p>
          <p>By creating an account you agree to use HomeFlow for lawful personal household record-keeping.</p>
        </div>
      </Modal>
    </AuthLayout>
  )
}
