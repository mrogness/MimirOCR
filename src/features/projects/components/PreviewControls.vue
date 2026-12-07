<script setup>
/** @file Roomy, independently scrolling controls beside the PDF canvas. */
import { useId } from 'vue'
import AppHelp from '../../../shared/components/AppHelp.vue'

const props = defineProps({
  /** One-based source page currently displayed. */
  pageNumber: { type: Number, required: true },
  /** Black-and-white cutoff shared by preview and OCR submission. */
  threshold: { type: [String, Number], required: true },
  /** Disable threshold changes while processing or loading. */
  thresholdDisabled: { type: Boolean, default: false },
  /** Disable mask changes while processing or submitting OCR. */
  maskEditingDisabled: { type: Boolean, required: true },
  /** Editing target: all pages or the current page only. */
  maskScope: { type: String, required: true },
  /** Active rectangle tool: select, include, or exclude. */
  maskTool: { type: String, required: true },
  /** Whether a rectangle is selected for editing or removal. */
  hasSelection: { type: Boolean, required: true },
  /** Whether this page replaces the shared mask with its own settings. */
  hasPageOverride: { type: Boolean, required: true },
  /** Number of explicit text regions in the current editing scope. */
  regionCount: { type: Number, required: true },
  /** Whether clicks are currently recording text-region reading order. */
  recording: { type: Boolean, default: false },
  /** Region indices clicked so far in this recording. */
  recordedOrder: { type: Array,
    /** Start each control panel with its own empty recording. */
    default: () => [],
  },
  /** Whether every region has been selected for the recorded order. */
  canFinishRecording: { type: Boolean, default: false },
})
const emit = defineEmits([
  /** Publish the validated binarization cutoff. */
  'update:threshold',
  /** Start recording reading order by clicking regions. */
  'start-recording',
  /** Save the completed reading order. */
  'finish-recording',
  /** Discard the unfinished recording. */
  'cancel-recording',
  /** Remove the most recently recorded region. */
  'undo-recorded-region',
  /** Select a region or append it to the reading-order recording. */
  'activate-region',
  /** Change between the shared mask and a page override. */
  'update:maskScope',
  /** Choose the rectangle drawing or selection tool. */
  'update:maskTool',
  /** Delete the selected rectangle. */
  'remove-selected',
  /** Clear all rectangles in the current scope. */
  'reset-scope',
  /** Remove the current page override and use the shared mask. */
  'inherit-shared',
])
const thresholdInputId = useId()

/** Keep preview and submitted OCR settings inside the supported integer range. */
function updateThreshold(event) {
  if (props.thresholdDisabled) return
  const value = Number.parseInt(event.target.value, 10)
  if (Number.isFinite(value)) emit('update:threshold', Math.max(1, Math.min(256, value)))
}

const tools = [
  { value: 'select', label: 'Select / move', description: 'Move a box or resize its corners.' },
  { value: 'include', label: 'Add text region', description: 'Draw another area to recognize.' },
  { value: 'exclude', label: 'Exclude area', description: 'Skip the text inside this box.' },
]
</script>

