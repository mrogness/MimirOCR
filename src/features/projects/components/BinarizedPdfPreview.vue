<script setup>
/**
 * @file Display a PDF page preview using the selected black-and-white threshold.
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, toRef, useId, watch } from 'vue'

import PreviewControls from './PreviewControls.vue'
import PreviewPageNavigation from './PreviewPageNavigation.vue'
import PreviewZoomControls from './PreviewZoomControls.vue'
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
  pageMasks: { type: Object,
    /** Create independent mask settings for this component instance. */
    default: () => emptyOcrMasks(),
  },
  /** Prevent changes while submitting or running OCR. */
  masksDisabled: { type: Boolean, default: false },
})

const emit = defineEmits([
  /** Publish changed masks and page overrides. */
  'update:pageMasks',
  /** Publish a changed preview and OCR threshold. */
  'update:threshold',
])
const currentPageNumber = ref(1)
const pageInputValue = ref('1')

const {
  pageCount,
  previewImageUrl,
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
  selectedRectangle, hasPageOverride, resetScope, inheritSharedMask,
  recording, recordedOrder, canFinishRecording, startRecording, finishRecording,
  cancelRecording, undoRecordedRegion, activateRegion, regionNumber,
  removeSelected, cancel: cancelMaskGesture, pointerDown, pointerMove, pointerUp,
} = useOcrMaskEditor({
  masks: toRef(props, 'pageMasks'), pageNumber: currentPageNumber,
  disabled: maskEditingDisabled,
  /** Persist changed mask geometry through the parent project view. */
  update: (value) => emit('update:pageMasks', value),
})
const maskHandles = computed(() => {
  const r = selectedRectangle.value
  if (!r || recording.value || maskTool.value !== 'select') return []
  return [
    { corner: 'nw', x: r.x0, y: r.y0 }, { corner: 'ne', x: r.x1, y: r.y0 },
    { corner: 'sw', x: r.x0, y: r.y1 }, { corner: 'se', x: r.x1, y: r.y1 },
  ]
})

const inclusionMaskId = useId()
const regionCanvas = ref(null)
/** Begin recording and focus the region canvas for keyboard interaction. */
function startReadingOrder() {
  startRecording()
  if (recording.value) nextTick(() => regionCanvas.value?.focus({ preventScroll: true }))
}
/** Place an order badge within the page using a zoom-independent pixel size. */
function regionBadgeTransform(rect) {
  const x = Math.max(0, Math.min(rect.x0 + 4 / imageDisplayWidth.value, 1 - 28 / imageDisplayWidth.value))
  const y = Math.max(0, Math.min(rect.y0 + 4 / imageDisplayHeight.value, 1 - 24 / imageDisplayHeight.value))
  return `translate(${x} ${y}) scale(${1 / imageDisplayWidth.value} ${1 / imageDisplayHeight.value})`
}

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

let viewportObserver = null
watch(overlayPanelRef, (panel) => {
  viewportObserver?.disconnect()
  viewportObserver = null
  if (panel && typeof ResizeObserver !== 'undefined') {
    viewportObserver = new ResizeObserver(() => onWindowResize())
    viewportObserver.observe(panel)
  }
})

onMounted(() => {
  window.addEventListener('resize', onWindowResize)
  recalculatePanelViewportHeight()
})

onBeforeUnmount(() => {
  viewportObserver?.disconnect()
  window.removeEventListener('resize', onWindowResize)
})
</script>

