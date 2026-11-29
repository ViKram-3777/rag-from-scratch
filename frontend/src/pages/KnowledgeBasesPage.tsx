import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Badge, Button, ConfirmDialog, EmptyState, ErrorBanner, Field, inputClass, Spinner } from '../components/ui'
import { useCreateKb, useDeleteKb, useKbs, useModels } from '../hooks/queries'
import { formatDate } from '../lib/format'
import type { KnowledgeBase } from '../types/api'

export default function KnowledgeBasesPage() {
  const navigate = useNavigate()
  const kbsQ = useKbs()
  const modelsQ = useModels()
  const create = useCreateKb()
  const del = useDeleteKb()
  const [showForm, setShowForm] = useState(false)
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [model, setModel] = useState('')
  const [errors, setErrors] = useState<{ name?: string; description?: string }>({})
  const [toDelete, setToDelete] = useState<KnowledgeBase | null>(null)

  const chosen = modelsQ.data?.find((m) => m.name === model)

  function onSubmit(e: FormEvent) {
    e.preventDefault()
    const next: typeof errors = {}
    const trimmed = name.trim()
    if (!trimmed) next.name = 'Name is required'
    else if (trimmed.length > 120) next.name = 'Name must be at most 120 characters'
    if (description.length > 2000) next.description = 'Description must be at most 2000 characters'
    setErrors(next)
    if (Object.keys(next).length > 0) return
    create.mutate(
      { name: trimmed, description: description.trim() || null, embedding_model: model || undefined },
      { onSuccess: (kb) => navigate(`/knowledge-bases/${kb.id}`) },
    )
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Knowledge bases</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">Each knowledge base has its own documents, chunks and vectors.</p>
        </div>
        <Button onClick={() => setShowForm((v) => !v)}>{showForm ? 'Close' : 'New knowledge base'}</Button>
      </div>

      {showForm && (
        <form onSubmit={onSubmit} noValidate className="max-w-xl space-y-4 rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          {create.isError && <ErrorBanner message={create.error.message} />}
          <Field label="Name" htmlFor="kb-name" error={errors.name}>
            <input id="kb-name" className={inputClass} value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <Field label="Description (optional)" htmlFor="kb-desc" error={errors.description}>
            <textarea id="kb-desc" rows={2} className={inputClass} value={description} onChange={(e) => setDescription(e.target.value)} />
          </Field>
          <Field label="Embedding model" htmlFor="kb-model"
            hint={chosen ? `${chosen.description} (${chosen.dim} dimensions${chosen.provider !== 'hashing' ? ', downloaded on first use' : ''})` : 'The server default is used unless you choose one. It cannot be changed later, but you can index another model from the API.'}>
            <select id="kb-model" className={inputClass} value={model} onChange={(e) => setModel(e.target.value)}>
              <option value="">Server default</option>
              {modelsQ.data?.map((m) => <option key={m.name} value={m.name}>{m.name}</option>)}
            </select>
          </Field>
          <Button type="submit" loading={create.isPending}>Create</Button>
        </form>
      )}

      {kbsQ.isLoading && <div className="flex justify-center py-12"><Spinner size={28} /></div>}
      {kbsQ.isError && <ErrorBanner message={kbsQ.error.message} onRetry={() => kbsQ.refetch()} />}
      {kbsQ.data && kbsQ.data.length === 0 && (
        <EmptyState title="No knowledge bases yet" description="Create one to upload documents and make them searchable."
          action={!showForm && <Button onClick={() => setShowForm(true)}>New knowledge base</Button>} />
      )}
      {kbsQ.data && kbsQ.data.length > 0 && (
        <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {kbsQ.data.map((kb) => (
            <li key={kb.id} className="flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
              <div>
                <Link to={`/knowledge-bases/${kb.id}`} className="text-base font-semibold text-indigo-700 hover:underline dark:text-indigo-300">{kb.name}</Link>
                {kb.description && <p className="mt-1 line-clamp-2 text-sm text-slate-500 dark:text-slate-400">{kb.description}</p>}
              </div>
              <div className="mt-4 flex items-center justify-between gap-2">
                <div className="space-y-1">
                  <Badge tone="indigo">{kb.embedding_model}</Badge>
                  <div className="text-xs text-slate-500">{formatDate(kb.created_at)}</div>
                </div>
                <Button size="sm" variant="ghost" aria-label={`Delete ${kb.name}`} onClick={() => setToDelete(kb)}>Delete</Button>
              </div>
            </li>
          ))}
        </ul>
      )}

      {toDelete && (
        <ConfirmDialog title="Delete knowledge base?" confirmLabel="Delete" busy={del.isPending}
          error={del.isError ? del.error.message : null}
          message={`“${toDelete.name}” and all of its documents, chunks, vectors and query history will be permanently deleted.`}
          onCancel={() => { setToDelete(null); del.reset() }}
          onConfirm={() => del.mutate(toDelete.id, { onSuccess: () => setToDelete(null) })} />
      )}
    </div>
  )
}