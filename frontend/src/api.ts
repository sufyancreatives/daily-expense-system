/* ------------------------------------------------------------------ */
/*  HomeFlow API client                                               */
/*                                                                    */
/*  Auth is cookie-based (HttpOnly session + readable CSRF cookie).   */
/*  All calls go through the Vite dev proxy (/api -> backend) so the  */
/*  browser treats the backend as same-origin and cookie/CSRF work    */
/*  without custom headers on the page origin.                        */
/* ------------------------------------------------------------------ */

// Empty -> same-origin (/api/v1/...): Vite proxies /api to the backend in dev and
// a reverse proxy serves the API under /api in production.
const API_ORIGIN = (import.meta.env.VITE_API_BASE || '').replace(/\/+$/, '')
export const API_BASE = `${API_ORIGIN}/api/v1`

const USER_CSRF_COOKIE = 'hf_csrf'
const ADMIN_CSRF_COOKIE = 'hf_admin_csrf'

export class ApiError extends Error {
  status: number
  admin?: boolean
  constructor(status: number, message: string, admin?: boolean) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.admin = admin
  }
}

function getCookie(name: string): string | null {
  const escaped = name.replace(/([\.$?*|{}\(\)\[\]\\\/\+^])/g, '\\$1')
  const match = document.cookie.match(new RegExp('(?:^|; )' + escaped + '=([^;]*)'))
  return match ? decodeURIComponent(match[1]) : null
}

function defaultHeaders(admin: boolean, method: string): Record<string, string> {
  const h: Record<string, string> = {}
  const unsafe = method !== 'GET' && method !== 'HEAD' && method !== 'OPTIONS'
  if (unsafe) {
    const token = getCookie(admin ? ADMIN_CSRF_COOKIE : USER_CSRF_COOKIE)
    if (token) h['X-CSRF-Token'] = token
  }
  return h
}

interface ApiOptions extends Omit<RequestInit, 'body'> {
  /** Admin endpoints (hf_admin_* cookies). */
  admin?: boolean
  body?: unknown
}

async function parseError(res: Response): Promise<string> {
  try {
    const data = await res.json()
    if (typeof data?.detail === 'string') return data.detail
    if (Array.isArray(data?.detail)) {
      return data.detail.map((e: { msg?: string }) => e.msg || 'Invalid value').join('; ')
    }
    if (data?.message) return String(data.message)
  } catch {
    /* ignore */
  }
  if (res.status === 500) return 'Server error. Please try again.'
  if (res.status === 403) return 'You are not allowed to do this.'
  if (res.status === 404) return 'Not found.'
  if (res.status === 429) return 'Too many requests. Please wait and try again.'
  return `Request failed (HTTP ${res.status})`
}

export async function api<T>(path: string, options: ApiOptions = {}): Promise<T> {
  const { admin = false, headers, ...rest } = options
  const method = (rest.method || 'GET').toUpperCase()

  const allHeaders: Record<string, string> = {}
  if (rest.body && !(rest.body instanceof FormData)) {
    allHeaders['Content-Type'] = 'application/json'
  }
  Object.assign(allHeaders, defaultHeaders(admin, method), headers || {})

  const fetchBody =
    rest.body instanceof FormData
      ? rest.body
      : rest.body !== undefined
        ? JSON.stringify(rest.body)
        : undefined

  let res: Response
  try {
    res = await fetch(`${API_BASE}${path}`, {
      method,
      credentials: 'include',
      headers: allHeaders,
      body: fetchBody,
      signal: rest.signal,
    })
  } catch (err) {
    if ((err as Error)?.name === 'AbortError') throw err
    throw new ApiError(0, `Cannot reach the HomeFlow server. Is the backend running?`, admin)
  }

  if (res.status === 401) {
    window.dispatchEvent(
      new CustomEvent('homeflow:unauthorized', { detail: { admin } }),
    )
    throw new ApiError(401, 'Not authenticated. Please sign in again.', admin)
  }

  if (!res.ok) {
    throw new ApiError(res.status, await parseError(res), admin)
  }

  if (res.status === 204) return undefined as T
  const contentType = res.headers.get('content-type') || ''
  if (contentType.includes('application/json')) return (await res.json()) as T
  if (contentType.includes('text/csv')) return (await res.text()) as unknown as T
  return (await res.blob()) as unknown as T
}

export async function apiDownload(path: string, admin = false): Promise<{ blob: Blob; filename: string }> {
  let res: Response
  try {
    res = await fetch(`${API_BASE}${path}`, {
      method: 'GET',
      credentials: 'include',
      headers: defaultHeaders(admin, 'GET'),
    })
  } catch {
    throw new ApiError(0, `Cannot reach the HomeFlow server. Is the backend running?`, admin)
  }
  if (res.status === 401) {
    window.dispatchEvent(new CustomEvent('homeflow:unauthorized', { detail: { admin } }))
    throw new ApiError(401, 'Not authenticated. Please sign in again.', admin)
  }
  if (!res.ok) throw new ApiError(res.status, await parseError(res), admin)

  const disposition = res.headers.get('content-disposition') || ''
  const match = /filename="?([^";]+)"?/i.exec(disposition)
  const filename = match?.[1] || 'download'
  return { blob: await res.blob(), filename }
}

export function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1500)
}

export function money(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === '') return 'Rs. 0.00'
  const n = Number(value)
  if (!Number.isFinite(n)) return 'Rs. 0.00'
  return 'Rs. ' + n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}
