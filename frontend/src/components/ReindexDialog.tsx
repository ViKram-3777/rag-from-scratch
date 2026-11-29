import { useState } from 'react'
import { useReindexDocument } from '../hooks/queries'
import { validateChunkConfig } from '../lib/validation'
import type { ChunkConfig, DocumentItem } from '../types/api'
import { ChunkConfigFields } from './ChunkConfigFields'
import { Button, ErrorBanner, Modal } from './ui'

export function ReindexDialog({ doc, kbId, onClose }: { doc: DocumentItem; kbId: number; onClose: () => void }) {
  const reindex = useReindexDocument(kbId)
  const c = doc.chunk_config
  const [config, setConfig] = useState<ChunkConfig>({
    strategy: c.strategy, chunk_size: c.chunk_size, overlap: c.overlap, parent_size: c.parent_size,
  })
  const errors = validateChunkConfig(config)

  return (
    <Modal title={`Re-index · ${doc.filename}`} onClose={onClose}>
      <p className="mb-4 text-sm text-slate-600 dark:text-slate-300">
        The document is re-extracted and re-chunked. Chunks whose text is unchanged keep their existing vectors.
      </p>
      <ChunkConfigFields value={config} onChange={setConfig} idPrefix="ri" errors={errors} />
      {reindex.isError && <div className="mt-3"><ErrorBanner message={reindex.error.message} /></div>}
      <div className="mt-6 flex justify-end gap-2">
        <Button variant="secondary" onClick={onClose} disabled={reindex.isPending}>Cancel</Button>
        <Button loading={reindex.isPending} disabled={errors.length > 0}
          onClick={() => reindex.mutate({ id: doc.id, config }, { onSuccess: onClose })}>
          Re-index
        </Button>
      </div>
    </Modal>
  )
}