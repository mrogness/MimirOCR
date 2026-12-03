<script setup>
/**
 * @file Project processing screen combining PDF selection, OCR settings, preview, and job
 * progress.
 */
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import OcrProgressPanel from './components/OcrProgressPanel.vue'
import OcrSettingsPanel from './components/OcrSettingsPanel.vue'
import PdfSelectionPreview from './components/PdfSelectionPreview.vue'
import ProjectDetailsPanel from './components/ProjectDetailsPanel.vue'
import { useProjectsView } from './composables/useProjectsView'
import { backendFetch } from '../../shared/services/backend'

const route = useRoute()
const router = useRouter()

const {
  project,
  isLoadingProject,
  projectError,
  renameInput,
  renameError,
  isRenaming,
  selectedPdf,
  uploadError,
  isUploading,
  isAnalyzingDpi,
  dpiAnalysis,
  dpiAnalysisError,
  dpiInput,
  thresholdInput,
  strictTopToBottom,
  ijDisambiguation,
  spreadMode,
  pageMasks,
  ocrPhase,
  ocrProgress,
  currentJobId,
  recoveredRunNotice,
  totalPagesCounter,
  rasterizedPagesCounter,
  segmentedPagesCounter,
  ocrPagesCounter,
  hasActiveOcrJob,
  backendConnection,
  activeJobMessage,
  isProjectRoute,
  canOpenReview,
  elapsedDisplay,
  onPdfSelected,
  uploadPdfAndStartOcr,
  openCreateProjectFlow,
  openReviewView,
} = useProjectsView({
  route,
  router,
  backendFetch,
})

const selectedPdfPreviewUrl = ref('')
const sourcePdfPreviewUrl = ref('')
const sourcePdfPreviewError = ref('')

const activePdfPreviewUrl = computed(() => selectedPdfPreviewUrl.value || sourcePdfPreviewUrl.value)
const hasActivePdfPreview = computed(() => Boolean(String(activePdfPreviewUrl.value || '').trim()))
const showProgressSection = computed(() => currentJobId.value || ocrPhase.value !== 'idle' || canOpenReview.value)
const settingsOpen = ref(true)
const settingsToggle = ref(null)

/** Close the disclosure without leaving keyboard focus inside hidden settings. */
function closeProjectSettings() {
  settingsOpen.value = false
  nextTick(() => settingsToggle.value?.focus())
}

// Open setup before a PDF is chosen, then give its preview the available space.
watch(activePdfPreviewUrl, (url) => {
  if (url) closeProjectSettings()
  else settingsOpen.value = true
})

/**
 * Remove a supported upload UUID/project prefix from a filename while preserving ordinary
 * filenames.
 */
function toDisplayPdfName(name) {
  const value = String(name || '').trim()
  if (!value) {
    return ''
  }

  const match = value.match(/^(?:\d+_)?[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}_(.+)$/i)
  return match?.[1] || value
}

const activePdfDisplayName = computed(() => {
  if (selectedPdf.value?.name) {
    return toDisplayPdfName(selectedPdf.value.name)
  }
  return toDisplayPdfName(project.value?.source_pdf_name)
})

/**
 * Revoke the selected File's browser object URL and clear the preview reference.
 */
function clearSelectedPdfPreviewUrl() {
  if (!selectedPdfPreviewUrl.value) {
    return
  }
  URL.revokeObjectURL(selectedPdfPreviewUrl.value)
  selectedPdfPreviewUrl.value = ''
}

/**
 * Revoke the persisted source PDF's browser object URL and clear its preview reference.
 */
function clearSourcePdfPreviewUrl() {
  if (!sourcePdfPreviewUrl.value) {
    return
  }
  URL.revokeObjectURL(sourcePdfPreviewUrl.value)
  sourcePdfPreviewUrl.value = ''
}

/**
 * Replace the persisted source preview with a Blob URL from the current project's PDF
 * endpoint. Ignore unavailable/non-PDF responses and expose transport errors as preview
 * feedback.
 */
