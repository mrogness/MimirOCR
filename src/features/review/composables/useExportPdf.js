/**
 * @file Manage export settings and download PDF or training-data responses. Pending review
 * writes can be flushed through the supplied beforeExport hook.
 */
import { ref } from 'vue'

import { useProjectSpreadMode } from '../../../shared/services/appSettings'

/**
 * Create export-dialog state and download actions for the selected project.
 * @param {object} dependencies - Project ID ref, backend fetch, and an awaited pre-export hook.
 * @returns {object} Export settings, busy/error feedback, and PDF/training-data actions.
 */
export function useExportPdf({ projectId, backendFetch, beforeExport = async () => {} }) {
  const spreadMode = useProjectSpreadMode(projectId)
  const isExporting = ref(false)
  const showExportSettings = ref(false)
  const exportErrorMessage = ref('')
  const exportSuccessMessage = ref('')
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
  async function downloadExportFromEndpoint({ path, method = 'GET', body = null, defaultFilename, successPrefix }) {
    const requestInit = {
      method,
      headers: {},
    }

    if (body != null) {
      requestInit.headers['Content-Type'] = 'application/json'
      requestInit.body = JSON.stringify(body)
    }

    const response = await backendFetch(path, requestInit)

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
    isExporting.value = true
    exportErrorMessage.value = ''
    exportSuccessMessage.value = ''

    try {
      await beforeExport()
      const query = new URLSearchParams({
        ...exportSettings.value,
        font_size: String(Number(exportSettings.value.font_size)),
        line_spacing: String(Number(exportSettings.value.line_spacing)),
        margin_in: String(Number(exportSettings.value.margin_in)),
      })

      await downloadExportFromEndpoint({
        path: `/export/projects/${projectId.value}/pdf?${query.toString()}`,
        method: 'GET',
        defaultFilename: `project_${projectId.value}_export.pdf`,
        successPrefix: 'Exported',
      })
    } catch (error) {
      exportErrorMessage.value = String(error)
    } finally {
      isExporting.value = false
    }
  }

  /**
   * Await pending-edit flushing and download the project's training-data ZIP while
   * coordinating export busy/error state.
   */
  async function exportTrainingData() {
    if (isExporting.value) return
    isExporting.value = true
    exportErrorMessage.value = ''
    exportSuccessMessage.value = ''

    try {
      await beforeExport()
      await downloadExportFromEndpoint({
        path: `/export/projects/${projectId.value}/training-data`,
        method: 'GET',
        defaultFilename: `project_${projectId.value}_training_data.zip`,
        successPrefix: 'Exported',
      })
    } catch (error) {
      exportErrorMessage.value = String(error)
    } finally {
      isExporting.value = false
    }
  }

  return {
    isExporting,
    showExportSettings,
    exportErrorMessage,
    exportSuccessMessage,
    exportSettings,
    exportProjectPdf,
    exportTrainingData,
  }
}
