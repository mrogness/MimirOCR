import { nextTick, ref } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { useUploadActions } from '../useUploadActions'


function createUploadHarness(overrides = {}) {
  const project = ref({ id: 11 })
  const selectedPdf = ref(new File(['pdf'], 'book.pdf', { type: 'application/pdf' }))
  const uploadError = ref('')
  const uploadMessage = ref('')
  const ocrPhase = ref('idle')
  const ocrProgress = ref(0)
  const currentJobId = ref('')
  const totalPagesCounter = ref(0)
  const rasterizedPagesCounter = ref(0)
  const segmentedPagesCounter = ref(0)
  const ocrPagesCounter = ref(0)
  const persistedElapsedSeconds = ref(null)
  const processingStartMs = ref(null)
  const processingEndMs = ref(null)
  const activeJob = ref(null)

  const deps = {
    backendFetch: vi.fn(),
    project,
    selectedPdf,
    uploadError,
    uploadMessage,
    ocrPhase,
    ocrProgress,
    currentJobId,
    totalPagesCounter,
    rasterizedPagesCounter,
    segmentedPagesCounter,
    ocrPagesCounter,
    persistedElapsedSeconds,
    processingStartMs,
    processingEndMs,
    activeJob,
    refreshBackendRuntime: vi.fn(async () => {}),
    startElapsedTimer: vi.fn(),
    stopElapsedTimer: vi.fn(),
    persistActiveJob: vi.fn(),
    pollJob: vi.fn(async () => {}),
    startPolling: vi.fn(),
    asUserMessage: vi.fn((error, fallback) => `${fallback} ${String(error)}`),
    loadProject: vi.fn(async () => {}),
    ...overrides,
  }

  return {
    deps,
    selectedPdf,
    uploadError,
    uploadMessage,
    ocrPhase,
    ocrProgress,
    currentJobId,
    upload: useUploadActions(deps),
  }
}


describe('useUploadActions', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('uploads PDF, starts OCR job, and enters polling', async () => {
    const backendFetch = vi.fn(async (url) => {
      if (url.includes('/upload-pdf')) {
        return {
          ok: true,
          json: async () => ({ upload_id: 'upload-1', filename: 'book.pdf' }),
        }
      }
      if (url.includes('/ocr/projects/11/jobs')) {
        return {
          ok: true,
          json: async () => ({ job_id: 'job-1' }),
        }
      }
      throw new Error(`Unexpected call: ${url}`)
    })

    const harness = createUploadHarness({ backendFetch })
    const masks = { default_mask: { include: null, exclude: [{ x0: 0, y0: 0, x1: 1, y1: .1 }] },
      pages: { 2: { include: null, exclude: [] } } }
    harness.upload.pageMasks.value = masks

    await harness.upload.uploadPdfAndStartOcr()

    expect(harness.deps.currentJobId.value).toBe('job-1')
    expect(harness.deps.persistActiveJob).toHaveBeenCalledWith('job-1', expect.any(Number))
    expect(harness.deps.pollJob).toHaveBeenCalledWith('job-1')
    expect(harness.deps.startPolling).toHaveBeenCalledWith('job-1')
    expect(harness.deps.uploadMessage.value).toContain('OCR job started')
    expect(harness.upload.isUploading.value).toBe(false)
    const [, request] = backendFetch.mock.calls.find(([url]) => url.includes('/ocr/projects/11/jobs'))
    expect(JSON.parse(request.body).config.page_masks).toEqual(masks)
  })

  it('preserves masks when reselecting the same PDF and resets them for another file', async () => {
    const backendFetch = vi.fn(async () => ({ ok: true, json: async () => ({ recommended_dpi: 300 }) }))
    const h = createUploadHarness({ backendFetch })
    const file = () => new File(['pdf'], 'book.pdf', { type: 'application/pdf', lastModified: 123 })
    h.selectedPdf.value = file()
    await nextTick()
    const masks = { default_mask: { include: { x0: .1, y0: .1, x1: .9, y1: .9 }, exclude: [] }, pages: {} }
    h.upload.pageMasks.value = masks
    await nextTick()
    h.selectedPdf.value = file()
    await nextTick()
    expect(h.upload.pageMasks.value).toEqual(masks)
    h.selectedPdf.value = new File(['different'], 'other.pdf', { lastModified: 124 })
    await nextTick()
    expect(h.upload.pageMasks.value).toEqual({ default_mask: { include: null, exclude: [] }, pages: {} })
  })

  it('blocks upload when another OCR job is active', async () => {
    const harness = createUploadHarness({ activeJob: ref({ job_id: 'busy' }) })

    await harness.upload.uploadPdfAndStartOcr()

    expect(harness.uploadError.value).toContain('already running')
    expect(harness.deps.backendFetch).not.toHaveBeenCalled()
  })

  it('handles start failures and resets state', async () => {
    const backendFetch = vi.fn(async (url) => {
      if (url.includes('/upload-pdf')) {
        return {
          ok: true,
          json: async () => ({ upload_id: 'upload-1', filename: 'book.pdf' }),
        }
      }
      if (url.includes('/ocr/projects/11/jobs')) {
        return {
          ok: false,
          status: 500,
          json: async () => ({ detail: 'backend down' }),
        }
      }
      return { ok: true, json: async () => ({}) }
    })

    const harness = createUploadHarness({ backendFetch })

    await harness.upload.uploadPdfAndStartOcr()

    expect(harness.deps.stopElapsedTimer).toHaveBeenCalledTimes(1)
    expect(harness.ocrPhase.value).toBe('idle')
    expect(harness.ocrProgress.value).toBe(0)
    expect(harness.uploadError.value).toContain('backend down')
  })
})
