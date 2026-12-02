import { useEffect, useState, type FormEvent } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { CompareTab } from '../components/eval/CompareTab'
import { QuestionsTab } from '../components/eval/QuestionsTab'
import { RunDetail } from '../components/eval/RunDetail'
import { RunsTab } from '../components/eval/RunsTab'
import { Button, ErrorBanner, Field, inputClass, Modal, Spinner } from '../components/ui'
import { useDataset, useUpdateDataset } from '../hooks/queries'
import { ApiError } from '../services/api'
import type { EvalDataset } from '../types/api'

type Tab = 'questions' | 'runs' | 'compare'
const TABS: { id: Tab; label: string }[] = [
  { id: 'questions', label: 'Questions' }, { id: 'runs', label: 'Runs' }, { id: 'compare', label: 'Compare' },
]
const linkClass = 'text-sm text-indigo-600 hover:underline dark:text-indigo-400'

function RenameDialog({ kbId, ds, onClose }: { kbId: number; ds: EvalDataset; onClose: () => void }) {
  const update = useUpdateDataset(kbId, ds.id)
  const [name, setName] = useState(ds.name)
  const [description, setDescription] = useState(ds.description ?? '')
  const error = !name.trim() ? 'Enter a name.' : name.length > 200 ? 'At most 200 characters.' : undefined
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (error) return
    update.mutate({ name: name.trim(), description: description.trim() || null }, { onSuccess: onClose })
  }
  return (
    <Modal title="Edit dataset" onClose={onClose}>
      <form onSubmit={submit} noValidate className="space-y-4">
        <Field label="Name" htmlFor="ds-edit-name" error={error}>
          <input id="ds-edit-name" className={inputClass} value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Field label="Description (optional)" htmlFor="ds-edit-desc">
          <textarea id="ds-edit-desc" rows={2} className={inputClass} value={description} onChange={(e) => setDescription(e.target.value)} />
        </Field>
        {update.isError && <ErrorBanner message={update.error.message} />}
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" loading={update.isPending} disabled={!!error}>Save</Button>
        </div>
      </form>
    </Modal>
  )
}

const parseIds = (v: string | null) => (v ?? '').split(',').map(Number).filter((n) => Number.isInteger(n) && n > 0)

export default function DatasetPage() {
  const params = useParams()
  const kbId = Number(params.kbId)
  const datasetId = Number(params.datasetId)
  const [search, setSearch] = useSearchParams()
  const dsQ = useDataset(datasetId)
  const [renaming, setRenaming] = useState(false)
  // Pick the starting tab once and record it in the URL, so adding the first question doesn't switch tabs.
  const loadedCount = dsQ.data?.question_count
  useEffect(() => {
    if (loadedCount == null || search.get('tab')) return
    const p = new URLSearchParams(search)
    p.set('tab', loadedCount === 0 ? 'questions' : 'runs')
    setSearch(p, { replace: true })
  }, [loadedCount, search, setSearch])
  const back = <Link to={`/knowledge-bases/${kbId}/evaluation`} className={linkClass}>← Evaluation Center</Link>

  if (!Number.isFinite(datasetId) || (dsQ.error instanceof ApiError && dsQ.error.status === 404)) {
    return <div className="space-y-3"><ErrorBanner message="Dataset not found." />{back}</div>
  }
  if (dsQ.isLoading) return <div className="flex justify-center py-12"><Spinner size={28} /></div>
  if (dsQ.isError) return <div className="space-y-3">{back}<ErrorBanner message={dsQ.error.message} onRetry={() => dsQ.refetch()} /></div>
  const ds = dsQ.data!
  if (ds.kb_id !== kbId) return <div className="space-y-3"><ErrorBanner message="Dataset not found." />{back}</div>

  const tabParam = search.get('tab') as Tab | null
  const tab: Tab = tabParam && TABS.some((t) => t.id === tabParam) ? tabParam : ds.question_count === 0 ? 'questions' : 'runs'
  const runParam = Number(search.get('run'))
  const openRun = Number.isInteger(runParam) && runParam > 0 ? runParam : null
  const compareIds = parseIds(search.get('compare'))

  const go = (next: Record<string, string | null>) => {
    const p = new URLSearchParams(search)
    for (const [k, v] of Object.entries(next)) { if (v == null) p.delete(k); else p.set(k, v) }
    setSearch(p)
  }

  return (
    <div className="space-y-5">
      <div>
        {back}
        <div className="mt-1 flex flex-wrap items-center gap-3">
          <h1 className="text-2xl font-bold tracking-tight">{ds.name}</h1>
          <Button size="sm" variant="ghost" onClick={() => setRenaming(true)}>Edit</Button>
        </div>
        {ds.description && <p className="mt-1 max-w-3xl text-sm text-slate-500 dark:text-slate-400">{ds.description}</p>}
      </div>

      <div role="tablist" aria-label="Dataset sections" className="flex gap-1 border-b border-slate-200 dark:border-slate-800">
        {TABS.map((t) => (
          <button key={t.id} type="button" role="tab" id={`tab-${t.id}`} aria-selected={tab === t.id} aria-controls={`panel-${t.id}`}
            onClick={() => go({ tab: t.id, run: null })}
            className={`-mb-px border-b-2 px-3 py-2 text-sm font-medium ${tab === t.id
              ? 'border-indigo-600 text-indigo-700 dark:border-indigo-400 dark:text-indigo-300'
              : 'border-transparent text-slate-500 hover:text-slate-800 dark:hover:text-slate-200'}`}>
            {t.label}
            {t.id === 'questions' && <span className="ml-1.5 text-xs text-slate-400">{ds.question_count}</span>}
            {t.id === 'runs' && <span className="ml-1.5 text-xs text-slate-400">{ds.run_count}</span>}
          </button>
        ))}
      </div>

      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`}>
        {tab === 'questions' && <QuestionsTab kbId={kbId} datasetId={datasetId} />}
        {tab === 'runs' && (openRun != null
          ? <RunDetail kbId={kbId} datasetId={datasetId} runId={openRun} onBack={() => go({ run: null })} />
          : <RunsTab kbId={kbId} datasetId={datasetId} questionCount={ds.question_count}
              onOpenRun={(id) => go({ tab: 'runs', run: String(id) })}
              onCompare={(ids) => go({ tab: 'compare', compare: ids.join(','), run: null })} />)}
        {tab === 'compare' && (
          <CompareTab datasetId={datasetId} runIds={compareIds}
            onChange={(ids) => go({ compare: ids.length ? ids.join(',') : null })}
            onOpenRun={(id) => go({ tab: 'runs', run: String(id) })} />
        )}
      </div>

      {renaming && <RenameDialog kbId={kbId} ds={ds} onClose={() => setRenaming(false)} />}
    </div>
  )
}
