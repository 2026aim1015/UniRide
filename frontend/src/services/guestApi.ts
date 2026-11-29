import { supabase } from '../lib/supabase'
import { ApiError } from './api'
import type { UserProfile } from '../types'

const API_BASE = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api/v1'

export type InvitationStatus = 'active' | 'used_up' | 'expired' | 'revoked'
export type GuestInvitation = {
  id: string
  code_hint: string
  email: string | null
  duration_days: number
  max_uses: number
  used_count: number
  expires_at: string
  is_active: boolean
  note: string | null
  created_at: string
  status: InvitationStatus
}
/** Returned once, when an invitation is created. The plain code cannot be shown again. */
export type CreatedInvitation = GuestInvitation & {
  code: string
  /** true when the server emailed the code to the guest's address */
  email_sent: boolean
  /** why the email was not sent (only when an email address was given) */
  email_error: string | null
}
export type Guest = {
  id: string
  full_name: string | null
  email: string | null
  account_status: string
  created_at: string
  expires_at: string | null
  status: 'active' | 'expired'
}
export type NewInvitation = {
  email?: string | null
  duration_days: number
  max_uses: number
  valid_for_days: number
  note?: string | null
}

async function send<T>(path: string, init: RequestInit = {}, withToken = true): Promise<T> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }
  if (withToken) {
    const { data, error } = await supabase.auth.getSession()
    if (error) throw new Error(`Could not read login session: ${error.message}`)
    const token = data.session?.access_token
    if (!token) throw new Error('Your session has expired. Please sign in again.')
    headers.Authorization = `Bearer ${token}`
  }
  let response: Response
  try {
    response = await fetch(`${API_BASE}${path}`, { ...init, headers: { ...headers, ...(init.headers || {}) } })
  } catch {
    throw new Error('Cannot reach the server. Check your internet connection.')
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    let detail = ''
    if (body && typeof body.detail === 'string') detail = body.detail
    else if (body && Array.isArray(body.detail) && body.detail[0]?.msg) detail = String(body.detail[0].msg)
    throw new ApiError(detail || `Request failed (${response.status}). Please try again.`, response.status)
  }
  return response.json() as Promise<T>
}

export const guestApi = {
  /** Public: used on the signup page before the account is created. Throws with a friendly message if the code is wrong. */
  checkCode: (email: string, code: string) =>
    send<{ valid: boolean; duration_days: number | null }>(
      '/guest-access/validate', { method: 'POST', body: JSON.stringify({ email, code }) }, false),
  /** Signed-in user without access (or with expired guest access) enters a code. */
  redeemCode: (code: string) =>
    send<UserProfile>('/guest-access/redeem', { method: 'POST', body: JSON.stringify({ code }) }),

  // ----- admin -----
  invitations: () => send<GuestInvitation[]>('/guest-access/invitations'),
  createInvitation: (body: NewInvitation) =>
    send<CreatedInvitation>('/guest-access/invitations', { method: 'POST', body: JSON.stringify(body) }),
  revokeInvitation: (id: string) =>
    send<GuestInvitation>(`/guest-access/invitations/${encodeURIComponent(id)}/revoke`, { method: 'POST' }),
  guests: () => send<Guest[]>('/guest-access/guests'),
  extendGuest: (id: string, days: number) =>
    send<Guest>(`/guest-access/guests/${encodeURIComponent(id)}/extend`, { method: 'POST', body: JSON.stringify({ days }) }),
  revokeGuest: (id: string) =>
    send<Guest>(`/guest-access/guests/${encodeURIComponent(id)}/revoke`, { method: 'POST' }),
}

export const formatDateTime = (value: string | null) =>
  value
    ? new Date(value).toLocaleString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })
    : '—'
