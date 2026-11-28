import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Button, ErrorBanner, Field, inputClass } from '../components/ui'
import { isValidEmail } from '../lib/validation'
import { ApiError } from '../services/api'
import { useAuth } from '../services/auth'

export default function RegisterPage() {
  const { register } = useAuth()
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [errors, setErrors] = useState<{ email?: string; password?: string; confirm?: string }>({})
  const [serverError, setServerError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    const next: typeof errors = {}
    if (!isValidEmail(email)) next.email = 'Enter a valid email address'
    if (password.length < 10) next.password = 'Password must be at least 10 characters'
    else if (password.length > 128) next.password = 'Password must be at most 128 characters'
    if (confirm !== password) next.confirm = 'Passwords do not match'
    setErrors(next)
    setServerError(null)
    if (Object.keys(next).length > 0) return
    setSubmitting(true)
    try {
      await register(email.trim(), password)
      navigate('/knowledge-bases', { replace: true })
    } catch (err) {
      setServerError(err instanceof ApiError ? err.message : 'Something went wrong. Please try again.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center p-4">
      <form onSubmit={onSubmit} noValidate className="w-full max-w-sm space-y-4 rounded-xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-800 dark:bg-slate-900">
        <h1 className="text-xl font-bold">Create your account</h1>
        {serverError && <ErrorBanner message={serverError} />}
        <Field label="Email" htmlFor="email" error={errors.email}>
          <input id="email" type="email" autoComplete="email" className={inputClass} value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        <Field label="Password" htmlFor="password" error={errors.password} hint="At least 10 characters.">
          <input id="password" type="password" autoComplete="new-password" className={inputClass} value={password} onChange={(e) => setPassword(e.target.value)} />
        </Field>
        <Field label="Confirm password" htmlFor="confirm" error={errors.confirm}>
          <input id="confirm" type="password" autoComplete="new-password" className={inputClass} value={confirm} onChange={(e) => setConfirm(e.target.value)} />
        </Field>
        <Button type="submit" loading={submitting} className="w-full">Create account</Button>
        <p className="text-center text-sm text-slate-500">Already registered? <Link to="/login" className="text-indigo-600 hover:underline dark:text-indigo-400">Sign in</Link></p>
      </form>
    </div>
  )
}