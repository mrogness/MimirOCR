import { nextTick, ref } from 'vue'
import { flushPromises } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { useUploadActions } from '../useUploadActions'
import { deferred } from '../../../../test/helpers'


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
    const masks = { default_mask: { include: [], exclude: [{ x0: 0, y0: 0, x1: 1, y1: .1 }] },
      pages: { 2: { include: [], exclude: [] } } }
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
    const masks = { default_mask: { include: [{ x0: .1, y0: .1, x1: .9, y1: .9 }], exclude: [] }, pages: {} }
    h.upload.pageMasks.value = masks
    await nextTick()
    h.selectedPdf.value = file()
    await nextTick()
    expect(h.upload.pageMasks.value).toEqual(masks)
    h.selectedPdf.value = new File(['different'], 'other.pdf', { lastModified: 124 })
    await nextTick()
    expect(h.upload.pageMasks.value).toEqual({ default_mask: { include: [], exclude: [] }, pages: {} })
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

  it('reruns the saved PDF with current settings and masks without uploading or analyzing it', async () => {
    const backendFetch = vi.fn(async () => ({ ok: true, json: async () => ({ job_id: 'rerun' }) }))
    const h = createUploadHarness({ backendFetch, selectedPdf: ref(null),
      project: ref({ id: 11, source_pdf_name: 'saved.pdf', has_ocr_output: true }) })
    const masks = { default_mask: { include: [{ x0: .1, y0: .2, x1: .9, y1: .8 }], exclude: [] }, pages: {} }
    h.upload.pageMasks.value = masks
    h.upload.thresholdInput.value = '145'
    h.upload.dpiInput.value = '400'
    await h.upload.uploadPdfAndStartOcr()
    expect(backendFetch).toHaveBeenCalledOnce()
    const [url, init, options] = backendFetch.mock.calls[0]
    expect(url).toBe('/ocr/projects/11/jobs')
    expect(JSON.parse(init.body)).toEqual({ config: expect.objectContaining({
      dpi: 400, binarization_threshold: 145, page_masks: masks,
    }) })
    expect(options.retries).toBe(0)
    expect(h.upload.pageMasks.value).toEqual(masks)
    expect(h.deps.startPolling).toHaveBeenCalledWith('rerun')
  })

  it('retries job admission using the stored copy after an upload succeeded', async () => {
    let attempts = 0
    const backendFetch = vi.fn(async (path) => {
      if (path.endsWith('/upload-pdf')) return { ok: true, json: async () => ({ upload_id: 'upload', filename: 'book.pdf' }) }
      attempts++
      return attempts === 1 ? { ok: false, status: 409, json: async () => ({ detail: 'Runtime busy' }) }
        : { ok: true, json: async () => ({ job_id: 'retry' }) }
    })
    const h = createUploadHarness({ backendFetch })
    await h.upload.uploadPdfAndStartOcr()
    expect(h.deps.selectedPdf.value).toBeNull()
    expect(h.deps.project.value.source_pdf_name).toBe('book.pdf')
    await h.upload.uploadPdfAndStartOcr()
    expect(backendFetch.mock.calls.filter(([path]) => path.endsWith('/upload-pdf'))).toHaveLength(1)
    expect(JSON.parse(backendFetch.mock.calls.at(-1)[1].body)).not.toHaveProperty('upload_id')
    expect(h.deps.startPolling).toHaveBeenCalledWith('retry')
  })

  it('rejects a project with no selected or stored PDF', async () => {
    const h = createUploadHarness({ selectedPdf: ref(null) })
    await h.upload.uploadPdfAndStartOcr()
    expect(h.uploadError.value).toContain('Choose a PDF')
    expect(h.deps.backendFetch).not.toHaveBeenCalled()
  })

  it('admits only one submission while runtime refresh is pending', async () => {
    const pending = deferred()
    const backendFetch = vi.fn(async () => ({ ok: true, json: async () => ({ job_id: 'one' }) }))
    const h = createUploadHarness({ backendFetch, selectedPdf: ref(null), project: ref({ id: 11, source_pdf_name: 'saved.pdf' }),
      refreshBackendRuntime: vi.fn(() => pending.promise) })
    const first = h.upload.uploadPdfAndStartOcr()
    await h.upload.uploadPdfAndStartOcr()
    pending.resolve()
    await first
    expect(backendFetch).toHaveBeenCalledOnce()
  })

  it('does not start an old project job after leaving during upload', async () => {
    const pending = deferred()
    const backendFetch = vi.fn(() => pending.promise)
    const h = createUploadHarness({ backendFetch })
    const action = h.upload.uploadPdfAndStartOcr()
    await flushPromises()
    h.deps.project.value = { id: 12, source_pdf_name: 'other.pdf' }
    pending.resolve({ ok: true, json: async () => ({ upload_id: 'old', filename: 'book.pdf' }) })
    await action
    expect(backendFetch).toHaveBeenCalledOnce()
    expect(h.deps.project.value.source_pdf_name).toBe('other.pdf')
    expect(h.deps.startPolling).not.toHaveBeenCalled()
  })
})
