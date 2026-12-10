/**
 * @file Manage export settings and download PDF or training-data responses. Pending review
 * writes can be flushed through the supplied beforeExport hook.
 */
import { computed, getCurrentScope, onScopeDispose, ref, watch } from 'vue'

import { useProjectSpreadMode } from '../../../shared/services/appSettings'

/**
 * Create export-dialog state and download actions for the selected project.
 * @param {object} dependencies - Project ID ref, backend fetch, and an awaited pre-export hook.
 * @returns {object} Export settings, busy/error feedback, and PDF/training-data actions.
 */
export function useExportPdf({ projectId, backendFetch, beforeExport = async () => {}, getSourcePageCount = () => 0 }) {
  const spreadMode = useProjectSpreadMode(projectId)
  const isExporting = ref(false)
  const showExportSettings = ref(false)
  const exportErrorMessage = ref('')
  const exportSuccessMessage = ref('')
  const exportProgress = ref(null)
  let activeController = null
  let progressTimer = null
  const exportButtonLabel = computed(() => {
    if (!isExporting.value) return 'Export PDF'
    const progress = exportProgress.value
    return progress?.total_pages > 0
      ? `Exporting ${progress.completed_pages}/${progress.total_pages}` : 'Exporting...'
  })
  const exportStatusMessage = computed(() => {
    if (!isExporting.value || !exportProgress.value) return ''
    return ({ preparing: 'Preparing original pages…', rendering: 'Constructing PDF pages…',
      finalizing: 'Finishing PDF…', completed: 'Downloading PDF…' })[exportProgress.value.phase] || ''
  })
  const exportSettings = ref({
    layout_mode: 'source-lines',
    font_family: 'Times-Roman',
    font_size: 12,
    line_spacing: 1.35,
    margin_in: 0.8,
    get spread_mode() { return spreadMode.value },
    set spread_mode(value) { spreadMode.value = value },
    join_historical_line_breaks: true,
    normalize_low_double_quote: true,
    normalize_long_s: true,
    normalize_double_oblique_hyphen: true,
    fit_text_to_page: true,
    page_size: 'letter',
  })

  /** Initialize one download operation and clear previous feedback. */
  function beginExport() {
    activeController = new AbortController()
    isExporting.value = true
    exportErrorMessage.value = ''
    exportSuccessMessage.value = ''
    exportProgress.value = null
    return activeController
  }

  /** Stop counters and pending browser requests without changing a newer operation. */
  function finishExport(controller) {
    controller.abort()
    if (activeController !== controller) return
    if (progressTimer !== null) clearInterval(progressTimer)
    progressTimer = null
    activeController = null
    isExporting.value = false
    exportProgress.value = null
  }

  /** Dispose the active download when leaving this project or its component scope. */
  function disposeExport() {
    if (activeController) finishExport(activeController)
  }

  watch(projectId, disposeExport)
  if (getCurrentScope()) onScopeDispose(disposeExport)

  /** Poll one tracked request without overlapping reads or delivering obsolete snapshots. */
  function startProgressPolling(id, progressId, controller) {
    let inFlight = false
    /** Tolerate startup races and temporary counter failures while the PDF request continues. */
    async function poll() {
      if (inFlight || controller.signal.aborted) return
      inFlight = true
      try {
        const response = await backendFetch(`/export/projects/${id}/pdf/progress/${progressId}`,
          { signal: controller.signal }, { retries: 0 })
        if (!response.ok) return
        const snapshot = await response.json()
        if (!controller.signal.aborted && activeController === controller) exportProgress.value = snapshot
      } catch (_error) {
        // The download request remains authoritative for success or failure.
      } finally {
        inFlight = false
      }
    }
    progressTimer = setInterval(poll, 750)
    void poll()
  }

  /**
   * Read an encoded or plain attachment filename, remove CR/LF characters, and return an
   * empty string for missing/unusable headers.
   */
  function extractFilenameFromHeader(contentDisposition) {
    if (!contentDisposition) {
      return ''
    }

    const utfMatch = contentDisposition.match(/filename\*=UTF-8''([^;]+)/i)
    if (utfMatch?.[1]) {
      try {
        return decodeURIComponent(utfMatch[1]).replace(/[\r\n]/g, '')
      } catch (_error) {
        // A malformed header must not prevent downloading the export.
      }
    }

    const plainMatch = contentDisposition.match(/filename="?([^";]+)"?/i)
    if (plainMatch?.[1]) {
      return plainMatch[1].replace(/[\r\n]/g, '')
    }

    return ''
  }

  /**
   * Fetch an export, choose its attachment filename, and trigger a browser Blob download.
   * Clean up the temporary anchor/object URL, close settings on success, and throw API errors
   * for the caller's feedback handling.
   */
  async function downloadExportFromEndpoint({ path, method = 'GET', body = null, defaultFilename, successPrefix,
    signal, retries = 1 }) {
    const requestInit = {
      method,
      headers: {},
      signal,
    }

    if (body != null) {
      requestInit.headers['Content-Type'] = 'application/json'
      requestInit.body = JSON.stringify(body)
    }

    const response = await backendFetch(path, requestInit, { retries })
    if (signal?.aborted) throw new DOMException('Export view closed', 'AbortError')

    if (!response.ok) {
      let detail = `Unable to export (${response.status})`
      try {
        const payload = await response.json()
        if (payload?.detail) {
          detail = String(payload.detail)
        }
      } catch (_err) {
        // Keep status detail when body is not JSON.
      }
      throw new Error(detail)
    }

    const blob = await response.blob()
    if (signal?.aborted) throw new DOMException('Export view closed', 'AbortError')
    const filename =
      extractFilenameFromHeader(response.headers.get('Content-Disposition')) ||
      defaultFilename

    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    try {
      link.href = url
      link.download = filename
      document.body.appendChild(link)
      link.click()
    } finally {
      link.remove()
      URL.revokeObjectURL(url)
    }

    exportSuccessMessage.value = `${successPrefix} ${filename}`
    showExportSettings.value = false
  }

  /**
   * Await pending-edit flushing and download a PDF using current export controls plus the
   * project's spread setting. Prevent concurrent exports and retain success/error feedback.
   */
  async function exportProjectPdf() {
    if (isExporting.value) return
    const controller = beginExport()
    const id = projectId.value
    const settings = { ...exportSettings.value }
    const tracked = settings.layout_mode === 'original-overlay'
    if (tracked) {
      const count = Number(getSourcePageCount())
      exportProgress.value = { completed_pages: 0, phase: 'preparing',
        total_pages: Number.isFinite(count) ? Math.max(0, count) * (settings.spread_mode === 'split-spread' ? 2 : 1) : 0 }
    }

    try {
      await beforeExport()
      if (controller.signal.aborted) return
      const query = new URLSearchParams({
        ...settings,
        font_size: String(Number(settings.font_size)),
        line_spacing: String(Number(settings.line_spacing)),
        margin_in: String(Number(settings.margin_in)),
      })
      if (tracked) query.set('progress_id', crypto.randomUUID())

      const download = downloadExportFromEndpoint({
        path: `/export/projects/${id}/pdf?${query.toString()}`,
        method: 'GET',
        defaultFilename: `project_${id}_export.pdf`,
        successPrefix: 'Exported',
        signal: controller.signal,
        retries: tracked ? 0 : 1,
      })
      if (tracked) startProgressPolling(id, query.get('progress_id'), controller)
      await download
    } catch (error) {
      if (!controller.signal.aborted) exportErrorMessage.value = String(error)
    } finally {
      finishExport(controller)
    }
  }

  /**
   * Await pending-edit flushing and download the project's training-data ZIP while
   * coordinating export busy/error state.
   */
  async function exportTrainingData() {
    if (isExporting.value) return
    const controller = beginExport()
    const id = projectId.value

    try {
      await beforeExport()
      if (controller.signal.aborted) return
      await downloadExportFromEndpoint({
        path: `/export/projects/${id}/training-data`,
        method: 'GET',
        defaultFilename: `project_${id}_training_data.zip`,
        successPrefix: 'Exported',
        signal: controller.signal,
      })
    } catch (error) {
      if (!controller.signal.aborted) exportErrorMessage.value = String(error)
    } finally {
      finishExport(controller)
    }
  }

  return {
    isExporting,
    showExportSettings,
    exportErrorMessage,
    exportSuccessMessage,
    exportSettings,
    exportProgress,
    exportButtonLabel,
    exportStatusMessage,
    exportProjectPdf,
    exportTrainingData,
  }
}