async function loadSourcePdfPreview() {
  clearSourcePdfPreviewUrl()
  sourcePdfPreviewError.value = ''

  if (!project.value?.id || !project.value?.source_pdf_name) {
    return
  }

  try {
    const response = await backendFetch(`/projects/${project.value.id}/source-pdf`)
    if (!response.ok) {
      return
    }

    const blob = await response.blob()
    if (blob.type && blob.type !== 'application/pdf') {
      return
    }
    sourcePdfPreviewUrl.value = URL.createObjectURL(blob)
  } catch (_err) {
    sourcePdfPreviewError.value = 'Unable to load previous PDF preview.'
  }
}

watch(selectedPdf, (file) => {
  clearSelectedPdfPreviewUrl()
  if (file instanceof File && file.type === 'application/pdf') {
    selectedPdfPreviewUrl.value = URL.createObjectURL(file)
  }
})

watch(
  [
    () => project.value?.id ?? null,
    () => project.value?.source_pdf_name ?? null,
  ],
  ([projectId, sourcePdfName], [previousProjectId, previousSourcePdfName]) => {
    if (projectId === previousProjectId && sourcePdfName === previousSourcePdfName) {
      return
    }
    void loadSourcePdfPreview()
  },
  { immediate: true }
)

onBeforeUnmount(() => {
  clearSelectedPdfPreviewUrl()
  clearSourcePdfPreviewUrl()
})
</script>

