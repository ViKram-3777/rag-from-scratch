import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { Badge, Button, ConfirmDialog, EmptyState, ErrorBanner, Field, inputClass, Modal, Spinner } from '../components/ui'
import { useCreateDataset, useDatasets, useDeleteDataset, useKb } from '../hooks/queries'
import { formatDate } from '../lib/format'
import { ApiError } from '../services/api'
import type { EvalDataset } from '../types/api'

const linkClass = 'text-sm text-indigo-600 hover:underline dark:text-indigo-400'

function NewDatasetDialog({ kbId, onClose }: { kbId: number; onClose: () => void }) {
  const create = useCreateDataset(kbId)
  const navigate = useNavigate()
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [touched, setTouched] = useState(false)
  const error = touched && !name.trim() ? 'Enter a name.' : name.length > 200 ? 'At most 200 characters.' : undefined
  const submit = (e: FormEvent) => {
    e.preventDefault()
    setTouched(true)
    if (!name.trim() || name.length > 200) return
    create.mutate({ name: name.trim(), description: description.trim() || null }, {
      onSuccess: (ds) => navigate(`/knowledge-bases/${kbId}/evaluation/${ds.id}`),
    })
  }
  return (
    <Modal title="New evaluation dataset" onClose={onClose}>
      <form onSubmit={submit} noValidate className="space-y-4">
        <Field label="Name" htmlFor="ds-name" error={error}>
          <input id="ds-name" className={inputClass} value={name} autoFocus onChange={(e) => setName(e.target.value)} />
        </Field>
        <Field label="Description (optional)" htmlFor="ds-desc">
          <textarea id="ds-desc" rows={2} className={inputClass} value={description} onChange={(e) => setDescription(e.target.value)} />
        </Field>
        {create.isError && <ErrorBanner message={create.error.message} />}
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" loading={create.isPending}>Create</Button>
        </div>
      </form>
    </Modal>
  )
}

export default function EvaluationPage() {
  const kbId = Number(useParams().kbId)
  const kbQ = useKb(kbId)
  const dsQ = useDatasets(kbId)
  const del = useDeleteDataset(kbId)
  const [creating, setCreating] = useState(false)
  const [deleting, setDeleting] = useState<EvalDataset | null>(null)

  if (!Number.isFinite(kbId) || (kbQ.error instanceof ApiError && kbQ.error.status === 404)) {
    return (
      <div className="space-y-3">
        <ErrorBanner message="Knowledge base not found." />
        <Link to="/knowledge-bases" className={linkClass}>← Back to knowledge bases</Link>
      </div>
    )
  }
  if (kbQ.isLoading) return <div className="flex justify-center py-12"><Spinner size={28} /></div>
  if (kbQ.isError) return <ErrorBanner message={kbQ.error.message} onRetry={() => kbQ.refetch()} />
  const kb = kbQ.data!

  return (
    <div className="space-y-6">
      <div>
        <Link to={`/knowledge-bases/${kbId}`} className={linkClass}>← {kb.name}</Link>
        <div className="mt-1 flex flex-wrap items-center gap-3">
          <h1 className="text-2xl font-bold tracking-tight">Evaluation Center</h1>
          <Button className="ml-auto" onClick={() => setCreating(true)}>New dataset</Button>
        </div>
        <p className="mt-1 max-w-3xl text-sm text-slate-500 dark:text-slate-400">
          A dataset is a list of test questions, each labelled with the documents that answer it. Run it with different
          pipeline settings to measure retrieval (hit rate, MRR, nDCG) and, optionally, answer quality (LLM-judged), then compare.
        </p>
      </div>

      {dsQ.isLoading && <div className="flex justify-center py-8"><Spinner /></div>}
      {dsQ.isError && <ErrorBanner message={dsQ.error.message} onRetry={() => dsQ.refetch()} />}
      {dsQ.data && dsQ.data.length === 0 && (
        <EmptyState title="No datasets yet" description="Create one, add a few questions you know the answers to, and run it."
          action={<Button onClick={() => setCreating(true)}>New dataset</Button>} />
      )}
      {dsQ.data && dsQ.data.length > 0 && (
        <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {dsQ.data.map((ds) => (
            <li key={ds.id} className="flex flex-col rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
              <Link to={`/knowledge-bases/${kbId}/evaluation/${ds.id}`} className="font-semibold hover:text-indigo-600 dark:hover:text-indigo-400">{ds.name}</Link>
              {ds.description && <p className="mt-1 line-clamp-2 text-sm text-slate-500 dark:text-slate-400">{ds.description}</p>}
              <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                <Badge>{ds.question_count} question{ds.question_count === 1 ? '' : 's'}</Badge>
                <Badge>{ds.run_count} run{ds.run_count === 1 ? '' : 's'}</Badge>
                <span>{formatDate(ds.created_at)}</span>
                <button type="button" onClick={() => setDeleting(ds)} aria-label={`Delete ${ds.name}`}
                  className="ml-auto rounded px-1.5 py-0.5 text-slate-400 hover:bg-red-50 hover:text-red-600 dark:hover:bg-red-950">Delete</button>
              </div>
            </li>
          ))}
        </ul>
      )}

      {creating && <NewDatasetDialog kbId={kbId} onClose={() => setCreating(false)} />}
      {deleting && (
        <ConfirmDialog title="Delete dataset?" confirmLabel="Delete" busy={del.isPending}
          error={del.isError ? del.error.message : null}
          message={`“${deleting.name}”, its questions and all its runs will be permanently deleted.`}
          onCancel={() => { setDeleting(null); del.reset() }}
          onConfirm={() => del.mutate(deleting.id, { onSuccess: () => setDeleting(null) })} />
      )}
    </div>
  )
}
