import { useState, type FormEvent } from 'react'
import { ArrowRight, Ticket } from 'lucide-react'
import { guestApi } from '../services/guestApi'
import type { UserProfile } from '../types'
import './AuthPage.css'

interface Props {
  /** The reason sent by the server, for example "Your guest access has expired...". */
  message: string
  onRedeemed: (profile: UserProfile) => void
  onSignOut: () => void
}

/** Shown to a signed-in person the server refuses (403): guest access expired, no invitation yet, or suspended. */
export default function AccessEndedPage({ message, onRedeemed, onSignOut }: Props) {
  const [code, setCode] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const suspended = /suspended/i.test(message) // a new code cannot fix a suspension

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    setLoading(true)
    setError('')
    try {
      onRedeemed(await guestApi.redeemCode(code.trim()))
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Could not use this code. Please try again.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <main className="auth-page">
      <section className="auth-form-side" style={{ gridColumn: '1 / -1' }}>
        <div className="auth-form-wrap">
          <div className="auth-heading">
            <span className="auth-eyebrow">{suspended ? 'ACCOUNT SUSPENDED' : 'ACCESS NEEDED'}</span>
            <h2>{suspended ? 'Your account is suspended.' : 'You can’t use UniRide right now.'}</h2>
            <p>{message}</p>
          </div>

          {!suspended && (
            <form className="auth-form" onSubmit={handleSubmit}>
              <label>
                Have a new invitation code?
                <span className="auth-input">
                  <Ticket size={18} />
                  <input
                    value={code}
                    onChange={e => setCode(e.target.value)}
                    placeholder="GUEST-XXXX-XXXX-XXXX"
                    autoComplete="off"
                    autoCapitalize="characters"
                    spellCheck={false}
                    required
                    maxLength={40}
                  />
                </span>
              </label>
              {error && <p className="auth-message error">{error}</p>}
              <button className="auth-submit" type="submit" disabled={loading || !code.trim()}>
                {loading ? 'Please wait...' : 'Activate access'}
                {!loading && <ArrowRight size={18} />}
              </button>
            </form>
          )}

          <button type="button" className="auth-link" onClick={onSignOut} style={{ marginTop: 16 }}>
            Sign out
          </button>
        </div>
      </section>
    </main>
  )
}
