<script setup>
/**
 * @file Present the selected PDF and submission controls.
 */
import BinarizedPdfPreview from './BinarizedPdfPreview.vue'
import { emptyOcrMasks } from '../ocrMasks'

defineProps({
  /** URL of the selected or stored PDF used by the preview renderer. */
  pdfUrl: { type: String, required: true },
  /** Requested PDF rasterization resolution in dots per inch; preview size remains memory-bounded. */
  dpi: { type: [String, Number], required: true },
  /** Black/white threshold in the supported 1..256 range. */
  threshold: { type: [String, Number], required: true },
  /** Human-readable source PDF filename shown above the preview. */
  displayName: { type: String, default: '' },
  /** Shared interpretation of source images, also editable during export. */
  spreadMode: { type: String, default: 'split-spread' },
  /** Error message from loading the project's previously stored PDF preview. */
  sourcePdfPreviewError: { type: String, default: '' },
  /** Whether PDF upload and initial OCR job submission are in progress. */
  isUploading: { type: Boolean, default: false },
  /** Whether source scan-resolution analysis is currently pending. */
  isAnalyzingDpi: { type: Boolean, default: false },
  /** Browser File selected for the next upload, or null when using only the stored source preview. */
  selectedPdf: { type: Object, default: null },
  /** Whether any project currently owns the shared backend OCR runtime. */
  hasActiveOcrJob: { type: Boolean, default: false },
  /** Shared backend connection phase, such as connecting, connected, restarting, or disconnected. */
  backendConnection: { type: String, default: '' },
  /** Explanation of a runtime reservation or active job that blocks another OCR run. */
  activeJobMessage: { type: String, default: '' },
  /** User-facing PDF upload or OCR job-start error. */
  uploadError: { type: String, default: '' },
  /** Shared OCR mask and per-page overrides edited in the preview. */
  pageMasks: { type: Object, default: emptyOcrMasks },
})

const emit = defineEmits([
  /** Request upload and OCR processing of the currently selected PDF. */
  'submit',
  'update:pageMasks',
])
</script>

<template>
  <section class="flex h-full min-h-0 min-w-0 flex-col overflow-hidden bg-white p-4">
    <header class="flex shrink-0 flex-wrap items-start justify-between gap-3">
      <div class="min-w-0 flex-1">
        <h2 class="text-lg font-semibold text-brand-900">PDF preview</h2>
        <p class="mt-1 truncate text-sm text-brand-500" :title="displayName">{{ displayName }}</p>
      </div>
      <div class="flex flex-wrap gap-2 text-xs text-brand-600">
        <span class="rounded bg-brand-50 px-2 py-1">{{ dpi }} DPI</span>
        <span class="rounded bg-brand-50 px-2 py-1">{{ spreadMode === 'single' ? 'One page per scan' : 'Two-page spread' }}</span>
      </div>
    </header>

    <div class="mt-3 flex min-h-0 min-w-0 flex-1 flex-col gap-3 overflow-hidden">
      <p v-if="sourcePdfPreviewError" class="text-xs text-red-600">{{ sourcePdfPreviewError }}</p>

      <div class="min-h-0 min-w-0 flex-1 overflow-hidden rounded border border-brand-200">
        <BinarizedPdfPreview :pdf-url="pdfUrl" :dpi="dpi" :threshold="threshold" :display-name="displayName"
          :page-masks="pageMasks" :masks-disabled="isUploading || hasActiveOcrJob"
          @update:page-masks="emit('update:pageMasks', $event)" />
      </div>

      <div class="mt-auto flex min-w-0 flex-col gap-3 sm:flex-row sm:items-center">
        <button
          class="rounded bg-brand-900 px-4 py-2 text-sm font-semibold text-white hover:bg-brand-700 disabled:cursor-not-allowed disabled:opacity-50"
          :disabled="isUploading || isAnalyzingDpi || !selectedPdf || hasActiveOcrJob || backendConnection !== 'connected'"
          @click="emit('submit')"
        >
          {{ isAnalyzingDpi ? 'Analyzing PDF...' : isUploading ? 'Submitting...' : 'Submit and Process' }}
        </button>
        <p v-if="activeJobMessage" class="text-xs text-amber-700">{{ activeJobMessage }}</p>
      </div>
    </div>

    <p v-if="uploadError" class="mt-2 text-sm text-red-600">{{ uploadError }}</p>
  </section>
</template>
