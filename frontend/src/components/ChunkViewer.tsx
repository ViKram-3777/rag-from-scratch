import { useState } from 'react'
import { useChunks } from '../hooks/queries'
import type { DocumentItem } from '../types/api'
import { Badge, Button, ErrorBanner, Modal, Spinner } from './ui'

const PAGE = 20

export function ChunkViewer({ doc, onClose }: { doc: DocumentItem; onClose: () => void }) {
  const [offset, setOffset] = useState(0)
  const q = useChunks(doc.id, offset, PAGE)
  const total = doc.stats?.chunk_count
  const chunks = q.data ?? []
  const hasNext = total !== undefined ? offset + PAGE < total : chunks.length === PAGE

  return (
    <Modal title={`Chunks · ${doc.filename}`} onClose={onClose} wide>
      {q.isLoading && <div className="flex justify-center py-8"><Spinner /></div>}
      {q.isError && <ErrorBanner message={q.error.message} onRetry={() => q.refetch()} />}
      {q.data && chunks.length === 0 && <p className="py-6 text-center text-sm text-slate-500">This document has no chunks.</p>}
      <ol className="space-y-3">
        {chunks.map((c) => (
          <li key={c.id} className="rounded-lg border border-slate-200 p-3 dark:border-slate-800">
            <div className="mb-2 flex flex-wrap items-center gap-2 text-xs text-slate-500">
              <span className="font-medium text-slate-700 dark:text-slate-300">#{c.chunk_index}</span>
              <Badge tone={c.level === 'parent' ? 'indigo' : c.level === 'child' ? 'blue' : 'gray'}>{c.level}</Badge>
              <span>chars {c.start_char}–{c.end_char}</span>
              <span>({c.content.length} long)</span>
            </div>
            <p className="whitespace-pre-wrap break-words text-sm">{c.content}</p>
          </li>
        ))}
      </ol>
      <div className="mt-4 flex items-center justify-between text-sm text-slate-500">
        <span>{total !== undefined ? `${offset + 1}–${Math.min(offset + PAGE, total)} of ${total}` : `From #${offset}`}</span>
        <div className="flex gap-2">
          <Button size="sm" variant="secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Previous</Button>
          <Button size="sm" variant="secondary" disabled={!hasNext} onClick={() => setOffset(offset + PAGE)}>Next</Button>
        </div>
      </div>
    </Modal>
  )
}