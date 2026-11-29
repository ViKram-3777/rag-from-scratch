import { useEffect, useState } from 'react'
import type { ChunkConfig, Strategy } from '../types/api'
import { Field, inputClass } from './ui'

const STRATEGIES: { value: Strategy; label: string; hint: string }[] = [
  { value: 'recursive', label: 'Recursive', hint: 'Splits on paragraphs, then lines, sentences and words. A good default.' },
  { value: 'fixed', label: 'Fixed size', hint: 'Plain character windows. Fast, but can cut through sentences.' },
  { value: 'sentence', label: 'Sentence', hint: 'Packs whole sentences up to the chunk size.' },
  { value: 'semantic', label: 'Semantic', hint: 'Splits where adjacent sentences differ most. Currently uses a lexical hashing embedder, not the knowledge base model.' },
  { value: 'parent_child', label: 'Parent / child', hint: 'Large parent chunks split into small child chunks. Only children are embedded.' },
]

export const strategyLabel = (s: Strategy): string => STRATEGIES.find((x) => x.value === s)?.label ?? s

function NumberField({ id, label, hint, value, onChange }: {
  id: string; label: string; hint?: string; value: number; onChange: (n: number) => void
}) {
  const [text, setText] = useState(Number.isNaN(value) ? '' : String(value))
  useEffect(() => {
    if (Number(text) !== value) setText(Number.isNaN(value) ? '' : String(value))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value])
  return (
    <Field label={label} htmlFor={id} hint={hint}>
      <input id={id} type="number" className={inputClass} value={text}
        onChange={(e) => { setText(e.target.value); onChange(e.target.value === '' ? NaN : Number(e.target.value)) }} />
    </Field>
  )
}

export function ChunkConfigFields({ value, onChange, idPrefix, errors = [] }: {
  value: ChunkConfig; onChange: (v: ChunkConfig) => void; idPrefix: string; errors?: string[]
}) {
  const current = STRATEGIES.find((s) => s.value === value.strategy)
  return (
    <div className="space-y-3">
      <Field label="Strategy" htmlFor={`${idPrefix}-strategy`} hint={current?.hint}>
        <select id={`${idPrefix}-strategy`} className={inputClass} value={value.strategy}
          onChange={(e) => onChange({ ...value, strategy: e.target.value as Strategy })}>
          {STRATEGIES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
        </select>
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <NumberField id={`${idPrefix}-size`} label="Chunk size (characters)" value={value.chunk_size}
          onChange={(n) => onChange({ ...value, chunk_size: n })} />
        <NumberField id={`${idPrefix}-overlap`} label="Overlap (characters)" value={value.overlap}
          onChange={(n) => onChange({ ...value, overlap: n })} />
      </div>
      {value.strategy === 'parent_child' && (
        <NumberField id={`${idPrefix}-parent`} label="Parent size (characters)" value={value.parent_size}
          hint="Chunk size above is the child size." onChange={(n) => onChange({ ...value, parent_size: n })} />
      )}
      {errors.length > 0 && (
        <ul role="alert" className="list-disc space-y-0.5 pl-5 text-xs text-red-600 dark:text-red-400">
          {errors.map((e) => <li key={e}>{e}</li>)}
        </ul>
      )}
    </div>
  )
}