<script setup>
/**
 * @file Display a PDF page preview using the selected black-and-white threshold.
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, toRef, watch } from 'vue'

import { usePdfBinarizationPreview } from '../composables/usePdfBinarizationPreview'
import { useOcrMaskEditor } from '../composables/useOcrMaskEditor'
import { emptyOcrMasks } from '../ocrMasks'
import { useImageViewport } from '../../../shared/composables/useImageViewport'

const props = defineProps({
  /** URL of the selected or stored PDF used by the preview renderer. */
  pdfUrl: { type: String, default: '' },
  /** Requested PDF rasterization resolution in dots per inch; preview size remains memory-bounded. */
  dpi: { type: [String, Number], default: 300 },
  /** Black/white threshold in the supported 1..256 range. */
  threshold: { type: [String, Number], default: 170 },
  /** Human-readable source PDF filename shown above the preview. */
  displayName: { type: String, default: '' },
  /** Project-wide mask and one-based page overrides. */
  pageMasks: { type: Object, default: emptyOcrMasks },
  /** Prevent changes while submitting or running OCR. */
  masksDisabled: { type: Boolean, default: false },
})

const emit = defineEmits(['update:pageMasks'])
const currentPageNumber = ref(1)
const pageInputValue = ref('1')

const {
  pageCount,
  previewImageUrl,
  previewAspectRatio,
  isLoadingDocument,
  isRenderingPage,
  isApplyingThreshold,
  errorMessage,
} = usePdfBinarizationPreview({
  pdfUrl: toRef(props, 'pdfUrl'),
  dpi: toRef(props, 'dpi'),
  threshold: toRef(props, 'threshold'),
  pageNumber: currentPageNumber,
})

const {
  zoomLevel,
  imageRef,
  overlayPanelRef,
  imageDisplayWidth,
  imageDisplayHeight,
  recalculatePanelViewportHeight,
  fitPageToViewportHeight,
  onPageImageLoad,
  onZoomSliderInput,
  zoomIn,
  zoomOut,
  applyTrackpadZoom,
  onWindowResize,
  resetViewportState,
} = useImageViewport()

const hasPdfUrl = computed(() => Boolean(String(props.pdfUrl || '').trim()))

const isReadyToShowImage = computed(
  () => hasPdfUrl.value && Boolean(previewImageUrl.value) && !errorMessage.value,
)

const maskEditingDisabled = computed(() => props.masksDisabled || !isReadyToShowImage.value
  || isLoadingDocument.value || isRenderingPage.value)
const {
  scope: maskScope, tool: maskTool, selection: maskSelection, currentMask,
  selectedRectangle, hasPageOverride, inclusionShade, resetScope, inheritSharedMask,
  removeSelected, cancel: cancelMaskGesture, pointerDown, pointerMove, pointerUp,
} = useOcrMaskEditor({
  masks: toRef(props, 'pageMasks'), pageNumber: currentPageNumber,
  disabled: maskEditingDisabled, update: (value) => emit('update:pageMasks', value),
})
const maskHandles = computed(() => {
  const r = selectedRectangle.value
  if (!r || maskTool.value !== 'select') return []
  return [
    { corner: 'nw', x: r.x0, y: r.y0 }, { corner: 'ne', x: r.x1, y: r.y0 },
    { corner: 'sw', x: r.x0, y: r.y1 }, { corner: 'se', x: r.x1, y: r.y1 },
  ]
})

const canGoBackward = computed(() => pageCount.value > 0 && currentPageNumber.value > 1)
const canGoForward = computed(
  () => pageCount.value > 0 && currentPageNumber.value < pageCount.value,
)

/**
 * Connect the rendered preview image element to the shared viewport composable.
 */
function setImageRef(el) {
  imageRef.value = el
}

/**
 * Connect the preview container and recalculate its available height after the next DOM
 * update.
 */
function setOverlayPanelRef(el) {
  overlayPanelRef.value = el
  nextTick(() => {
    recalculatePanelViewportHeight()
  })
}

/**
 * Convert Ctrl/Cmd-wheel gestures into pointer-anchored preview zoom while leaving ordinary
 * scrolling unchanged.
 */
