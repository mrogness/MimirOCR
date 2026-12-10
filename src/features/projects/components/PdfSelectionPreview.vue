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
  /** Error message from loading the project's previously stored PDF preview. */
  sourcePdfPreviewError: { type: String, default: '' },
  /** Whether PDF upload and initial OCR job submission are in progress. */
  isUploading: { type: Boolean, default: false },
  /** Whether source scan-resolution analysis is currently pending. */
  isAnalyzingDpi: { type: Boolean, default: false },
  /** Browser File selected for the next upload, or null when using only the stored source preview. */
  selectedPdf: { type: Object, default: null },
  /** Whether the project has a saved source that can be processed without another upload. */
  hasSavedPdf: { type: Boolean, default: false },
  /** Whether a successful rerun will replace an existing review transcription. */
  hasOcrOutput: { type: Boolean, default: false },
  /** Whether any project currently owns the shared backend OCR runtime. */
  hasActiveOcrJob: { type: Boolean, default: false },
  /** Shared backend connection phase, such as connecting, connected, restarting, or disconnected. */
  backendConnection: { type: String, default: '' },
  /** Explanation of a runtime reservation or active job that blocks another OCR run. */
  activeJobMessage: { type: String, default: '' },
  /** User-facing PDF upload or OCR job-start error. */
  uploadError: { type: String, default: '' },
  /** Shared OCR mask and per-page overrides edited in the preview. */
  pageMasks: { type: Object,
    /** Create independent mask settings for this component instance. */
    default: () => emptyOcrMasks(),
  },
})

const emit = defineEmits([
  /** Request upload and OCR processing of the selected PDF. */
  'submit',
  /** Forward changed masks to the project settings. */
  'update:pageMasks',
  /** Forward the changed binarization threshold. */
  'update:threshold',
])
</script>

<template>
  <section class="flex h-full min-h-0 min-w-0 flex-col overflow-hidden bg-white p-4">
    <div class="flex min-h-0 min-w-0 flex-1 flex-col gap-3 overflow-hidden">
      <p v-if="sourcePdfPreviewError" class="text-xs text-red-600">{{ sourcePdfPreviewError }}</p>

      <div class="min-h-0 min-w-0 flex-1 overflow-hidden rounded border border-brand-200">
        <BinarizedPdfPreview :pdf-url="pdfUrl" :dpi="dpi" :threshold="threshold" :display-name="displayName"
          :page-masks="pageMasks" :masks-disabled="isUploading || hasActiveOcrJob"
          @update:threshold="emit('update:threshold', $event)"
          @update:page-masks="emit('update:pageMasks', $event)" />
      </div>

      <div class="mt-auto flex min-w-0 flex-col gap-3 sm:flex-row sm:items-center">
        <button
          class="rounded bg-brand-900 px-4 py-2 text-sm font-semibold text-white hover:bg-brand-700 disabled:cursor-not-allowed disabled:opacity-50"
          :disabled="isUploading || isAnalyzingDpi || (!selectedPdf && !hasSavedPdf) || hasActiveOcrJob || backendConnection !== 'connected'"
          @click="emit('submit')"
        >
          {{ isAnalyzingDpi ? 'Analyzing PDF...' : isUploading ? 'Submitting...' : selectedPdf ? 'Upload and Run OCR' : 'Run OCR' }}
        </button>
        <p v-if="activeJobMessage" class="text-xs text-amber-700">{{ activeJobMessage }}</p>
        <p v-else-if="hasOcrOutput && !selectedPdf" class="text-xs text-brand-600">
          A successful rerun replaces the current transcription and corrections.
        </p>
      </div>
    </div>

    <p v-if="uploadError" class="mt-2 text-sm text-red-600">{{ uploadError }}</p>
  </section>
</template>
