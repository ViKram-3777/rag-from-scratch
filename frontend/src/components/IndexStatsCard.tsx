import { formatBytes } from '../lib/format'
import type { IndexStats } from '../types/api'
import { Badge } from './ui'

export function IndexStatsCard({ stats }: { stats: IndexStats }) {
  return (
    <section aria-labelledby="stats-heading" className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
      <h2 id="stats-heading" className="mb-3 text-base font-semibold">Index</h2>
      {stats.models.length === 0 ? (
        <p className="text-sm text-slate-500">No vectors yet. They appear here once documents finish embedding.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[34rem] text-left text-sm">
            <thead className="text-xs uppercase tracking-wide text-slate-500">
              <tr>{['Model', 'Dim', 'Vectors', 'Storage', 'ms / vector', 'HNSW index'].map((h) => <th key={h} scope="col" className="py-1 pr-4 font-medium">{h}</th>)}</tr>
            </thead>
            <tbody>
              {stats.models.map((m) => (
                <tr key={m.model} className="border-t border-slate-100 dark:border-slate-800">
                  <td className="py-2 pr-4 font-medium">
                    {m.model} {m.model === stats.default_model && <Badge tone="indigo">default</Badge>}
                  </td>
                  <td className="py-2 pr-4">{m.dim}</td>
                  <td className="py-2 pr-4">{m.embedded_chunks}</td>
                  <td className="py-2 pr-4">{formatBytes(m.vector_bytes)}</td>
                  <td className="py-2 pr-4">{m.ms_per_vector ?? '—'}</td>
                  <td className="py-2 pr-4" title="Shared by every knowledge base that uses this model">
                    {m.index_bytes_all_kbs != null ? formatBytes(m.index_bytes_all_kbs) : '—'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}