function onOverlayWheel(event) {
  if (!event.ctrlKey && !event.metaKey) {
    return
  }

  event.preventDefault()
  applyTrackpadZoom({
    deltaY: event.deltaY,
    clientX: event.clientX,
    clientY: event.clientY,
  })
}

/**
 * Clamp a one-based preview page number, synchronize the input, and reset zoom when changing
 * pages.
 */
function selectPage(page) {
  if (pageCount.value <= 0) {
    currentPageNumber.value = 1
    pageInputValue.value = '1'
    return
  }

  const parsed = Number.parseInt(page, 10)
  const numericPage = Number.isFinite(parsed) ? parsed : 1
  const clamped = Math.max(1, Math.min(numericPage, pageCount.value))

  if (clamped === currentPageNumber.value) {
    pageInputValue.value = String(clamped)
    return
  }

  currentPageNumber.value = clamped
  pageInputValue.value = String(clamped)
  resetViewportState()
}

/**
 * Select the first PDF preview page.
 */
function goToFirstPage() {
  selectPage(1)
}

/**
 * Request the preceding preview page through the clamped selection helper.
 */
function goToPreviousPage() {
  selectPage(currentPageNumber.value - 1)
}

/**
 * Request the following preview page through the clamped selection helper.
 */
function goToNextPage() {
  selectPage(currentPageNumber.value + 1)
}

/**
 * Select the final preview page using the current document page count.
 */
function goToLastPage() {
  selectPage(pageCount.value)
}

/**
 * Store the page-input text without navigating until the value is committed.
 */
function onPageInput(event) {
  pageInputValue.value = event.target.value
}

/**
 * Apply a valid numeric page input or restore the current page number when input is invalid.
 */
function commitPageInput() {
  const parsed = Number.parseInt(pageInputValue.value, 10)
  if (!Number.isFinite(parsed)) {
    pageInputValue.value = String(currentPageNumber.value)
    return
  }

  selectPage(parsed)
}

watch(
  () => props.pdfUrl,
  (nextUrl, previousUrl) => {
    if (nextUrl === previousUrl) {
      return
    }

    currentPageNumber.value = 1
    pageInputValue.value = '1'
    resetViewportState()
  },
  { immediate: true },
)

watch(pageCount, (nextTotal) => {
  if (!Number.isFinite(nextTotal) || nextTotal <= 0) {
    currentPageNumber.value = 1
    pageInputValue.value = '1'
    return
  }

  if (currentPageNumber.value > nextTotal) {
    currentPageNumber.value = nextTotal
  }

  pageInputValue.value = String(currentPageNumber.value)
})

onMounted(() => {
  window.addEventListener('resize', onWindowResize)
  recalculatePanelViewportHeight()
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', onWindowResize)
})
</script>

