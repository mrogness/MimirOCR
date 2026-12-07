<script setup>
/**
 * @file Present OCR phase, progress, counters, elapsed time, and review navigation.
 */
import { computed } from 'vue'

const props = defineProps({
  /** Transient message explaining that an active OCR run was recovered after navigation or reload. */
  recoveredRunNotice: { type: String, default: '' },
  /** Preformatted elapsed processing time for the current or most recent run. */
  elapsedDisplay: { type: String, default: '' },
  /** Overall OCR progress percentage supplied by the backend workflow. */
  ocrProgress: { type: Number, default: 0 },
  /** Current backend phase, or idle before a run is submitted. */
  ocrPhase: { type: String, default: 'idle' },
  /** Whether the PDF upload/job submission request is pending. */
  isSubmitting: { type: Boolean, default: false },
  /** Upload, processing, or connection failure feedback. */
  error: { type: String, default: '' },
  /** Number of source pages in the current document or review dataset. */
  totalPages: { type: Number, default: 0 },
  /** Count of source pages whose rasterization has completed. */
  rasterizedPages: { type: Number, default: 0 },
  /** Count of source pages whose line segmentation has completed. */
  segmentedPages: { type: Number, default: 0 },
  /** Count of source pages whose text recognition has completed. */
  ocrPages: { type: Number, default: 0 },
  /** Whether the project has a successful OCR result available for review navigation. */
  canOpenReview: { type: Boolean, default: false },
})

const statusLabel = computed(() => {
  if (props.error) return 'Processing needs attention'
  if (props.isSubmitting) return 'Submitting document…'
  return ({
    idle: 'No OCR job submitted yet',
    queued: 'Waiting to process',
    preparing: 'Preparing document',
    running: 'Processing document',
    segmenting: 'Detecting text lines',
    ocr: 'Recognizing text',
    exporting: 'Exporting output',
    completed: 'OCR complete',
    failed: 'OCR failed',
  })[props.ocrPhase] || 'Processing document'
})

const emit = defineEmits([
  /** Request navigation to the current project's completed OCR review. */
  'open-review',
])
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col bg-white">
    <header class="shrink-0 border-b border-brand-100 px-5 py-4">
      <h2 class="text-base font-semibold text-brand-900">OCR progress</h2>
      <p class="mt-1 text-xs text-brand-500" role="status">{{ statusLabel }}</p>
    </header>
    <div class="min-h-0 flex-1 overflow-y-auto p-5">
      <p v-if="error" role="alert" class="mb-3 whitespace-pre-wrap break-words rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{{ error }}</p>
      <p
        v-if="recoveredRunNotice"
        class="mt-2 rounded border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800"
      >
        {{ recoveredRunNotice }}
      </p>
      <p class="mt-1 text-sm text-brand-600">Elapsed: {{ elapsedDisplay }}</p>

      <div class="mt-3 h-3 w-full overflow-hidden rounded bg-brand-200" role="progressbar"
        aria-label="OCR completion" :aria-valuenow="ocrProgress" aria-valuemin="0" aria-valuemax="100">
        <div class="h-full bg-emerald-600 transition-all duration-300" :style="{ width: `${ocrProgress}%` }"></div>
      </div>
      <p class="mt-2 text-sm text-brand-700">{{ ocrProgress }}%</p>

      <div v-if="totalPages > 0" class="mt-3 grid grid-cols-1 gap-2 text-sm text-brand-700">
        <p class="rounded border border-brand-200 bg-brand-50 px-2 py-1">
          Rasterized: {{ rasterizedPages }}/{{ totalPages }}
        </p>
        <p class="rounded border border-brand-200 bg-brand-50 px-2 py-1">
          Segmented: {{ segmentedPages }}/{{ totalPages }}
        </p>
        <p class="rounded border border-brand-200 bg-brand-50 px-2 py-1">OCR: {{ ocrPages }}/{{ totalPages }}</p>
      </div>

      <p v-if="ocrPhase === 'idle' && !isSubmitting && !error" class="mt-4 text-sm leading-6 text-brand-500">
        Select a PDF in Settings, adjust the preview, then choose Submit and Process.
      </p>
    </div>

    <div class="shrink-0 px-5 pb-5 pt-3">
      <button
        class="w-full rounded-md bg-brand-700 px-3 py-2 text-sm font-semibold text-white hover:bg-brand-800 disabled:cursor-not-allowed disabled:opacity-50"
        :disabled="!canOpenReview"
        @click="emit('open-review')"
      >
        Open Output Review
      </button>
      <p v-if="!canOpenReview" class="mt-1 text-xs text-brand-500">
        Output review is available after at least one successful OCR run.
      </p>
    </div>
  </div>
</template>
