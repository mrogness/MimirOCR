import { mount, flushPromises } from '@vue/test-utils'
import { ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { beforeEach, afterEach, vi } from 'vitest'
import { deferred, jsonResponse, stubObjectUrls } from '../../../test/helpers'

vi.mock('../../../shared/services/backend', () => ({ backendFetch: vi.fn() }))
// Canvas/PDF.js has its own pixel/orchestration suite. Keep the rest of the UI real.
vi.mock('../components/BinarizedPdfPreview.vue', () => ({ default: { template: '<div>PDF preview</div>' } }))
import { backendFetch } from '../../../shared/services/backend'
import { useBackendRuntime } from '../../../shared/composables/useBackendRuntime'
import ProjectsView from '../ProjectsView.vue'
import { useExportPdf } from '../../review/composables/useExportPdf'
import { getProjectSettings } from '../../../shared/services/appSettings'

describe('project upload and OCR workflow', () => {
  let wrapper, router, started, completed, failUpload, saved
  function button(text) { return wrapper.findAll('button').find(b => b.text().trim() === text) }
  beforeEach(async () => {
    vi.useFakeTimers()
    stubObjectUrls()
    vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} })
    started = false
    completed = false
    failUpload = false
    saved = false
    useBackendRuntime().applyBackendRuntime({ backend_instance_id: 'test', performance: { profile: 'balanced' } })
    backendFetch.mockReset().mockImplementation(async (path, init = {}) => {
      if (path === '/system/runtime') return jsonResponse({
        backend_instance_id: 'test', performance: { profile: 'balanced' },
        active_job: started && !completed ? { job_id: 'job', project_id: 7 } : null,
      })
      if (path === '/projects/7') return jsonResponse({ id: 7, name: 'Book', source_pdf_name: saved ? 'book.pdf' : null, has_ocr_output: completed, ocr_last_status: completed ? 'succeeded' : started ? 'running' : null })
      if (path === '/files/analyze-pdf-dpi') return jsonResponse({ recommended_dpi: 300 })
      if (path.endsWith('/upload-pdf')) {
        if (failUpload) return jsonResponse({ detail: 'Storage unavailable' }, 500)
        saved = true
        return jsonResponse({ upload_id: 'upload', filename: 'book.pdf' })
      }
      if (path.endsWith('/source-pdf')) return { ok: true, blob: async () => new Blob(['pdf'], { type: 'application/pdf' }) }
      if (path === '/ocr/projects/7/jobs' && init.method === 'POST') {
        started = true
        return jsonResponse({ job_id: 'job' })
      }
      if (path === '/ocr/projects/7/jobs') return jsonResponse({ jobs: started ? [{
        job_id: 'job', status: completed ? 'succeeded' : 'running',
        phase: completed ? 'completed' : 'ocr', progress: completed ? 100 : 45,
      }] : [] })
      if (path === '/ocr/jobs/job') return jsonResponse({
        status: completed ? 'succeeded' : 'running', phase: completed ? 'completed' : 'ocr',
        progress: completed ? 100 : 45, total_pages: 2, ocr_pages: completed ? 2 : 1,
      })
      throw new Error(`Unexpected request ${path}`)
    })
    router = createRouter({ history: createMemoryHistory(), routes: [
      { path: '/projects/:id', name: 'projectDetail', component: ProjectsView },
      { path: '/review/:id', name: 'projectReview', component: { template: '<div>Review destination</div>' } },
      { path: '/', name: 'home', component: { template: '<div />' } },
    ] })
    await router.push('/projects/7')
    wrapper = mount({ template: '<RouterView />' }, { attachTo: document.body, global: { plugins: [router] } })
    await flushPromises()
    await vi.advanceTimersByTimeAsync(0)
    const fileInput = wrapper.get('input[type="file"]')
    Object.defineProperty(fileInput.element, 'files', { value: [new File(['pdf'], 'book.pdf', { type: 'application/pdf' })] })
    await fileInput.trigger('change')
    await flushPromises()
  })
  afterEach(() => { wrapper.unmount(); vi.clearAllTimers(); vi.useRealTimers(); vi.unstubAllGlobals() })

  it('keeps setup open after selection and lets the user collapse it without replacing the preview', async () => {
    const settings = wrapper.get('#project-settings-panel')
    const preview = wrapper.getComponent({ name: 'PdfSelectionPreview' }).element
    expect(settings.isVisible()).toBe(true)
    expect(wrapper.get('[aria-label="Collapse project settings"]').attributes('aria-expanded')).toBe('true')
    await wrapper.getComponent({ name: 'OcrSettingsPanel' }).find('input[type="number"]').setValue('400')
    await settings.trigger('keydown', { key: 'Escape' })
    expect(settings.isVisible()).toBe(false)
    expect(wrapper.getComponent({ name: 'PdfSelectionPreview' }).element).toBe(preview)
    await wrapper.get('[aria-label="Expand project settings"]').trigger('click')
    expect(wrapper.getComponent({ name: 'OcrSettingsPanel' }).find('input[type="number"]').element.value).toBe('400')
  })

  it('synchronizes source page layout between project controls and export state', async () => {
    const exportApi = useExportPdf({ projectId: ref(7), backendFetch })
    const sourceLayout = wrapper.get('select')
    await sourceLayout.setValue('single')
    expect(exportApi.exportSettings.value.spread_mode).toBe('single')
    expect(getProjectSettings(7).spreadMode).toBe('single')
    exportApi.exportSettings.value.spread_mode = 'split-spread'
    await flushPromises()
    expect(sourceLayout.element.value).toBe('split-spread')
    expect(wrapper.getComponent({ name: 'OcrSettingsPanel' }).props('spreadMode')).toBe('split-spread')
  })

  it('persists the preview threshold and sends it to the OCR job', async () => {
    const preview = wrapper.getComponent({ name: 'PdfSelectionPreview' })
    preview.vm.$emit('update:threshold', 205)
    await flushPromises()
    expect(preview.props('threshold')).toBe(205)
    expect(getProjectSettings(7).binarizationThreshold).toBe(205)
    expect(wrapper.getComponent({ name: 'OcrSettingsPanel' }).text()).not.toContain('Binarization Threshold')
    await button('Upload and Run OCR').trigger('click')
    await flushPromises()
    const start = backendFetch.mock.calls.find(([path, init]) => path === '/ocr/projects/7/jobs' && init?.method === 'POST')
    expect(JSON.parse(start[1].body).config.binarization_threshold).toBe(205)
    expect(wrapper.get('#project-settings-panel').isVisible()).toBe(false)
    expect(wrapper.get('#project-progress-panel').isVisible()).toBe(true)
  })

  it('submits the selected file, shows progress and enables navigation to review on completion', async () => {
    const submit = button('Upload and Run OCR')
    expect(submit.element.disabled).toBe(false)
    await submit.trigger('click')
    await flushPromises()
    const upload = backendFetch.mock.calls.find(([path]) => path.endsWith('/upload-pdf'))
    expect(upload[1].body.get('file').name).toBe('book.pdf')
    const start = backendFetch.mock.calls.find(([path, init]) => path === '/ocr/projects/7/jobs' && init?.method === 'POST')
    expect(JSON.parse(start[1].body)).toMatchObject({ upload_id: 'upload', config: { dpi: 300, disambiguate_ij: true } })
    expect(wrapper.text()).toContain('45%')
    expect(wrapper.get('#project-progress-panel').isVisible()).toBe(true)
    expect(wrapper.get('#project-progress-panel [role="progressbar"]').attributes('aria-valuenow')).toBe('45')
    expect(button('Open Output Review').element.disabled).toBe(true)
    completed = true
    await vi.advanceTimersByTimeAsync(1200)
    await flushPromises()
    expect(wrapper.text()).toContain('100%')
    expect(button('Open Output Review').element.disabled).toBe(false)
    await button('Open Output Review').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('projectReview')
    expect(wrapper.text()).toContain('Review destination')
  })

  it('shows upload failure and allows a retry without creating an OCR job', async () => {
    failUpload = true
    await button('Upload and Run OCR').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Storage unavailable')
    expect(wrapper.get('#project-progress-panel [role="alert"]').text()).toContain('Storage unavailable')
    expect(started).toBe(false)
    expect(button('Upload and Run OCR').element.disabled).toBe(false)
    await wrapper.get('[aria-label="Collapse OCR progress"]').trigger('click')
    expect(button('Upload and Run OCR').isVisible()).toBe(true)
    failUpload = false
    await button('Upload and Run OCR').trigger('click')
    await flushPromises()
    expect(started).toBe(true)
    expect(wrapper.text()).toContain('45%')
  })

  it('opens progress before upload finishes and supports collapsing and switching panels', async () => {
    const pendingUpload = deferred()
    const implementation = backendFetch.getMockImplementation()
    backendFetch.mockImplementation((path, init) => path.endsWith('/upload-pdf')
      ? pendingUpload.promise : implementation(path, init))
    const preview = wrapper.getComponent({ name: 'PdfSelectionPreview' }).element
    await button('Upload and Run OCR').trigger('click')
    await flushPromises()
    expect(started).toBe(false)
    expect(wrapper.get('#project-progress-panel').isVisible()).toBe(true)
    expect(wrapper.get('#project-progress-panel [role="status"]').text()).toBe('Submitting document…')
    await wrapper.get('#project-progress-panel').trigger('keydown', { key: 'Escape' })
    expect(wrapper.get('#project-progress-panel').isVisible()).toBe(false)
    expect(document.activeElement).toBe(wrapper.get('[aria-label="Expand OCR progress"]').element)
    await wrapper.get('[aria-label="Expand OCR progress"]').trigger('click')
    expect(wrapper.get('#project-progress-panel').isVisible()).toBe(true)
    await wrapper.get('[aria-label="Expand project settings"]').trigger('click')
    expect(wrapper.get('#project-progress-panel').isVisible()).toBe(false)
    expect(wrapper.get('#project-settings-panel').isVisible()).toBe(true)
    expect(wrapper.getComponent({ name: 'PdfSelectionPreview' }).element).toBe(preview)
    pendingUpload.resolve(jsonResponse({ upload_id: 'upload', filename: 'book.pdf' }))
    await flushPromises()
    // Submission completion and job polling preserve the user's later panel choice.
    await vi.advanceTimersByTimeAsync(1200)
    await flushPromises()
    expect(wrapper.get('#project-settings-panel').isVisible()).toBe(true)
    await wrapper.get('[aria-label="Expand OCR progress"]').trigger('click')
    expect(wrapper.get('#project-progress-panel').text()).toContain('45%')
  })

  it('opens completed output immediately on reentry without a retained job or selected PDF', async () => {
    await router.push('/')
    await flushPromises()
    completed = true
    // No job exists in memory: the saved project summary is sufficient.
    await router.push('/projects/7')
    await flushPromises()
    expect(wrapper.findComponent({ name: 'PdfSelectionPreview' }).exists()).toBe(false)
    expect(wrapper.get('#project-settings-panel').isVisible()).toBe(false)
    expect(wrapper.get('#project-progress-panel').isVisible()).toBe(true)
    expect(wrapper.get('#project-progress-panel').text()).toContain('OCR complete')
    expect(button('Open Output Review').element.disabled).toBe(false)
    await button('Open Output Review').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('projectReview')
  })

  it('reopens a saved PDF and reruns with edited settings without another upload', async () => {
    saved = true
    completed = true
    await router.push('/')
    await flushPromises()
    await router.push('/projects/7')
    await flushPromises()
    const preview = wrapper.getComponent({ name: 'PdfSelectionPreview' })
    expect(preview.props('selectedPdf')).toBeNull()
    expect(button('Run OCR').element.disabled).toBe(false)
    expect(preview.text()).toContain('replaces the current transcription')
    preview.vm.$emit('update:threshold', 145)
    await flushPromises()
    const before = backendFetch.mock.calls.length
    await button('Run OCR').trigger('click')
    await flushPromises()
    const calls = backendFetch.mock.calls.slice(before)
    expect(calls.some(([path]) => path.includes('/files/'))).toBe(false)
    const [, init] = calls.find(([path, init]) => path === '/ocr/projects/7/jobs' && init?.method === 'POST')
    expect(JSON.parse(init.body)).toEqual({ config: expect.objectContaining({ binarization_threshold: 145 }) })
  })

  it('reopens progress for an active job and respects manual settings edits through completion', async () => {
    await button('Upload and Run OCR').trigger('click')
    await flushPromises()
    await router.push('/')
    await flushPromises()
    await router.push('/projects/7')
    await flushPromises()
    expect(wrapper.get('#project-progress-panel').isVisible()).toBe(true)
    await wrapper.get('[aria-label="Expand project settings"]').trigger('click')
    completed = true
    await vi.advanceTimersByTimeAsync(1200)
    await flushPromises()
    expect(wrapper.get('#project-settings-panel').isVisible()).toBe(true)
    await wrapper.get('[aria-label="Expand OCR progress"]').trigger('click')
    expect(wrapper.get('#project-progress-panel').text()).toContain('100%')
    expect(button('Open Output Review').element.disabled).toBe(false)
  })

  it('opens progress after a delayed active-job recovery without saved status', async () => {
    const recovery = deferred()
    const implementation = backendFetch.getMockImplementation()
    backendFetch.mockImplementation((path, init) => path === '/ocr/projects/7/jobs'
      ? recovery.promise : implementation(path, init))
    await router.push('/')
    await flushPromises()
    await router.push('/projects/7')
    await flushPromises()
    expect(wrapper.get('#project-settings-panel').isVisible()).toBe(true)
    recovery.resolve(jsonResponse({ jobs: [{ job_id: 'recovered', status: 'running', phase: 'ocr', progress: 32 }] }))
    await flushPromises()
    expect(wrapper.get('#project-progress-panel').isVisible()).toBe(true)
    expect(wrapper.get('#project-progress-panel').text()).toContain('32%')
  })
})