<template>
  <div class="flex h-full min-h-0 min-w-0 flex-col gap-2 overflow-hidden">

    <div class="max-w-full overflow-x-auto rounded border border-brand-300 bg-brand-50 p-2 shadow-sm">
      <div class="flex min-w-max flex-wrap items-center gap-2">
        <button
          class="shrink-0 rounded border border-brand-400 bg-white px-2 py-1 text-xs text-brand-900 shadow-sm hover:bg-brand-100 focus:outline-none focus:ring-2 focus:ring-brand-500 disabled:cursor-not-allowed disabled:opacity-50"
          :disabled="!canGoBackward"
          @click="goToFirstPage"
        >
          ⏮
        </button>
        <button
          class="shrink-0 rounded border border-brand-400 bg-white px-2 py-1 text-xs text-brand-900 shadow-sm hover:bg-brand-100 focus:outline-none focus:ring-2 focus:ring-brand-500 disabled:cursor-not-allowed disabled:opacity-50"
          :disabled="!canGoBackward"
          @click="goToPreviousPage"
        >
          ◀
        </button>
        <div class="shrink-0 flex items-center gap-1 rounded border border-brand-300 bg-white px-2 py-1 shadow-sm">
          <input
            :value="pageInputValue"
            type="text"
            inputmode="numeric"
            class="w-12 rounded border border-brand-300 bg-white px-1.5 py-0.5 text-xs text-brand-900 focus:outline-none focus:ring-2 focus:ring-brand-500"
            @input="onPageInput"
            @keydown.enter.prevent="commitPageInput"
            @blur="commitPageInput"
          />
          <span class="text-xs text-brand-700">/ {{ Math.max(0, pageCount) }}</span>
        </div>
        <button
          class="shrink-0 rounded border border-brand-400 bg-white px-2 py-1 text-xs text-brand-900 shadow-sm hover:bg-brand-100 focus:outline-none focus:ring-2 focus:ring-brand-500 disabled:cursor-not-allowed disabled:opacity-50"
          :disabled="!canGoForward"
          @click="goToNextPage"
        >
          ▶
        </button>
        <button
          class="shrink-0 rounded border border-brand-400 bg-white px-2 py-1 text-xs text-brand-900 shadow-sm hover:bg-brand-100 focus:outline-none focus:ring-2 focus:ring-brand-500 disabled:cursor-not-allowed disabled:opacity-50"
          :disabled="!canGoForward"
          @click="goToLastPage"
        >
          ⏭
        </button>

        <div class="mx-1 hidden h-5 w-px shrink-0 bg-brand-300 sm:block"></div>

        <button class="shrink-0 rounded border border-brand-400 bg-white px-2 py-1 text-xs text-brand-900 shadow-sm hover:bg-brand-100 focus:outline-none focus:ring-2 focus:ring-brand-500" @click="zoomOut">-</button>
        <input
          type="range"
          min="0.1"
          max="3"
          step="0.05"
          class="h-2 w-36 shrink-0 cursor-pointer accent-brand-700"
          :value="zoomLevel"
          @input="onZoomSliderInput"
        />
        <button class="shrink-0 rounded border border-brand-400 bg-white px-2 py-1 text-xs text-brand-900 shadow-sm hover:bg-brand-100 focus:outline-none focus:ring-2 focus:ring-brand-500" @click="zoomIn">+</button>
        <span class="shrink-0 text-xs text-brand-700">{{ Math.round(zoomLevel * 100) }}%</span>
        <button
          class="shrink-0 rounded border border-brand-400 bg-brand-700 px-2 py-1 text-xs text-white shadow-sm hover:bg-brand-800 focus:outline-none focus:ring-2 focus:ring-brand-500"
          @click="fitPageToViewportHeight"
        >
          Fit Height
        </button>
      </div>
    </div>

    <fieldset :disabled="maskEditingDisabled" class="rounded border border-brand-300 bg-brand-50 p-2 text-xs text-brand-900">
      <legend class="px-1 font-semibold">OCR area</legend>
      <div class="flex flex-wrap items-center gap-2">
        <label>Apply edits to
          <select v-model="maskScope" aria-label="Mask scope" class="rounded border border-brand-300 bg-white p-1">
            <option value="all">All pages</option>
            <option value="page">This page only</option>
          </select>
        </label>
        <button v-for="item in [{ value: 'select', label: 'Select / move' }, { value: 'include', label: 'Keep area' }, { value: 'exclude', label: 'Exclude area' }]"
          :key="item.value" type="button" :aria-pressed="maskTool === item.value"
          class="rounded border border-brand-400 px-2 py-1 disabled:opacity-50"
          :class="maskTool === item.value ? 'bg-brand-700 text-white' : 'bg-white'"
          @click="maskTool = item.value">{{ item.label }}</button>
        <button type="button" class="rounded border border-brand-400 bg-white px-2 py-1 disabled:opacity-50"
          :disabled="!maskSelection" @click="removeSelected">Delete selected</button>
        <button type="button" class="rounded border border-brand-400 bg-white px-2 py-1" @click="resetScope">Clear area</button>
        <button v-if="maskScope === 'page' && hasPageOverride" type="button"
          class="rounded border border-brand-400 bg-white px-2 py-1" @click="inheritSharedMask">Use shared mask</button>
      </div>
      <p class="mt-1">Drag to draw. Select a box to move it or resize its corners. Shaded areas are excluded from OCR.</p>
      <p v-if="maskScope === 'all'" class="mt-1">
        Editing the shared mask. Existing page overrides stay unchanged.
        <span v-if="hasPageOverride" class="font-semibold">This page has an override; choose “This page only” to see it.</span>
      </p>
      <p v-else class="mt-1">{{ hasPageOverride ? 'This page uses its own mask.' : 'This page inherits the shared mask until edited.' }}</p>
    </fieldset>

    <div class="min-h-0 min-w-0 flex-1 overflow-hidden rounded border border-brand-200 bg-brand-100 p-2">
      <div
        :ref="setOverlayPanelRef"
        class="relative h-full min-h-0 min-w-0 overflow-auto rounded border border-brand-200 bg-white"
        @wheel="onOverlayWheel"
      >
        <div
          v-if="errorMessage"
          class="flex h-full w-full items-center justify-center px-3 text-center text-xs text-red-700"
        >
          {{ errorMessage }}
        </div>

        <div
          v-else-if="isLoadingDocument || isRenderingPage"
          class="flex h-full w-full items-center justify-center px-3 text-center text-xs text-brand-600"
        >
          {{ isLoadingDocument ? 'Loading PDF...' : 'Rendering page preview...' }}
        </div>

        <div v-if="isReadyToShowImage" class="relative"
          :style="{ width: `${imageDisplayWidth}px`, height: `${imageDisplayHeight}px` }">
          <img
            :ref="setImageRef"
            :src="previewImageUrl"
            alt="Binarized page preview"
            class="block h-auto max-w-none"
            :style="{ width: `${imageDisplayWidth}px`, height: `${imageDisplayHeight}px` }"
            draggable="false"
            @load="onPageImageLoad"
          />
          <svg viewBox="0 0 1 1" preserveAspectRatio="none" tabindex="0" aria-label="OCR area editor"
            class="absolute inset-0 h-full w-full touch-none outline-none focus:ring-2 focus:ring-brand-500"
            :class="maskTool === 'select' ? 'cursor-default' : 'cursor-crosshair'"
            @pointerdown="pointerDown($event)" @pointermove="pointerMove" @pointerup="pointerUp"
            @pointercancel="cancelMaskGesture" @lostpointercapture="cancelMaskGesture"
            @keydown.esc.prevent="cancelMaskGesture" @keydown.delete.prevent="removeSelected"
            @keydown.backspace.prevent="removeSelected">
            <path v-if="inclusionShade" :d="inclusionShade" fill-rule="evenodd" fill="rgba(30,41,59,0.4)" pointer-events="none" />
            <rect v-if="currentMask.include" :x="currentMask.include.x0" :y="currentMask.include.y0"
              :width="currentMask.include.x1 - currentMask.include.x0" :height="currentMask.include.y1 - currentMask.include.y0"
              fill="transparent" stroke="#059669" stroke-width="2" vector-effect="non-scaling-stroke"
              @pointerdown.stop="pointerDown($event, 'include')" />
            <rect v-for="(rect, index) in currentMask.exclude" :key="index"
              :x="rect.x0" :y="rect.y0" :width="rect.x1 - rect.x0" :height="rect.y1 - rect.y0"
              fill="rgba(220,38,38,0.3)" stroke="#dc2626" stroke-width="2" vector-effect="non-scaling-stroke"
              @pointerdown.stop="pointerDown($event, 'exclude', index)" />
            <rect v-for="handle in maskHandles" :key="handle.corner"
              :x="handle.x - 4 / imageDisplayWidth" :y="handle.y - 4 / imageDisplayHeight"
              :width="8 / imageDisplayWidth" :height="8 / imageDisplayHeight"
              fill="white" stroke="#0f172a" stroke-width="1" vector-effect="non-scaling-stroke"
              @pointerdown.stop="pointerDown($event, maskSelection.kind, maskSelection.index, handle.corner)" />
          </svg>
        </div>

        <div
          v-if="isApplyingThreshold && isReadyToShowImage"
          class="pointer-events-none absolute right-2 top-2 rounded bg-brand-900/85 px-2 py-1 text-[11px] text-white"
        >
          Applying threshold...
        </div>
      </div>
    </div>
  </div>
</template>
