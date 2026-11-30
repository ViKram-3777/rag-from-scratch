import { useQueryHistory } from '../../hooks/queries'
import { formatMs, MODE_LABELS, statusInfo } from '../../lib/answer'
import { formatDate } from '../../lib/format'
import { Badge, ErrorBanner, Spinner } from '../ui'

export function HistoryList({ kbId, selectedId, onSelect }: {
  kbId: number; selectedId: number | null; onSelect: (id: number) => void
}) {
  const q = useQueryHistory(kbId)
  return (
    <section aria-labelledby="history-heading" className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
      <h2 id="history-heading" className="mb-3 text-base font-semibold">History</h2>
      {q.isLoading && <div className="flex justify-center py-4"><Spinner /></div>}
      {q.isError && <ErrorBanner message={q.error.message} onRetry={() => q.refetch()} />}
      {q.data && q.data.length === 0 && <p className="text-sm text-slate-500">No questions asked yet.</p>}
      {q.data && q.data.length > 0 && (
        <ul className="max-h-[32rem] space-y-1 overflow-y-auto">
          {q.data.map((item) => {
            const s = statusInfo(item.status)
            return (
              <li key={item.id}>
                <button type="button" onClick={() => onSelect(item.id)} aria-current={selectedId === item.id || undefined}
                  className={`w-full rounded-lg px-2.5 py-2 text-left text-sm transition ${
                    selectedId === item.id ? 'bg-indigo-50 dark:bg-indigo-950/60' : 'hover:bg-slate-50 dark:hover:bg-slate-800'}`}>
                  <span className="line-clamp-2 font-medium">{item.question}</span>
                  <span className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-slate-500">
                    <Badge tone={s.tone}>{s.label}</Badge>
                    <span>{MODE_LABELS[item.mode] ?? item.mode}</span>
                    <span>· {formatMs(item.latency_ms)}</span>
                    <span>· {formatDate(item.created_at)}</span>
                  </span>
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}