<template>
  <aside aria-label="Preview controls" class="space-y-5 bg-white p-4 text-sm text-brand-800">
    <fieldset :disabled="thresholdDisabled" aria-label="Binarization settings" class="space-y-3">
      <legend class="mb-2 font-semibold">Binarization</legend>
      <div class="flex items-center justify-between gap-3">
        <label :for="thresholdInputId" class="text-xs font-medium text-brand-600">Threshold</label>
        <AppHelp label="About binarization threshold" title="Binarization threshold"
          intro="Adjust the cutoff used to convert grayscale text to black and white."
          link-href="/info#binarization-threshold" link-label="More details in Info" trigger-text="?">
          <p>Lower values make the result lighter; higher values make it darker.</p>
          <p>During OCR, this threshold is applied after text lines have been detected.</p>
        </AppHelp>
      </div>
      <input :id="thresholdInputId" :value="threshold" type="number" min="1" max="256" step="1"
        class="w-full rounded-md border border-brand-300 bg-white px-3 py-2 text-sm disabled:opacity-50"
        @input="updateThreshold" @blur="$event.target.value = String(threshold)" />
      <input :value="threshold" type="range" min="1" max="256" step="1" aria-label="Binarization threshold slider"
        class="w-full accent-brand-700" @input="updateThreshold" />
      <p class="text-xs leading-5 text-brand-500">Adjust while viewing the page. The preview updates automatically.</p>
    </fieldset>

    <fieldset aria-label="OCR area controls" :disabled="maskEditingDisabled" class="space-y-3 border-t border-brand-100 pt-4">
      <legend class="float-left mb-3 w-full font-semibold">Specify OCR Area</legend>
      <label class="block clear-both">
        <span class="mb-1.5 block text-xs font-medium text-brand-600">Apply edits to</span>
        <select :disabled="recording" :value="maskScope" aria-label="Mask scope" class="w-full rounded-md border border-brand-300 bg-white px-3 py-2"
          @change="emit('update:maskScope', $event.target.value)">
          <option value="all">All pages</option>
          <option value="page">This page only (page {{ pageNumber }})</option>
        </select>
      </label>
      <div v-if="maskScope === 'all'" class="rounded-md bg-brand-50 p-3 text-xs leading-5 text-brand-600">
        Editing the shared mask. Page overrides stay unchanged.
        <p v-if="hasPageOverride" class="mt-1 font-semibold text-amber-800">
          Page {{ pageNumber }} has an override. Choose “This page only” to inspect it.
        </p>
      </div>
      <p v-else class="text-xs leading-5 text-brand-600">
        {{ hasPageOverride ? 'This page uses its own mask.' : 'This page inherits the shared mask until edited.' }}
      </p>

      <div class="space-y-2">
        <button v-for="tool in tools" :key="tool.value" type="button" :aria-label="tool.label"
          :aria-pressed="maskTool === tool.value" :disabled="recording" class="w-full rounded-md border px-3 py-2 text-left transition-colors disabled:opacity-50"
          :class="maskTool === tool.value ? 'border-brand-600 bg-brand-50 ring-1 ring-brand-600' : 'border-brand-200 hover:bg-brand-50'"
          @click="emit('update:maskTool', tool.value)">
          <span class="block text-sm font-medium">{{ tool.label }}</span>
          <span class="mt-0.5 block text-xs text-brand-500">{{ tool.description }}</span>
        </button>
      </div>

      
      <div class="space-y-2 border-t border-brand-100 pt-3">
        <button type="button" class="preview-control w-full" :disabled="recording || !hasSelection" @click="emit('remove-selected')">Delete selected</button>
        <button type="button" class="preview-control w-full" :disabled="recording" @click="emit('reset-scope')">Clear area</button>
        <button v-if="maskScope === 'page' && hasPageOverride" type="button" class="preview-control w-full"
        :disabled="recording" @click="emit('inherit-shared')">Use shared mask</button>
      </div>
    </fieldset>
    <section aria-label="Text region reading order" class="space-y-3 border-t border-brand-100 pt-3">
      <h3 class="text-sm font-semibold">Reading order</h3>
      <p v-if="!regionCount" class="text-xs leading-5 text-brand-500">The whole page is eligible for OCR. Add text regions to control the order of columns or articles.</p>
      <p v-else class="text-xs leading-5 text-brand-500">Regions are read in their numbered order. Overlapping text belongs to the first region.</p>
      <ol v-if="regionCount" class="max-h-40 space-y-1 overflow-y-auto" aria-label="Text regions">
        <li v-for="(_, index) in regionCount" :key="index">
          <button type="button" class="preview-control flex w-full items-center justify-between text-left"
            :aria-label="`Text region ${index + 1}`" @click="emit('activate-region', index)">
            <span>Region {{ index + 1 }}</span>
            <span v-if="recording && recordedOrder.includes(index)" class="font-semibold text-blue-700">
              {{ recordedOrder.indexOf(index) + 1 }}
            </span>
          </button>
        </li>
      </ol>
      <template v-if="recording">
        <p role="status" class="rounded-md bg-blue-50 p-3 text-xs leading-5 text-blue-900">
          Click each text region in reading order. {{ recordedOrder.length }} of {{ regionCount }} selected.
          Changing pages or pressing Escape cancels recording.
        </p>
        <button type="button" class="preview-control w-full" :disabled="!canFinishRecording"
          @click="emit('finish-recording')">Finish reading order</button>
        <div class="grid grid-cols-2 gap-2">
          <button type="button" class="preview-control" :disabled="!recordedOrder.length"
            @click="emit('undo-recorded-region')">Undo last click</button>
          <button type="button" class="preview-control" @click="emit('cancel-recording')">Cancel recording</button>
        </div>
      </template>
      <button v-else type="button" class="preview-control w-full" :disabled="regionCount < 2"
        @click="emit('start-recording')">Record reading order</button>
    </section>
  </aside>
</template>

<style scoped>
.preview-control {
  min-height: 2.25rem;
  border: 1px solid var(--app-brand-300);
  border-radius: 0.375rem;
  padding: 0.375rem 0.5rem;
  font-size: 0.8125rem;
  font-weight: 500;
}
.preview-control:hover:enabled { background: var(--app-brand-50); }
.preview-control:disabled { opacity: 0.45; cursor: not-allowed; }
.preview-control:focus-visible { outline: 2px solid var(--app-brand-500); outline-offset: 2px; }
</style>
