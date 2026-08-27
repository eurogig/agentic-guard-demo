import { useState } from 'react'
import { ApiError, api } from '../../services/api'

export default function ChangePasswordForm() {
  const [open, setOpen] = useState(false)
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState(false)
  const [submitting, setSubmitting] = useState(false)

  function reset() {
    setCurrent('')
    setNext('')
    setConfirm('')
    setError(null)
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setError(null)
    setSuccess(false)
    if (next !== confirm) {
      setError('New password entries do not match')
      return
    }
    if (next.length < 12) {
      setError('New password must be at least 12 characters')
      return
    }
    setSubmitting(true)
    try {
      await api.changePassword(current, next)
      setSuccess(true)
      reset()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Failed to change password')
    } finally {
      setSubmitting(false)
    }
  }

  if (!open) {
    return (
      <button onClick={() => setOpen(true)} className="mt-2 text-xs text-slate-500 hover:text-slate-800">
        Change password
      </button>
    )
  }

  return (
    <form onSubmit={submit} className="mt-2 space-y-2">
      <input
        type="password"
        value={current}
        onChange={(e) => setCurrent(e.target.value)}
        placeholder="Current password"
        autoComplete="current-password"
        className="w-full rounded-md border border-slate-300 px-2 py-1 text-xs"
      />
      <input
        type="password"
        value={next}
        onChange={(e) => setNext(e.target.value)}
        placeholder="New password (min 12 chars)"
        autoComplete="new-password"
        className="w-full rounded-md border border-slate-300 px-2 py-1 text-xs"
      />
      <input
        type="password"
        value={confirm}
        onChange={(e) => setConfirm(e.target.value)}
        placeholder="Confirm new password"
        autoComplete="new-password"
        className="w-full rounded-md border border-slate-300 px-2 py-1 text-xs"
      />
      {error && <p className="text-xs text-red-600">{error}</p>}
      {success && <p className="text-xs text-emerald-600">Password changed</p>}
      <div className="flex gap-2">
        <button
          type="submit"
          disabled={submitting}
          className="btn-primary rounded-md px-3 py-1 text-xs text-white disabled:opacity-50"
        >
          Save
        </button>
        <button
          type="button"
          onClick={() => {
            setOpen(false)
            reset()
          }}
          className="rounded-md border border-slate-300 px-3 py-1 text-xs"
        >
          Cancel
        </button>
      </div>
    </form>
  )
}
