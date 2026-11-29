import { useQueryClient } from '@tanstack/react-query'
import { useRef, useState, type DragEvent } from 'react'
import { qk } from '../hooks/queries'
import { DEFAULT_CHUNK_CONFIG, MAX_UPLOAD_MB, validateChunkConfig, validateFile, ALLOWED_EXTENSIONS } from '../lib/validation'
import { formatBytes } from '../lib/format'
import { api, ApiError } from '../services/api'
import type { ChunkConfig } from '../types/api'
import { ChunkConfigFields, strategyLabel } from './ChunkConfigFields'
import { Button } from './ui'

type FileState = 'queued' | 'uploading' | 'done' | 'failed'
interface Item { id: number; file: File; state: FileState; message: string | null; invalid: string | null }

let nextId = 1

export function UploadPanel({ kbId }: { kbId: number }) {
  const qc = useQueryClient()
  const inputRef = useRef<HTMLInputElement>(null)
  const [items, setItems] = useState<Item[]>([])
  const [config, setConfig] = useState<ChunkConfig>(DEFAULT_CHUNK_CONFIG)
  const [showOptions, setShowOptions] = useState(false)
  const [dragging, setDragging] = useState(false)
  const [running, setRunning] = useState(false)

  const configErrors = validateChunkConfig(config)
  const uploadable = items.filter((i) => i.state === 'queued' && !i.invalid)

  function addFiles(files: FileList | File[]) {
    const added = Array.from(files).map<Item>((file) => {
      const invalid = validateFile(file)
      return { id: nextId++, file, state: invalid ? 'failed' : 'queued', message: invalid, invalid }
    })
    setItems((prev) => [...prev, ...added])
  }

  const patch = (id: number, p: Partial<Item>) => setItems((prev) => prev.map((i) => (i.id === id ? { ...i, ...p } : i)))

  async function uploadAll() {
    setRunning(true)
    for (const item of uploadable) {
      patch(item.id, { state: 'uploading', message: null })
      try {
        await api.uploadDocument(kbId, item.file, config)
        patch(item.id, { state: 'done', message: 'Uploaded' })
        void qc.invalidateQueries({ queryKey: qk.docs(kbId) })
      } catch (err) {
        patch(item.id, { state: 'failed', message: err instanceof ApiError ? err.message : 'Upload failed' })
      }
    }
    void qc.invalidateQueries({ queryKey: qk.docs(kbId) })
    void qc.invalidateQueries({ queryKey: qk.jobs(kbId) })
    setRunning(false)
  }

  function onDrop(e: DragEvent) {
    e.preventDefault()
    setDragging(false)
    if (e.dataTransfer.files.length) addFiles(e.dataTransfer.files)
  }

  return (
    <section aria-labelledby="upload-heading" className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
      <h2 id="upload-heading" className="mb-3 text-base font-semibold">Upload documents</h2>
      <label
        onDragOver={(e) => { e.preventDefault(); setDragging(true) }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={`flex cursor-pointer flex-col items-center justify-center rounded-lg border-2 border-dashed p-6 text-center text-sm transition ${
          dragging ? 'border-indigo-500 bg-indigo-50 dark:bg-indigo-950' : 'border-slate-300 hover:border-slate-400 dark:border-slate-700'
        }`}
      >
        <span className="font-medium">Drop files here or click to choose</span>
        <span className="mt-1 text-xs text-slate-500 dark:text-slate-400">
          {ALLOWED_EXTENSIONS.join(', ')} · up to {MAX_UPLOAD_MB} MB each
        </span>
        <input ref={inputRef} type="file" multiple className="sr-only" aria-label="Choose files"
          accept={ALLOWED_EXTENSIONS.map((e) => `.${e}`).join(',')}
          onChange={(e) => { if (e.target.files) addFiles(e.target.files); e.target.value = '' }} />
      </label>

      {items.length > 0 && (
        <ul className="mt-4 divide-y divide-slate-100 text-sm dark:divide-slate-800">
          {items.map((i) => (
            <li key={i.id} className="flex items-center justify-between gap-3 py-2">
              <span className="min-w-0 truncate">{i.file.name} <span className="text-xs text-slate-500">({formatBytes(i.file.size)})</span></span>
              <span className={`shrink-0 text-xs ${i.state === 'failed' ? 'text-red-600 dark:text-red-400' : i.state === 'done' ? 'text-green-600 dark:text-green-400' : 'text-slate-500'}`}>
                {i.state === 'queued' && 'Ready to upload'}
                {i.state === 'uploading' && 'Uploading…'}
                {(i.state === 'done' || i.state === 'failed') && i.message}
              </span>
            </li>
          ))}
        </ul>
      )}

      <div className="mt-4">
        <button type="button" onClick={() => setShowOptions((v) => !v)} aria-expanded={showOptions}
          className="text-sm font-medium text-indigo-600 hover:underline dark:text-indigo-400">
          Chunking options
        </button>
        <span className="ml-2 text-xs text-slate-500">{strategyLabel(config.strategy)} · {config.chunk_size} / {config.overlap}</span>
        {showOptions && (
          <div className="mt-3 max-w-md">
            <ChunkConfigFields value={config} onChange={setConfig} idPrefix="up" errors={configErrors} />
          </div>
        )}
        {!showOptions && configErrors.length > 0 && <p role="alert" className="mt-1 text-xs text-red-600">{configErrors[0]}</p>}
      </div>

      <div className="mt-4 flex gap-2">
        <Button onClick={uploadAll} loading={running} disabled={uploadable.length === 0 || configErrors.length > 0}>
          Upload{uploadable.length > 0 ? ` ${uploadable.length} file${uploadable.length > 1 ? 's' : ''}` : ''}
        </Button>
        {items.some((i) => i.state === 'done' || i.state === 'failed') && !running && (
          <Button variant="ghost" onClick={() => setItems((prev) => prev.filter((i) => i.state === 'queued' || i.state === 'uploading'))}>
            Clear finished
          </Button>
        )}
      </div>
    </section>
  )
}