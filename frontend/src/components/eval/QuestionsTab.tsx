import { useState, type FormEvent } from 'react'
import { useDeleteQuestion, useDocuments, useImportQuestions, useQuestions, useSaveQuestion } from '../../hooks/queries'
import { IMPORT_EXAMPLE, parseImport } from '../../lib/evaluation'
import type { EvalQuestion } from '../../types/api'
import { Badge, Button, ConfirmDialog, EmptyState, ErrorBanner, Field, inputClass, Modal, Spinner } from '../ui'

function QuestionDialog({ kbId, datasetId, editing, onClose }: {
  kbId: number; datasetId: number; editing: EvalQuestion | null; onClose: () => void
}) {
  const docsQ = useDocuments(kbId)
  const save = useSaveQuestion(kbId, datasetId)
  const [question, setQuestion] = useState(editing?.question ?? '')
  const [expected, setExpected] = useState(editing?.expected_answer ?? '')
  const [selected, setSelected] = useState<Set<number>>(
    new Set((editing?.relevant_documents ?? []).filter((d) => !d.missing).map((d) => d.id)))
  const [filter, setFilter] = useState('')
  const [touched, setTouched] = useState(false)
  const docs = (docsQ.data ?? []).filter((d) => d.filename.toLowerCase().includes(filter.trim().toLowerCase()))
  const qError = touched && !question.trim() ? 'Enter a question.' : question.length > 2000 ? 'At most 2000 characters.' : undefined

  const toggle = (id: number) => setSelected((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    setTouched(true)
    if (!question.trim() || question.length > 2000) return
    save.mutate({ id: editing?.id, body: { question: question.trim(), expected_answer: expected.trim() || null, relevant_document_ids: [...selected] } },
      { onSuccess: onClose })
  }

  return (
    <Modal title={editing ? 'Edit question' : 'Add question'} onClose={onClose} wide>
      <form onSubmit={submit} noValidate className="space-y-4">
        <Field label="Question" htmlFor="q-text" error={qError}>
          <textarea id="q-text" rows={2} className={inputClass} value={question} autoFocus onChange={(e) => setQuestion(e.target.value)} />
        </Field>
        <fieldset>
          <legend className="mb-1 text-sm font-medium">Relevant documents</legend>
          <p className="mb-2 text-xs text-slate-500 dark:text-slate-400">
            Tick the documents that contain the answer. Retrieval metrics need at least one; without any, the question is only used for answer metrics.
          </p>
          <input aria-label="Filter documents" placeholder="Filter by file name…" className={`${inputClass} mb-2`}
            value={filter} onChange={(e) => setFilter(e.target.value)} />
          {docsQ.isLoading && <Spinner />}
          {docsQ.isError && <ErrorBanner message={docsQ.error.message} />}
          {docsQ.data && docsQ.data.length === 0 && <p className="text-sm text-slate-500">This knowledge base has no documents yet.</p>}
          <ul className="max-h-56 space-y-1 overflow-y-auto rounded-lg border border-slate-200 p-2 dark:border-slate-700">
            {docs.map((d) => (
              <li key={d.id}>
                <label className="flex cursor-pointer items-center gap-2 rounded px-1.5 py-1 text-sm hover:bg-slate-50 dark:hover:bg-slate-800">
                  <input type="checkbox" checked={selected.has(d.id)} onChange={() => toggle(d.id)}
                    className="h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500" />
                  <span className="truncate">{d.filename}</span>
                  {d.status !== 'ready' && <Badge tone="amber">{d.status}</Badge>}
                </label>
              </li>
            ))}
            {docsQ.data && docsQ.data.length > 0 && docs.length === 0 && <li className="px-1.5 py-1 text-sm text-slate-500">No matching documents.</li>}
          </ul>
          <p className="mt-1 text-xs text-slate-500">{selected.size} selected</p>
        </fieldset>
        <Field label="Expected answer (optional)" htmlFor="q-expected" hint="Shown next to generated answers for reference. It is not scored.">
          <textarea id="q-expected" rows={2} className={inputClass} value={expected} onChange={(e) => setExpected(e.target.value)} />
        </Field>
        {save.isError && <ErrorBanner message={save.error.message} />}
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" loading={save.isPending}>{editing ? 'Save' : 'Add question'}</Button>
        </div>
      </form>
    </Modal>
  )
}

function ImportDialog({ kbId, datasetId, onClose }: { kbId: number; datasetId: number; onClose: () => void }) {
  const imp = useImportQuestions(kbId, datasetId)
  const [text, setText] = useState('')
  const [error, setError] = useState<string | null>(null)
  const submit = (e: FormEvent) => {
    e.preventDefault()
    const parsed = parseImport(text)
    if ('error' in parsed) { setError(parsed.error); return }
    setError(null)
    imp.mutate(parsed.questions, { onSuccess: onClose })
  }
  return (
    <Modal title="Import questions" onClose={onClose} wide>
      <form onSubmit={submit} noValidate className="space-y-3">
        <p className="text-sm text-slate-600 dark:text-slate-300">
          Paste a JSON array. Label documents by <code>relevant_filenames</code> (case-insensitive) or <code>relevant_document_ids</code>.
          If any question is invalid, nothing is imported.
        </p>
        <pre className="overflow-x-auto rounded-lg bg-slate-50 p-3 text-xs dark:bg-slate-800/60">{IMPORT_EXAMPLE}</pre>
        <Field label="JSON" htmlFor="import-json">
          <textarea id="import-json" rows={8} className={`${inputClass} font-mono text-xs`} value={text} onChange={(e) => setText(e.target.value)} />
        </Field>
        {error && <ErrorBanner message={error} />}
        {imp.isError && <ErrorBanner message={imp.error.message} />}
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" loading={imp.isPending} disabled={!text.trim()}>Import</Button>
        </div>
      </form>
    </Modal>
  )
}

export function QuestionsTab({ kbId, datasetId }: { kbId: number; datasetId: number }) {
  const qQ = useQuestions(datasetId)
  const del = useDeleteQuestion(kbId, datasetId)
  const [editing, setEditing] = useState<EvalQuestion | 'new' | null>(null)
  const [importing, setImporting] = useState(false)
  const [deleting, setDeleting] = useState<EvalQuestion | null>(null)
  const questions = qQ.data ?? []
  const unlabelled = questions.filter((q) => q.relevant_documents.length === 0).length
  const missing = questions.filter((q) => q.relevant_documents.some((d) => d.missing)).length

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <Button onClick={() => setEditing('new')}>Add question</Button>
        <Button variant="secondary" onClick={() => setImporting(true)}>Import JSON</Button>
        <span className="ml-auto text-sm text-slate-500">{questions.length} question{questions.length === 1 ? '' : 's'}</span>
      </div>
      {unlabelled > 0 && <p className="text-sm text-amber-700 dark:text-amber-300">{unlabelled} question(s) have no relevant documents, so they get no retrieval metrics.</p>}
      {missing > 0 && <p className="text-sm text-amber-700 dark:text-amber-300">{missing} question(s) point at documents that were deleted. Edit them to fix the labels.</p>}

      {qQ.isLoading && <div className="flex justify-center py-8"><Spinner /></div>}
      {qQ.isError && <ErrorBanner message={qQ.error.message} onRetry={() => qQ.refetch()} />}
      {qQ.data && questions.length === 0 && (
        <EmptyState title="No questions yet" description="Add questions you know the answers to, and tick the documents that contain each answer." />
      )}
      {questions.length > 0 && (
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 text-xs uppercase text-slate-500 dark:border-slate-800">
              <tr><th className="px-3 py-2">#</th><th className="px-3 py-2">Question</th><th className="px-3 py-2">Relevant documents</th><th className="px-3 py-2"><span className="sr-only">Actions</span></th></tr>
            </thead>
            <tbody>
              {questions.map((q, i) => (
                <tr key={q.id} className="border-t border-slate-100 align-top dark:border-slate-800">
                  <td className="px-3 py-2 tabular-nums text-slate-500">{i + 1}</td>
                  <td className="px-3 py-2">
                    <p className="font-medium">{q.question}</p>
                    {q.expected_answer && <p className="mt-0.5 text-xs text-slate-500">Expected: {q.expected_answer}</p>}
                  </td>
                  <td className="px-3 py-2">
                    <div className="flex flex-wrap gap-1">
                      {q.relevant_documents.length === 0 && <span className="text-xs text-slate-400">none</span>}
                      {q.relevant_documents.map((d) => d.missing
                        ? <Badge key={d.id} tone="red">deleted #{d.id}</Badge>
                        : <Badge key={d.id}>{d.filename}</Badge>)}
                    </div>
                  </td>
                  <td className="whitespace-nowrap px-3 py-2 text-right">
                    <Button size="sm" variant="ghost" onClick={() => setEditing(q)} aria-label={`Edit question ${i + 1}`}>Edit</Button>
                    <Button size="sm" variant="ghost" onClick={() => setDeleting(q)} aria-label={`Delete question ${i + 1}`}>Delete</Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {editing && <QuestionDialog kbId={kbId} datasetId={datasetId} editing={editing === 'new' ? null : editing} onClose={() => setEditing(null)} />}
      {importing && <ImportDialog kbId={kbId} datasetId={datasetId} onClose={() => setImporting(false)} />}
      {deleting && (
        <ConfirmDialog title="Delete question?" confirmLabel="Delete" busy={del.isPending}
          error={del.isError ? del.error.message : null}
          message="Past runs keep their copy of this question; it won't be included in new runs."
          onCancel={() => { setDeleting(null); del.reset() }}
          onConfirm={() => del.mutate(deleting.id, { onSuccess: () => setDeleting(null) })} />
      )}
    </div>
  )
}
