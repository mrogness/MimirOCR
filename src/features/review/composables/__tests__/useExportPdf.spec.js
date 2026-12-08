import { effectScope, ref } from 'vue'
import { beforeEach, afterEach, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { useExportPdf } from '../useExportPdf'
import { getProjectSettings, saveProjectSettings } from '../../../../shared/services/appSettings'
import { deferred, jsonResponse, stubObjectUrls } from '../../../../test/helpers'

describe('export downloads', () => {
  let backendFetch
  let clicked
  let click
  beforeEach(() => {
    clicked = []
    stubObjectUrls()
    URL.createObjectURL.mockReturnValue('blob:export')
    click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function () {
      clicked.push({ filename: this.download, href: this.href, attached: document.body.contains(this) })
    })
    backendFetch = vi.fn(async () => ({
      ok: true, blob: async () => new Blob(['export']),
      headers: new Headers({ 'Content-Disposition': 'attachment; filename="book.pdf"' }),
    }))
  })
  afterEach(() => { click.mockRestore(); vi.unstubAllGlobals() })

  it('sends the chosen settings and the project spread mode, then cleans up the download', async () => {
    saveProjectSettings(7, { spreadMode: 'single' })
    const api = useExportPdf({ projectId: ref(7), backendFetch })
    api.exportSettings.value.layout_mode = 'reading'
    api.exportSettings.value.normalize_long_s = false
    api.exportSettings.value.font_size = '14'
    api.showExportSettings.value = true
    await api.exportProjectPdf()
    const url = new URL(backendFetch.mock.calls[0][0], 'http://localhost')
    expect(url.pathname).toBe('/export/projects/7/pdf')
    expect(Object.fromEntries(url.searchParams)).toMatchObject({
      spread_mode: 'single', layout_mode: 'reading', font_size: '14', normalize_long_s: 'false',
    })
    expect(clicked).toEqual([{ filename: 'book.pdf', href: 'blob:export', attached: true }])
    expect(document.querySelector('a[download]')).toBeNull()
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:export')
    expect(api.showExportSettings.value).toBe(false)
    expect(api.exportSuccessMessage.value).toContain('book.pdf')
    expect(api.isExporting.value).toBe(false)
  })

  it('saves changes from export immediately and sends the visible choice', async () => {
    const api = useExportPdf({ projectId: ref(7), backendFetch })
    api.exportSettings.value.spread_mode = 'single'
    expect(getProjectSettings(7).spreadMode).toBe('single')
    await api.exportProjectPdf()
    const url = new URL(backendFetch.mock.calls[0][0], 'http://localhost')
    expect(url.searchParams.get('spread_mode')).toBe('single')
    saveProjectSettings(7, { spreadMode: 'split-spread' })
    expect(api.exportSettings.value.spread_mode).toBe('split-spread')
  })

  it('follows project changes without copying one project layout into another', () => {
    saveProjectSettings(7, { spreadMode: 'single' })
    const projectId = ref(7)
    const api = useExportPdf({ projectId, backendFetch })
    expect(api.exportSettings.value.spread_mode).toBe('single')
    projectId.value = 8
    expect(api.exportSettings.value.spread_mode).toBe('split-spread')
    api.exportSettings.value.spread_mode = 'single'
    expect(getProjectSettings(8).spreadMode).toBe('single')
    api.exportSettings.value.spread_mode = 'split-spread'
    projectId.value = 7
    expect(api.exportSettings.value.spread_mode).toBe('single')
    expect(getProjectSettings(8).spreadMode).toBe('split-spread')
  })

  it.each([
    ["attachment; filename*=UTF-8''%C3%86ble.pdf", 'Æble.pdf'],
    ['', 'project_7_export.pdf'],
    ["attachment; filename*=UTF-8''bad%ZZ.pdf", 'project_7_export.pdf'],
  ])('handles download filename header %s', async (header, expected) => {
    backendFetch.mockResolvedValue({ ok: true, blob: async () => new Blob(), headers: new Headers({ 'Content-Disposition': header }) })
    await useExportPdf({ projectId: ref(7), backendFetch }).exportProjectPdf()
    expect(clicked[0].filename).toBe(expected)
    expect(URL.revokeObjectURL).toHaveBeenCalledOnce()
  })

  it('downloads training data as a ZIP with a fallback filename', async () => {
    backendFetch.mockResolvedValue({ ok: true, blob: async () => new Blob(), headers: new Headers() })
    const api = useExportPdf({ projectId: ref(7), backendFetch })
    await api.exportTrainingData()
    expect(backendFetch.mock.calls[0][0]).toBe('/export/projects/7/training-data')
    expect(clicked[0].filename).toBe('project_7_training_data.zip')
  })

  it.each(['server', 'network', 'blob'])('reports %s failures, keeps settings open and resets busy state', async (failure) => {
    if (failure === 'server') backendFetch.mockResolvedValue(jsonResponse({ detail: 'No usable text' }, 400))
    if (failure === 'network') backendFetch.mockRejectedValue(new TypeError('Offline'))
    if (failure === 'blob') backendFetch.mockResolvedValue({ ok: true, blob: async () => { throw new Error('Read failed') } })
    const api = useExportPdf({ projectId: ref(7), backendFetch })
    api.showExportSettings.value = true
    await api.exportProjectPdf()
    expect(api.exportErrorMessage.value).toMatch(/No usable text|Offline|Read failed/)
    expect(api.exportSuccessMessage.value).toBe('')
    expect(api.showExportSettings.value).toBe(true)
    expect(api.isExporting.value).toBe(false)
    expect(clicked).toEqual([])
  })

  it('awaits pending corrections and ignores a duplicate export while busy', async () => {
    const saved = deferred()
    const beforeExport = vi.fn(() => saved.promise)
    const api = useExportPdf({ projectId: ref(7), backendFetch, beforeExport })
    const exporting = api.exportProjectPdf()
    await api.exportTrainingData()
    expect(api.isExporting.value).toBe(true)
    expect(backendFetch).not.toHaveBeenCalled()
    saved.resolve()
    await exporting
    expect(beforeExport).toHaveBeenCalledOnce()
    expect(backendFetch).toHaveBeenCalledOnce()
  })

  it('does not export when saving the latest correction fails', async () => {
    const api = useExportPdf({ projectId: ref(7), backendFetch, beforeExport: async () => { throw new Error('Unsaved correction') } })
    await api.exportProjectPdf()
    expect(backendFetch).not.toHaveBeenCalled()
    expect(api.exportErrorMessage.value).toContain('Unsaved correction')
    expect(api.isExporting.value).toBe(false)
  })

  describe('overlay page progress', () => {
    beforeEach(() => vi.useFakeTimers())
    afterEach(() => { vi.clearAllTimers(); vi.useRealTimers() })

    it('shows real counts, handles an initial missing counter, and waits for final PDF bytes', async () => {
      const pdf = deferred()
      let snapshot = null
      backendFetch.mockImplementation(async path => path.includes('/pdf/progress/')
        ? snapshot ? jsonResponse(snapshot) : jsonResponse({}, 404) : pdf.promise)
      const api = useExportPdf({ projectId: ref(7), backendFetch, getSourcePageCount: () => 3 })
      api.exportSettings.value.layout_mode = 'original-overlay'
      api.exportSettings.value.spread_mode = 'single'
      const exporting = api.exportProjectPdf()
      expect(api.exportButtonLabel.value).toBe('Exporting 0/3')
      await flushPromises()
      const request = backendFetch.mock.calls.find(([path]) => path.includes('/pdf?'))
      const ticket = new URL(request[0], 'http://localhost').searchParams.get('progress_id')
      expect(ticket).toMatch(/^[0-9a-f-]{36}$/)
      expect(request[2]).toEqual({ retries: 0 })
      snapshot = { phase: 'rendering', status: 'running', completed_pages: 1, total_pages: 3 }
      await vi.advanceTimersByTimeAsync(750)
      expect(api.exportButtonLabel.value).toBe('Exporting 1/3')
      snapshot = { phase: 'finalizing', status: 'running', completed_pages: 3, total_pages: 3 }
      await vi.advanceTimersByTimeAsync(750)
      expect(api.exportButtonLabel.value).toBe('Exporting 3/3')
      expect(api.exportStatusMessage.value).toBe('Finishing PDF…')
      expect(api.isExporting.value).toBe(true)
      expect(clicked).toEqual([])
      pdf.resolve({ ok: true, blob: async () => new Blob(['pdf']),
        headers: new Headers({ 'Content-Disposition': 'attachment; filename="Book-export.pdf"' }) })
      await exporting
      expect(clicked[0].filename).toBe('Book-export.pdf')
      expect(api.exportButtonLabel.value).toBe('Export PDF')
      expect(vi.getTimerCount()).toBe(0)
    })

    it('counts both spread halves and clears polling after a render error', async () => {
      const pdf = deferred()
      backendFetch.mockImplementation(async path => path.includes('/pdf/progress/')
        ? jsonResponse({ phase: 'rendering', completed_pages: 1, total_pages: 6 }) : pdf.promise)
      const api = useExportPdf({ projectId: ref(7), backendFetch, getSourcePageCount: () => 3 })
      api.exportSettings.value.layout_mode = 'original-overlay'
      api.exportSettings.value.spread_mode = 'split-spread'
      api.showExportSettings.value = true
      const exporting = api.exportProjectPdf()
      expect(api.exportButtonLabel.value).toBe('Exporting 0/6')
      await flushPromises()
      expect(api.exportButtonLabel.value).toBe('Exporting 1/6')
      pdf.resolve(jsonResponse({ detail: 'Invalid original PDF' }, 500))
      await exporting
      expect(api.exportErrorMessage.value).toContain('Invalid original PDF')
      expect(api.isExporting.value).toBe(false)
      expect(api.showExportSettings.value).toBe(true)
      const calls = backendFetch.mock.calls.length
      await vi.advanceTimersByTimeAsync(1500)
      expect(backendFetch).toHaveBeenCalledTimes(calls)
      expect(vi.getTimerCount()).toBe(0)
    })

    it.each(['project change', 'unmount'])('aborts stale downloads and polling on %s', async reason => {
      const pdf = deferred()
      const projectId = ref(7)
      const scope = effectScope()
      backendFetch.mockImplementation(async path => path.includes('/pdf/progress/')
        ? jsonResponse({ phase: 'preparing', completed_pages: 0, total_pages: 1 }) : pdf.promise)
      const api = scope.run(() => useExportPdf({ projectId, backendFetch, getSourcePageCount: () => 1 }))
      api.exportSettings.value.layout_mode = 'original-overlay'
      const exporting = api.exportProjectPdf()
      await flushPromises()
      if (reason === 'unmount') scope.stop()
      else projectId.value = 8
      await flushPromises()
      expect(api.isExporting.value).toBe(false)
      expect(vi.getTimerCount()).toBe(0)
      pdf.resolve({ ok: true, blob: async () => new Blob(), headers: new Headers() })
      await exporting
      expect(clicked).toEqual([])
      expect(api.exportErrorMessage.value).toBe('')
      scope.stop()
    })
  })
})
