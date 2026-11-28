import { formatBytes } from './format'
import { isActiveJob, isBusyDoc, latestJob } from './jobs'
import { DEFAULT_CHUNK_CONFIG, isValidEmail, validateChunkConfig, validateFile } from './validation'
import { makeDoc, makeJob } from '../test/fixtures'

describe('formatBytes', () => {
  it('scales units', () => {
    expect(formatBytes(500)).toBe('500 B')
    expect(formatBytes(1536)).toBe('1.5 KB')
    expect(formatBytes(1024 * 1024)).toBe('1.0 MB')
  })
})

describe('validateFile', () => {
  it('accepts supported files and rejects the rest', () => {
    expect(validateFile(new File(['x'], 'a.PDF'))).toBeNull()
    expect(validateFile(new File(['x'], 'a.exe'))).toMatch(/unsupported/i)
    expect(validateFile(new File(['x'], 'README'))).toMatch(/unsupported/i)
    expect(validateFile(new File([], 'a.txt'))).toBe('File is empty')
    const big = new File(['x'], 'a.txt')
    Object.defineProperty(big, 'size', { value: 26 * 1024 * 1024 })
    expect(validateFile(big)).toMatch(/exceeds/i)
  })
})

describe('validateChunkConfig', () => {
  it('accepts the default and mirrors the backend rules', () => {
    expect(validateChunkConfig(DEFAULT_CHUNK_CONFIG)).toEqual([])
    expect(validateChunkConfig({ ...DEFAULT_CHUNK_CONFIG, chunk_size: 50 })[0]).toMatch(/between 100 and 8000/)
    expect(validateChunkConfig({ ...DEFAULT_CHUNK_CONFIG, overlap: 800 })[0]).toMatch(/smaller than/)
    expect(validateChunkConfig({ ...DEFAULT_CHUNK_CONFIG, chunk_size: NaN }).length).toBeGreaterThan(0)
    const pc = { ...DEFAULT_CHUNK_CONFIG, strategy: 'parent_child' as const }
    expect(validateChunkConfig({ ...pc, parent_size: 500 })[0]).toMatch(/larger than/)
    expect(validateChunkConfig({ ...DEFAULT_CHUNK_CONFIG, parent_size: 500 })).toEqual([]) // only checked for parent/child
  })
})

describe('misc helpers', () => {
  it('validates emails', () => {
    expect(isValidEmail('a@b.co')).toBe(true)
    expect(isValidEmail('nope')).toBe(false)
  })
  it('classifies busy documents and jobs, and finds the newest job per model', () => {
    expect(isBusyDoc(makeDoc({ status: 'processing' }))).toBe(true)
    expect(isBusyDoc(makeDoc({ status: 'ready' }))).toBe(false)
    expect(isActiveJob(makeJob({ status: 'queued' }))).toBe(true)
    const jobs = [makeJob({ id: 1 }), makeJob({ id: 5, status: 'running' }), makeJob({ id: 9, model: 'other' })]
    expect(latestJob(1, jobs, 'hashing-bow')?.id).toBe(5)
    expect(latestJob(2, jobs, 'hashing-bow')).toBeUndefined()
  })
})