<template>
  <div class="preview-container flex h-full min-h-0 min-w-0 flex-col overflow-hidden" @keydown.esc.prevent="cancelMaskGesture">
    <header class="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-brand-200 bg-white px-4 py-3">
      <div class="min-w-0 flex-1">
        <h2 class="text-lg font-semibold text-brand-900">PDF preview</h2>
        <p class="mt-1 truncate text-sm text-brand-500" :title="displayName">{{ displayName }}</p>
      </div>
      <div class="ml-auto flex max-w-full flex-wrap items-center justify-end gap-4">
        <PreviewPageNavigation v-model:page-input-value="pageInputValue" :page-count="pageCount"
          :can-go-backward="canGoBackward" :can-go-forward="canGoForward"
          @first-page="goToFirstPage" @previous-page="goToPreviousPage" @next-page="goToNextPage" @last-page="goToLastPage"
          @commit-page="commitPageInput" />
        <PreviewZoomControls :zoom-level="zoomLevel" @zoom-out="zoomOut" @zoom-in="zoomIn"
          @zoom-input="onZoomSliderInput" @fit-height="fitPageToViewportHeight" />
      </div>
    </header>
    <div class="preview-workspace min-h-0 flex-1">
      <div class="min-h-0 min-w-0 overflow-hidden bg-brand-100 p-3">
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
            <svg ref="regionCanvas" viewBox="0 0 1 1" preserveAspectRatio="none" tabindex="0" aria-label="OCR area editor"
              class="absolute inset-0 h-full w-full touch-none outline-none focus:ring-2 focus:ring-brand-500"
              :class="recording ? 'cursor-pointer' : maskTool === 'select' ? 'cursor-default' : 'cursor-crosshair'"
              @pointerdown="pointerDown($event)" @pointermove="pointerMove" @pointerup="pointerUp"
              @pointercancel="cancelMaskGesture" @lostpointercapture="cancelMaskGesture"
              @keydown.delete.prevent="removeSelected"
              @keydown.backspace.prevent="removeSelected">
              <defs>
                <mask :id="inclusionMaskId" maskUnits="userSpaceOnUse" x="0" y="0" width="1" height="1">
                  <rect x="0" y="0" width="1" height="1" fill="white" />
                  <rect v-for="(rect, index) in currentMask.include" :key="index" :x="rect.x0" :y="rect.y0"
                    :width="rect.x1 - rect.x0" :height="rect.y1 - rect.y0" fill="black" />
                </mask>
              </defs>
              <rect v-if="currentMask.include.length" x="0" y="0" width="1" height="1"
                fill="rgba(30,41,59,0.4)" :mask="`url(#${inclusionMaskId})`" pointer-events="none" />
              <g v-for="(rect, index) in currentMask.include" :key="`region-${index}`">
                <rect :x="rect.x0" :y="rect.y0" :width="rect.x1 - rect.x0" :height="rect.y1 - rect.y0"
                  :fill="recording && regionNumber(index) ? 'rgba(37,99,235,0.15)' : 'transparent'"
                  :stroke="recording ? '#2563eb' : '#059669'" stroke-width="2" vector-effect="non-scaling-stroke"
                  :aria-label="`Select text region ${index + 1}`" role="button" tabindex="0"
                  :data-text-region="index" @pointerdown.stop="pointerDown($event, 'include', index)"
                  @keydown.enter.prevent="activateRegion(index)" @keydown.space.prevent="activateRegion(index)" />
                <g v-if="regionNumber(index) !== null" :transform="regionBadgeTransform(rect)" pointer-events="none">
                  <rect width="28" height="24" rx="4" fill="#1d4ed8" />
                  <text x="14" y="16" text-anchor="middle" fill="white" font-size="12" font-weight="600">{{ regionNumber(index) }}</text>
                </g>
              </g>
              <rect v-for="(rect, index) in currentMask.exclude" :key="index"
                :x="rect.x0" :y="rect.y0" :width="rect.x1 - rect.x0" :height="rect.y1 - rect.y0"
                :pointer-events="recording ? 'none' : 'auto'" fill="rgba(220,38,38,0.3)" stroke="#dc2626" stroke-width="2" vector-effect="non-scaling-stroke"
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
      <PreviewControls class="preview-tools"
        :page-number="currentPageNumber" :threshold="threshold" :threshold-disabled="masksDisabled || recording"
        :mask-editing-disabled="maskEditingDisabled" v-model:mask-scope="maskScope" v-model:mask-tool="maskTool"
        :has-selection="Boolean(maskSelection)" :has-page-override="hasPageOverride"
        @update:threshold="emit('update:threshold', $event)"
        :region-count="currentMask.include.length" :recording="recording" :recorded-order="recordedOrder" :can-finish-recording="canFinishRecording"
        @start-recording="startReadingOrder" @finish-recording="finishRecording" @cancel-recording="cancelRecording"
        @undo-recorded-region="undoRecordedRegion" @activate-region="activateRegion"
        @remove-selected="removeSelected" @reset-scope="resetScope" @inherit-shared="inheritSharedMask" />
    </div>
  </div>
</template>

<style scoped>
.preview-container { container: pdf-preview / inline-size; }
.preview-workspace {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 17rem;
  min-height: 0;
}
.preview-tools { min-height: 0; overflow-y: auto; overscroll-behavior: contain; border-left: 1px solid var(--app-brand-200); }
@container pdf-preview (max-width: 44rem) {
  .preview-workspace {
    grid-template-columns: minmax(0, 1fr);
    grid-template-rows: minmax(0, 1fr) minmax(0, min(16rem, 45%));
  }
  .preview-tools { border-left: 0; border-top: 1px solid var(--app-brand-200); }
}
</style>