<template>
  <div class="projects-page flex h-full min-h-0 flex-col gap-4">
    <section class="flex shrink-0 items-start justify-between gap-4">
      <div class="min-w-0">
        <h1 class="truncate text-2xl font-bold">{{ project?.name || 'Project Workspace' }}</h1>
        <p class="text-sm text-brand-500">Set the OCR area, then process your document.</p>
      </div>
      <button
        class="shrink-0 rounded border border-brand-300 px-3 py-2 text-sm font-semibold text-brand-700 hover:bg-brand-100"
        @click="openCreateProjectFlow"
      >
        Back to Dashboard
      </button>
    </section>

    <section v-if="!isProjectRoute" class="rounded border border-brand-200 bg-white p-5 text-brand-700">
      Pick a project from the dashboard to start, or create a new one.
    </section>

    <section v-else-if="isLoadingProject" class="rounded border border-brand-200 bg-white p-5 text-brand-600">
      Loading project...
    </section>

    <section v-else-if="projectError" class="rounded border border-red-200 bg-red-50 p-5 text-red-700">
      {{ projectError }}
    </section>

    <template v-else>
      <div class="flex min-h-0 flex-1 flex-col gap-4">
        <div class="min-h-0 flex-1 overflow-hidden">
          <div class="relative flex h-full min-h-0 min-w-0 overflow-hidden rounded-lg border border-brand-200 bg-white">
            <button v-if="settingsOpen && hasActivePdfPreview" type="button"
              aria-label="Close project settings backdrop" tabindex="-1"
              class="absolute inset-0 z-10 bg-brand-950/15" @click="closeProjectSettings" />

            <aside :class="settingsOpen ? 'w-[min(25rem,100%)] bg-white shadow-xl' : 'w-14 bg-brand-50'"
              class="absolute inset-y-0 left-0 z-20 flex min-h-0 overflow-hidden border-r border-brand-200"
              @keydown.esc.stop.prevent="closeProjectSettings">
              <div class="flex w-14 shrink-0 flex-col items-center gap-2 border-r border-brand-200 bg-brand-50 py-3">
                <button ref="settingsToggle" type="button" :aria-expanded="settingsOpen" aria-controls="project-settings-panel"
                  :aria-label="settingsOpen ? 'Collapse project settings' : 'Expand project settings'"
                  :title="settingsOpen ? 'Collapse project settings' : 'Expand project settings'"
                  class="flex h-10 w-10 items-center justify-center rounded-md text-brand-700 hover:bg-brand-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
                  @click="settingsOpen ? closeProjectSettings() : settingsOpen = true">
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" class="h-6 w-6" aria-hidden="true">
                    <path d="M4 7h16M4 17h16M9 4v6M15 14v6" />
                  </svg>
                </button>
                <span class="text-[10px] font-medium text-brand-600">Settings</span>
              </div>
              <section id="project-settings-panel" v-show="settingsOpen" aria-label="Project settings"
                class="flex min-h-0 min-w-0 flex-1 flex-col">
                <header class="shrink-0 border-b border-brand-100 px-5 py-4">
                  <h2 class="text-base font-semibold text-brand-900">Project settings</h2>
                  <p class="mt-1 text-xs text-brand-500">Changes are saved automatically.</p>
                </header>
                <div class="min-h-0 flex-1 overflow-y-auto p-5">
                  <ProjectDetailsPanel
                    :project="project"
                    :rename-input="renameInput"
                    :rename-error="renameError"
                    :is-renaming="isRenaming"
                    :selected-pdf="selectedPdf"
                    :active-pdf-display-name="activePdfDisplayName"
                    @update:rename-input="renameInput = $event"
                    @pdf-selected="onPdfSelected"
                  />

                  <OcrSettingsPanel
                    v-if="hasActivePdfPreview"
                    :is-analyzing-dpi="isAnalyzingDpi"
                    :dpi-analysis="dpiAnalysis"
                    :dpi-analysis-error="dpiAnalysisError"
                    :dpi-input="dpiInput"
                    :threshold-input="thresholdInput"
                    :spread-mode="spreadMode"
                    :strict-top-to-bottom="strictTopToBottom"
                    :ij-disambiguation="ijDisambiguation"
                    @update:dpi-input="dpiInput = $event"
                    @update:threshold-input="thresholdInput = $event"
                    @update:spread-mode="spreadMode = $event"
                    @update:strict-top-to-bottom="strictTopToBottom = $event"
                    @update:ij-disambiguation="ijDisambiguation = $event"
                  />
                </div>
                <footer class="shrink-0 border-t border-brand-200 p-4">
                  <button type="button" class="w-full rounded-md bg-brand-700 px-3 py-2 text-sm font-semibold text-white hover:bg-brand-800"
                    @click="closeProjectSettings">Back to preview</button>
                </footer>
              </section>
            </aside>

            <div class="min-h-0 min-w-0 flex-1 pl-14">
              <PdfSelectionPreview
                v-if="hasActivePdfPreview"
                :pdf-url="activePdfPreviewUrl"
                v-model:page-masks="pageMasks"
                :dpi="dpiInput"
                :spread-mode="spreadMode"
                :threshold="thresholdInput"
                :display-name="activePdfDisplayName"
                :source-pdf-preview-error="sourcePdfPreviewError"
                :is-uploading="isUploading"
                :is-analyzing-dpi="isAnalyzingDpi"
                :selected-pdf="selectedPdf"
                :has-active-ocr-job="hasActiveOcrJob"
                :backend-connection="backendConnection"
                :active-job-message="activeJobMessage"
                :upload-error="uploadError"
                @submit="uploadPdfAndStartOcr"
              />
              <div v-if="!hasActivePdfPreview" class="flex h-full flex-col items-center justify-center gap-3 p-8 text-center">
                <h2 class="text-lg font-semibold text-brand-800">Choose a PDF to begin</h2>
                <p class="max-w-sm text-sm leading-6 text-brand-500">Select your document in project settings, then use the preview to set its OCR area.</p>
                <button type="button" class="rounded-md border border-brand-300 px-4 py-2 text-sm font-medium text-brand-800 hover:bg-brand-50"
                  @click="settingsOpen = true">Open project settings</button>
              </div>
            </div>
          </div>
        </div>

        <OcrProgressPanel
          v-if="showProgressSection"
          :recovered-run-notice="recoveredRunNotice"
          :elapsed-display="elapsedDisplay"
          :ocr-progress="ocrProgress"
          :total-pages="totalPagesCounter"
          :rasterized-pages="rasterizedPagesCounter"
          :segmented-pages="segmentedPagesCounter"
          :ocr-pages="ocrPagesCounter"
          :can-open-review="canOpenReview"
          @open-review="openReviewView"
        />
      </div>
    </template>
  </div>
</template>
