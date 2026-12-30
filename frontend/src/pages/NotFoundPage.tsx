import { useNavigate } from 'react-router-dom'
import { ArrowLeft, Compass, Home } from 'lucide-react'
import { Button } from '../components/ui'

export default function NotFoundPage() {
  const navigate = useNavigate()
  return (
    <div className="flex min-h-screen items-center justify-center bg-page px-5 py-12">
      <div className="hf-fade-in w-full max-w-md rounded-2xl border border-line bg-surface p-8 text-center shadow-card sm:p-10">
        <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-brand text-brand-ink">
          <Compass className="h-7 w-7" />
        </div>
        <div className="mt-5 text-[11px] font-semibold tracking-[0.16em] text-faint uppercase">Error 404</div>
        <h1 className="mt-1 text-2xl font-bold tracking-tight text-ink">Page not found</h1>
        <p className="mx-auto mt-2 max-w-sm text-sm leading-relaxed text-muted">
          The page you are looking for doesn&apos;t exist, was moved, or the link is incomplete.
        </p>
        <div className="mt-7 flex flex-col items-center justify-center gap-2.5 sm:flex-row">
          <Button className="w-full sm:w-auto" onClick={() => navigate('/dashboard')}>
            <Home className="h-4 w-4" /> Go to dashboard
          </Button>
          <Button variant="secondary" className="w-full sm:w-auto" onClick={() => navigate(-1)}>
            <ArrowLeft className="h-4 w-4" /> Go back
          </Button>
        </div>
        <p className="mt-6 text-xs text-faint">
          Looking for the admin panel?{' '}
          <button
            type="button"
            onClick={() => navigate('/admin/login')}
            className="cursor-pointer font-semibold text-ink underline underline-offset-2 hover:opacity-70"
          >
            Super Admin sign in
          </button>
        </p>
      </div>
    </div>
  )
}
