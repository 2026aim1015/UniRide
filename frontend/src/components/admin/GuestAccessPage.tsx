import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Copy, RefreshCw, Ticket } from 'lucide-react'
import {
  guestApi, formatDateTime,
  type CreatedInvitation, type Guest, type GuestInvitation,
} from '../../services/guestApi'
import { errorMessage } from '../../services/adminApi'
import './AdminPages.css'

const DURATION_PRESETS = [1, 3, 7, 14, 30]
const statusText: Record<GuestInvitation['status'], string> = {
  active: 'Active', used_up: 'Fully used', expired: 'Expired', revoked: 'Revoked',
}

export default function GuestAccessPage() {
  const [invitations, setInvitations] = useState<GuestInvitation[]>([])
  const [guests, setGuests] = useState<Guest[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busyId, setBusyId] = useState<string | null>(null)

  // create-invitation form
  const [email, setEmail] = useState('')
  const [preset, setPreset] = useState<string>('3')          // '1' | '3' | ... | 'custom'
  const [customDays, setCustomDays] = useState('10')
  const [maxUses, setMaxUses] = useState('1')
  const [validFor, setValidFor] = useState('7')
  const [note, setNote] = useState('')
  const [creating, setCreating] = useState(false)
  const [created, setCreated] = useState<CreatedInvitation | null>(null)
  const [copied, setCopied] = useState(false)

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [inv, g] = await Promise.all([guestApi.invitations(), guestApi.guests()])
      setInvitations(inv)
      setGuests(g)
    } catch (err) {
      setError(errorMessage(err, 'Could not load guest access.'))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { void load() }, [load])

  const durationDays = preset === 'custom' ? Number(customDays) : Number(preset)

  async function createInvitation(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    setError('')
    setNotice('')
    setCreated(null)
    const uses = Number(maxUses)
    const valid = Number(validFor)
    if (!Number.isInteger(durationDays) || durationDays < 1 || durationDays > 365) {
      setError('Access duration must be a whole number of days from 1 to 365.')
      return
    }
    if (!Number.isInteger(uses) || uses < 1 || uses > 500 || !Number.isInteger(valid) || valid < 1 || valid > 90) {
      setError('Maximum registrations must be 1 to 500, and the code validity 1 to 90 days.')
      return
    }
    setCreating(true)
    try {
      const result = await guestApi.createInvitation({
        email: email.trim() || null,
        duration_days: durationDays,
        max_uses: uses,
        valid_for_days: valid,
        note: note.trim() || null,
      })
      setCreated(result)
      setCopied(false)
      setEmail('')
      setNote('')
      await load()
    } catch (err) {
      setError(errorMessage(err, 'Could not create the invitation.'))
    } finally {
      setCreating(false)
    }
  }

  async function copyCode() {
    if (!created) return
    try {
      await navigator.clipboard.writeText(created.code)
      setCopied(true)
    } catch {
      setError('Could not copy automatically. Select the code and copy it by hand.')
    }
  }

  async function run(id: string, action: () => Promise<unknown>, done: string) {
    setBusyId(id)
    setError('')
    setNotice('')
    try {
      await action()
      setNotice(done)
      await load()
    } catch (err) {
      setError(errorMessage(err, 'That did not work. Please try again.'))
    } finally {
      setBusyId(null)
    }
  }

  const askDays = (text: string): number | null => {
    const raw = window.prompt(text, '7')
    if (raw === null) return null
    const days = Number(raw)
    if (!Number.isInteger(days) || days < 1 || days > 365) {
      setError('Enter a whole number of days from 1 to 365.')
      return null
    }
    return days
  }

  const activeGuests = guests.filter(g => g.status === 'active').length

  return (
    <div className="content-stack">
      <div className="adm-summary">
        <div className="adm-summary-card"><span>Active guests</span><strong>{activeGuests}</strong></div>
        <div className="adm-summary-card"><span>Expired guests</span><strong>{guests.length - activeGuests}</strong></div>
        <div className="adm-summary-card"><span>Usable invitations</span><strong>{invitations.filter(i => i.status === 'active').length}</strong></div>
      </div>

      {error && <div className="adm-msg error" role="alert" style={{ margin: 0 }}>{error}</div>}
      {notice && <div className="adm-msg ok" style={{ margin: 0 }}>{notice}</div>}

      <section className="panel">
        <div className="panel-heading">
          <div>
            <h3>Create a guest invitation</h3>
            <p>IIT Ropar emails never need one. Guests sign up with the code and get access for the number of days you choose, counted from their first sign-in.</p>
          </div>
        </div>
        <form className="adm-form" onSubmit={createInvitation} style={{ padding: 0 }}>
          <label>Guest email (optional)
            <input type="email" value={email} onChange={e => setEmail(e.target.value)} placeholder="The code is emailed to this address" />
            <span style={{ fontSize: 12, opacity: .7 }}>{email.trim() ? 'The code will be emailed to this guest and only works for this address.' : 'Leave empty for a code anyone can use; you then share it yourself.'}</span>
          </label>
          <label>Access duration
            <select value={preset} onChange={e => setPreset(e.target.value)}>
              {DURATION_PRESETS.map(d => <option key={d} value={d}>{d} day{d === 1 ? '' : 's'}</option>)}
              <option value="custom">Custom…</option>
            </select>
          </label>
          {preset === 'custom' && (
            <label>Custom duration (days)
              <input type="number" min={1} max={365} value={customDays} onChange={e => setCustomDays(e.target.value)} />
            </label>
          )}
          <label>Maximum registrations
            <input type="number" min={1} max={500} value={maxUses} onChange={e => setMaxUses(e.target.value)} disabled={email.trim() !== ''} title={email.trim() ? 'A code tied to one email is single-use' : undefined} />
          </label>
          <label>Code can be used for (days)
            <input type="number" min={1} max={90} value={validFor} onChange={e => setValidFor(e.target.value)} />
          </label>
          <label>Note (optional)
            <input value={note} onChange={e => setNote(e.target.value)} placeholder="For example: Techfest 2026 visitors" maxLength={200} />
          </label>
          <div><button className="button button-primary" type="submit" disabled={creating}><Ticket size={14} /> {creating ? (email.trim() ? 'Creating and emailing…' : 'Creating…') : (email.trim() ? 'Generate and email invitation' : 'Generate invitation')}</button></div>
        </form>

        {created && (
          <div className="adm-msg ok" style={{ margin: '16px 0 0' }}>
            <strong>Invitation created. Copy the code now: it cannot be shown again.</strong>
            {created.email && created.email_sent && (
              <div style={{ marginTop: 6 }}>✅ The code was emailed to <strong>{created.email}</strong>. Ask them to check the spam folder if it does not arrive.</div>
            )}
            {created.email && !created.email_sent && (
              // <div style={{ marginTop: 6, color: '#b42318' }}>⚠️ The code could not be emailed to {created.email}{created.email_error ? `: ${created.email_error}` : '.'} The invitation is saved, so copy the code below and send it to them yourself.</div>
            )}
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', marginTop: 8 }}>
              <code style={{ fontSize: 18, letterSpacing: 1, fontWeight: 700, userSelect: 'all' }}>{created.code}</code>
              <button className="button button-light" type="button" onClick={() => void copyCode()}><Copy size={14} /> {copied ? 'Copied' : 'Copy'}</button>
            </div>
            <div style={{ marginTop: 6 }}>
              {created.duration_days} day{created.duration_days === 1 ? '' : 's'} of access · {created.max_uses} registration{created.max_uses === 1 ? '' : 's'}
              {created.email ? ` · only for ${created.email}` : ''} · usable until {formatDateTime(created.expires_at)}
            </div>
          </div>
        )}
      </section>

      <section className="panel">
        <div className="panel-heading">
          <div><h3>Guests</h3><p>People who registered with an invitation. Access ends automatically at the expiry time.</p></div>
          <button className="button button-outline" type="button" onClick={() => void load()} disabled={loading}><RefreshCw size={14} /> Refresh</button>
        </div>
        {loading ? <p className="adm-empty">Loading…</p> : guests.length === 0 ? <p className="adm-empty">No guests yet.</p> : (
          <div className="adm-table-wrap" style={{ padding: 0 }}>
            <table className="adm-table">
              <thead><tr><th>Name</th><th>Email</th><th>Access ends</th><th>Status</th><th>Actions</th></tr></thead>
              <tbody>
                {guests.map(g => (
                  <tr key={g.id}>
                    <td>{g.full_name || '—'}</td>
                    <td>{g.email || '—'}</td>
                    <td>{formatDateTime(g.expires_at)}</td>
                    <td><span className={`status-chip ${g.status === 'active' ? 'available' : 'maintenance'}`}>{g.status === 'active' ? 'Active' : 'Expired'}</span></td>
                    <td className="adm-actions">
                      <button className="button button-light" type="button" disabled={busyId === g.id} onClick={() => {
                        const days = askDays('Extend access by how many days? (counted from the current end date, or from now if already expired)')
                        if (days) void run(g.id, () => guestApi.extendGuest(g.id, days), `Access extended by ${days} day${days === 1 ? '' : 's'}.`)
                      }}>Extend</button>
                      <button className="button button-outline" type="button" disabled={busyId === g.id || g.status === 'expired'} onClick={() => {
                        if (window.confirm(`End ${g.email || 'this guest'}'s access now?`)) void run(g.id, () => guestApi.revokeGuest(g.id), 'Guest access ended.')
                      }}>Revoke</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="panel">
        <div className="panel-heading">
          <div><h3>Invitations</h3><p>For safety only the last 4 characters of each code are kept.</p></div>
        </div>
        {loading ? <p className="adm-empty">Loading…</p> : invitations.length === 0 ? <p className="adm-empty">No invitations yet.</p> : (
          <div className="adm-table-wrap" style={{ padding: 0 }}>
            <table className="adm-table">
              <thead><tr><th>Code</th><th>For</th><th>Access</th><th>Used</th><th>Usable until</th><th>Status</th><th></th></tr></thead>
              <tbody>
                {invitations.map(i => (
                  <tr key={i.id}>
                    <td><code>…{i.code_hint}</code>{i.note ? <div style={{ fontSize: 11, opacity: .65 }}>{i.note}</div> : null}</td>
                    <td>{i.email || 'Anyone'}</td>
                    <td>{i.duration_days} day{i.duration_days === 1 ? '' : 's'}</td>
                    <td>{i.used_count} / {i.max_uses}</td>
                    <td>{formatDateTime(i.expires_at)}</td>
                    <td><span className={`status-chip ${i.status === 'active' ? 'available' : 'maintenance'}`}>{statusText[i.status]}</span></td>
                    <td>
                      <button className="button button-outline" type="button" disabled={busyId === i.id || !i.is_active} onClick={() => {
                        if (window.confirm('Revoke this invitation? Guests who already used it keep their access.')) void run(i.id, () => guestApi.revokeInvitation(i.id), 'Invitation revoked.')
                      }}>Revoke</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}
